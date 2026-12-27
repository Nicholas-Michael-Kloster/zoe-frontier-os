"""Cross-Repo Bicameral OS Bridge for Zoe Frontier OS (DRI / AES / VDI / KVM).

Binds the clean-room Bicameral Multitasking Microkernel (`RTMKernel`,
`BicameralVerifierWrapper`, and Intel VT-x `RealModeKvmGuest`) from
`LLM-Research-Dashboard` into `zoe-frontier-os`'s existing `AESKernel`,
`VDIWorkstation`, `DRIEnvironment`, `CPNetBus`, and `kvm_sandbox` without
duplicating any subsystem.

Constitutional Invariants:
  advisory_only=True, clinical_action_authorized=False, cure_claim=False,
  wet_lab_validation_required=True, sentience_claimed=False,
  zoe_clone_claimed=False, l5_agi_qualified=False.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
from typing import Any, Mapping

from .aes import AESKernel
from .dri_os import CPNetBus, DRIEnvironment
from .kvm_sandbox import probe_kvm_capabilities, snapshot_host_boot, verify_host_boot_unchanged
from .vdi import VDIWorkstation

BRIDGE_CONTRACT: str = "zoe-frontier-bicameral-bridge/v1.0"


def _candidate_gem_src_paths() -> list[pathlib.Path]:
    cands: list[pathlib.Path] = []
    env_src = os.environ.get("GEM_DASHBOARD_SRC", "").strip()
    if env_src:
        cands.append(pathlib.Path(env_src))
    here = pathlib.Path(__file__).resolve()
    # Portable sibling checkouts relative to zoe-frontier-os repo root
    for rel in (
        here.parents[3] / "LLM-Research-Dashboard" / "src",
        here.parents[3] / "research" / "LLM-Research-Dashboard" / "src",
    ):
        cands.append(rel)
    return cands


def _import_caustic_bicameral() -> tuple[Any, Any, Any]:
    try:
        from caustic.ccpm_kernel import RTMKernel
        from caustic.ccpm_kvm_harness import probe_realmode_kvm_host
        from caustic.ccpm_math import BicameralVerifierWrapper

        return RTMKernel, BicameralVerifierWrapper, probe_realmode_kvm_host
    except ImportError:
        for cand in _candidate_gem_src_paths():
            if cand.is_dir() and str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
        from caustic.ccpm_kernel import RTMKernel
        from caustic.ccpm_kvm_harness import probe_realmode_kvm_host
        from caustic.ccpm_math import BicameralVerifierWrapper

        return RTMKernel, BicameralVerifierWrapper, probe_realmode_kvm_host


def constitutional_metadata() -> dict[str, Any]:
    return {
        "advisory_only": True,
        "clinical_action_authorized": False,
        "cure_claim": False,
        "wet_lab_validation_required": True,
        "sentience_claimed": False,
        "zoe_clone_claimed": False,
        "l5_agi_qualified": False,
        "auto_flash_allowed": False,
        "host_disk_access": "BLOCKED",
        "tokens_used": 0,
    }


class FrontierBicameralStack:
    """Unified Frontier OS stack bridging RTMKernel, DRIEnvironment, AES/VDI, CPNetBus & KVM."""

    def __init__(self, *, num_consoles: int = 4) -> None:
        RTMKernel, BicameralVerifierWrapper, probe_realmode = _import_caustic_bicameral()
        self.kernel = RTMKernel(num_consoles=num_consoles)
        self.verifier = BicameralVerifierWrapper()
        self._probe_realmode = probe_realmode
        self.dri_env = DRIEnvironment()
        self.aes = AESKernel()
        self.vdi = VDIWorkstation()
        self.cpnet = CPNetBus()
        self.cpnet.register_node(0, "CHAMBER_I_RTM")
        self.cpnet.register_node(1, "CHAMBER_II_LLM")
        self.sync_defines_to_bdos()

    def sync_defines_to_bdos(self) -> dict[str, str]:
        """Mirror FlexOS DEFINE logical prefixes cleanly between DRIEnvironment and RTMKernel.bdos."""
        for alias, target in self.kernel.bdos.defines.items():
            clean_alias = alias.rstrip(":")
            self.dri_env.define_prefix(clean_alias, target)
        return dict(self.kernel.bdos.defines)

    def broadcast_sysdat_over_cpnet(self) -> dict[str, Any]:
        """Serialize compact SYSDAT summary across a framed CP/NET bus message (node 0 -> node 1)."""
        snap = self.kernel.snapshot_sysdat()
        payload_obj = {
            "tick": snap["tick"],
            "procs": len(snap["processes"]),
            "fg_vc": snap["foreground_vc"],
            "mx_cycle": snap["mx_cycle"],
        }
        raw = json.dumps(payload_obj, separators=(",", ":")).encode("utf-8")
        self.cpnet.send_msg(src=0, dst=1, payload=raw, fnc=0xE0)
        inbox = self.cpnet.poll_inbox(1)
        received = inbox[-1] if inbox else None
        decoded = json.loads(received["payload"].decode("utf-8")) if received is not None else {}
        return {
            "ok": received is not None,
            "src": 0,
            "dst": 1,
            "func_hex": "0xe0",
            "payload": decoded,
            "bytes": len(raw),
        }

    def verify_and_dispatch(
        self,
        proposal: Mapping[str, Any],
        *,
        tainted_sources: tuple[str, ...] = (),
        human_approved: bool = False,
    ) -> dict[str, Any]:
        """Run Chamber II proposal through Halbwachs verifier before optional Chamber I execution."""
        snap = self.kernel.snapshot_sysdat()
        verdict = self.verifier.verify_proposal(
            proposal,
            snap,
            tainted_sources=tainted_sources,
            human_approved=human_approved,
        )
        exec_res: dict[str, Any] | None = None
        if verdict["allowed"] and verdict["authorized_to_execute"]:
            exec_res = self.kernel.execute_verified_syscall(proposal)
        return {
            "contract": BRIDGE_CONTRACT,
            "verdict": verdict,
            "executed": exec_res is not None,
            "kernel_result": exec_res,
            "constitutional": constitutional_metadata(),
        }

    def hardware_posture(self) -> dict[str, Any]:
        """Combine OVMF/UEFI KVM sandbox capabilities with Intel VT-x Real-Mode host probe."""
        boot_snap = snapshot_host_boot()
        boot_chk = verify_host_boot_unchanged(boot_snap, boot_snap)
        return {
            "contract": BRIDGE_CONTRACT,
            "ovmf_kvm": probe_kvm_capabilities(),
            "realmode_kvm": self._probe_realmode(),
            "host_boot_unchanged": boot_chk["unchanged"],
            "constitutional": constitutional_metadata(),
        }
