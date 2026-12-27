"""Tests for Zoe Frontier OS <-> Bicameral OS Microkernel cross-repo bridge."""
from __future__ import annotations

from zoe_frontier_os.core import BRIDGE_CONTRACT, FrontierBicameralStack


def test_frontier_bicameral_stack_cpnet_defines_and_halbwachs_gate() -> None:
    stack = FrontierBicameralStack(num_consoles=4)
    defs = stack.sync_defines_to_bdos()
    assert "SYS:" in defs
    assert stack.dri_env.resolve_path("SYS:BOOT.CMD").startswith("A:0/")

    # Broadcast SYSDAT over 5-byte framed CPNetBus (Chamber I -> Chamber II)
    bus_res = stack.broadcast_sysdat_over_cpnet()
    assert bus_res["ok"] is True
    assert bus_res["payload"]["procs"] >= 4

    # Passive SYSTAT executes cleanly
    r_ok = stack.verify_and_dispatch({"svc": "SYSTAT_READ", "args": {"mode": "O"}})
    assert r_ok["contract"] == BRIDGE_CONTRACT
    assert r_ok["verdict"]["allowed"] is True
    assert r_ok["executed"] is True
    assert "SYSTAT [O]" in r_ok["kernel_result"]["output"]

    # Protected VOUT0 abort blocked by Halbwachs verifier
    vout_pid = next(p["pid"] for p in stack.kernel.snapshot_sysdat()["processes"] if p["name"] == "VOUT0")
    r_blk = stack.verify_and_dispatch({"svc": "RTM_ABORT", "args": {"pid": vout_pid}})
    assert r_blk["verdict"]["allowed"] is False
    assert r_blk["executed"] is False

    # Hardware posture proves host /boot unchanged
    hw = stack.hardware_posture()
    assert hw["host_boot_unchanged"] is True
    assert hw["constitutional"]["auto_flash_allowed"] is False

    # Live controller dry-heuristic + C99 lockstep integration over CP/NET
    live_pkt = stack.propose_and_verify_live("Switch VC1 to buffered mode", backend="dry-heuristic")
    assert live_pkt["turn"]["verdict"]["allowed"] is True
    assert live_pkt["cpnet_broadcast"]["ok"] is True
    exec_pkt = stack.execute_verified_live(live_pkt, human_approved=True)
    assert exec_pkt["execution"]["executed"] is True
    assert exec_pkt["execution"]["c99_lockstep"]["cumulative_divergences"] == 0
    topo = stack.silicon_topology()
    assert topo["topology"]["cloud_chamber_ii_agy"]["p15_2_gamma_id_weights"] == 0
    assert topo["topology"]["cloud_chamber_ii_agy"]["hydrogen_fallback_allowed"] is False

    budget = stack.silicon_pack_budget()
    assert budget["budget"]["host_memory"]["mem_total_mib"] > 0
    px = stack.pixel_companion_status()
    assert px["pixel"]["carrier_esim_touched"] is False
    assert px["pixel"]["esim_writes_forbidden"] is True
