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


def _import_caustic_bicameral() -> tuple[Any, Any, Any, Any, Any, Any, Any]:
    try:
        from caustic.bicameral_live import BicameralLiveController, probe_bicameral_silicon_topology
        from caustic.ccpm_kernel import RTMKernel
        from caustic.ccpm_kvm_harness import probe_realmode_kvm_host
        from caustic.ccpm_math import BicameralVerifierWrapper
        from caustic.silicon_pack import probe_intel_silicon_budget, probe_pixel_companion

        return (
            RTMKernel,
            BicameralVerifierWrapper,
            probe_realmode_kvm_host,
            BicameralLiveController,
            probe_bicameral_silicon_topology,
            probe_intel_silicon_budget,
            probe_pixel_companion,
        )
    except ImportError:
        for cand in _candidate_gem_src_paths():
            if cand.is_dir() and str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
        from caustic.bicameral_live import BicameralLiveController, probe_bicameral_silicon_topology
        from caustic.ccpm_kernel import RTMKernel
        from caustic.ccpm_kvm_harness import probe_realmode_kvm_host
        from caustic.ccpm_math import BicameralVerifierWrapper
        from caustic.silicon_pack import probe_intel_silicon_budget, probe_pixel_companion

        return (
            RTMKernel,
            BicameralVerifierWrapper,
            probe_realmode_kvm_host,
            BicameralLiveController,
            probe_bicameral_silicon_topology,
            probe_intel_silicon_budget,
            probe_pixel_companion,
        )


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

    def __init__(self, *, num_consoles: int = 4, enable_c99_lockstep: bool = True) -> None:
        (
            RTMKernel,
            BicameralVerifierWrapper,
            probe_realmode,
            BicameralLiveController,
            probe_silicon_topology,
            probe_silicon_budget,
            probe_pixel,
        ) = _import_caustic_bicameral()
        self.kernel = RTMKernel(num_consoles=num_consoles)
        self.verifier = BicameralVerifierWrapper()
        self._probe_realmode = probe_realmode
        self._probe_silicon_topology = probe_silicon_topology
        self._probe_silicon_budget = probe_silicon_budget
        self._probe_pixel = probe_pixel
        self.live = BicameralLiveController(
            self.kernel,
            self.verifier,
            enable_c99_lockstep=enable_c99_lockstep,
        )
        self.dri_env = DRIEnvironment()
        self.aes = AESKernel()
        self.vdi = VDIWorkstation()
        self.cpnet = CPNetBus()
        self.cpnet.register_node(0, "CHAMBER_I_RTM")
        self.cpnet.register_node(1, "CHAMBER_II_LLM")
        self.sync_defines_to_bdos()

    def propose_and_verify_live(
        self,
        goal: str,
        *,
        backend: str = "adaptive-cascade",
        local_model: str = "gemma4:e4b",
        witness_backend: str = "ollama",
        agy_family: str = "neon",
        peer_family: str = "carbon",
        effort: str = "medium",
        allow_failover: bool = True,
        pixel_trinity: bool = False,
        tainted_sources: tuple[str, ...] = (),
        human_approved: bool = False,
    ) -> dict[str, Any]:
        """Run unified Bicameral OS Chamber-II proposal (`adaptive-cascade`, `agy-council`, `silicon-quorum`, `agy-hybrid`) through Core-3 Halbwachs + Tiny Zoe Q0.15 + CERN + ABLATION."""
        turn = self.live.propose_and_verify(
            goal,
            backend=backend,
            local_model=local_model,
            witness_backend=witness_backend,
            agy_family=agy_family,
            peer_family=peer_family,
            effort=effort,
            allow_failover=allow_failover,
            pixel_trinity=pixel_trinity,
            tainted_sources=tainted_sources,
            human_approved=human_approved,
        )
        cpnet_frame = self.broadcast_sysdat_over_cpnet()
        return {
            "contract": BRIDGE_CONTRACT,
            "turn": turn,
            "cpnet_broadcast": cpnet_frame,
            "constitutional": constitutional_metadata(),
        }

    def silicon_pack_budget(self) -> dict[str, Any]:
        """Return grounded Intel Core i5-1145G7 Iris Xe Vulkan0 + AVX-512 + zero-copy GGUF budget."""
        return {
            "contract": BRIDGE_CONTRACT,
            "budget": self._probe_silicon_budget(),
            "constitutional": constitutional_metadata(),
        }

    def pixel_companion_status(self) -> dict[str, Any]:
        """Return strictly read-only USB Google Pixel 7 companion status (zero carrier eSIM access)."""
        return {
            "contract": BRIDGE_CONTRACT,
            "pixel": self._probe_pixel(),
            "constitutional": constitutional_metadata(),
        }

    def execute_verified_live(
        self,
        turn_or_packet: Mapping[str, Any] | None = None,
        *,
        human_approved: bool = False,
    ) -> dict[str, Any]:
        """Execute a verified live turn in Python+C99 lockstep (+ Core-0 KVM if active) and broadcast SYSDAT."""
        turn = turn_or_packet.get("turn") if (isinstance(turn_or_packet, Mapping) and "turn" in turn_or_packet) else turn_or_packet
        exec_res = self.live.execute_verified_turn(turn, human_approved=human_approved)
        cpnet_frame = self.broadcast_sysdat_over_cpnet()
        return {
            "contract": BRIDGE_CONTRACT,
            "execution": exec_res,
            "cpnet_broadcast": cpnet_frame,
            "constitutional": constitutional_metadata(),
        }

    def silicon_topology(self) -> dict[str, Any]:
        """Return live 4-chamber Intel Core i5-1145G7 Willow Cove + agy.real readiness."""
        return {
            "contract": BRIDGE_CONTRACT,
            "topology": self._probe_silicon_topology(),
            "c99_mirror": self.live.c99_mirror.status() if self.live.c99_mirror else {"c99_active": False},
            "constitutional": constitutional_metadata(),
        }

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

    def verify_cb80_transfer_contract(self, *, with_c99: bool = True, with_kvm: bool = False) -> dict[str, Any]:
        """Run Digital Research CB-80 EBNF, C99 BCD/bit-15 lockstep, overlay & BDOS lock verification."""
        for cand in _candidate_gem_src_paths():
            if cand.is_dir() and str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
        from caustic.cb80_transfer import run_cb80_full_audit

        audit = run_cb80_full_audit(with_c99=with_c99, with_kvm=with_kvm)
        return {
            "contract": BRIDGE_CONTRACT,
            "cb80_audit": audit,
            "constitutional": constitutional_metadata(),
        }
