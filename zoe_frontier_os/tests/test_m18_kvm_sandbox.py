"""Tests for Milestone M2 isolated QEMU/KVM & OVMF sandbox verification."""
from __future__ import annotations

import ast
import json
import pathlib
import sys

import pytest

from zoe_frontier_os.core.kvm_sandbox import (
    build_isolated_qemu_iso_cmd,
    build_isolated_qemu_kernel_cmd,
    probe_kvm_capabilities,
    run_isolated_kernel_initramfs_smoke,
    run_isolated_kvm_boot_check,
    snapshot_host_boot,
    validate_qemu_cmd_safety,
    verify_host_boot_unchanged,
)


def test_probe_kvm_capabilities_and_constitutional_flags() -> None:
    caps = probe_kvm_capabilities()
    assert caps["contract"] == "zoe-kvm-capabilities/v1"
    assert isinstance(caps["kvm_exists"], bool)
    assert isinstance(caps["kvm_rw_access"], bool)
    assert isinstance(caps["cpu_virt_flags"], list)
    assert isinstance(caps["sandbox_isos"], list)
    assert isinstance(caps["host_boot_kernels_readonly"], list)
    assert caps["constitutional"]["advisory_only"] is True
    assert caps["constitutional"]["clinical_action_authorized"] is False
    assert caps["constitutional"]["sentience_claimed"] is False
    assert caps["constitutional"]["zoe_clone_claimed"] is False
    assert caps["constitutional"]["executed"] is False
    assert caps["constitutional"]["tokens_used"] == 0
    encoded = json.dumps(caps, allow_nan=False, sort_keys=True)
    assert "NaN" not in encoded


def test_qemu_command_construction_and_safety_invariants(tmp_path: pathlib.Path) -> None:
    iso = tmp_path / "sandbox.iso"
    ovmf_code = tmp_path / "OVMF_CODE.fd"
    ovmf_vars = tmp_path / "OVMF_VARS.fd"
    serial_log = tmp_path / "serial.log"
    mon_sock = tmp_path / "mon.sock"
    for p in (iso, ovmf_code, ovmf_vars):
        p.write_bytes(b"")

    iso_cmd = build_isolated_qemu_iso_cmd(
        iso_path=iso,
        ovmf_code=ovmf_code,
        ovmf_vars_copy=ovmf_vars,
        serial_log=serial_log,
        monitor_socket=mon_sock,
        ephemeral_dir=tmp_path,
    )
    assert "-enable-kvm" in iso_cmd
    assert "-machine" in iso_cmd and "q35" in iso_cmd
    assert "-cpu" in iso_cmd and "host" in iso_cmd
    assert "-no-reboot" in iso_cmd
    assert any("readonly=on" in arg for arg in iso_cmd)

    kernel = tmp_path / "vmlinuz"
    initrd = tmp_path / "initrd.img"
    kernel.write_bytes(b"")
    initrd.write_bytes(b"")
    kern_cmd = build_isolated_qemu_kernel_cmd(
        kernel_path=kernel,
        initramfs_path=initrd,
        serial_log=serial_log,
        ephemeral_dir=tmp_path,
    )
    assert "-enable-kvm" in kern_cmd
    assert "-snapshot" in kern_cmd
    assert "-kernel" in kern_cmd
    assert "-initrd" in kern_cmd

    with pytest.raises(ValueError, match="Host device/boot path forbidden"):
        validate_qemu_cmd_safety(
            [
                "qemu-system-x86_64",
                "-enable-kvm",
                "-no-reboot",
                "-drive",
                "file=/dev/nvme0n1p2,format=raw,if=virtio",
            ],
            tmp_path,
        )

    with pytest.raises(ValueError, match="Non-ephemeral -drive must declare readonly=on"):
        validate_qemu_cmd_safety(
            [
                "qemu-system-x86_64",
                "-enable-kvm",
                "-no-reboot",
                "-drive",
                "file=/home/cowboy/.zoe/os-build/zoe-state.img,format=raw,if=virtio",
            ],
            tmp_path,
        )

    with pytest.raises(ValueError, match="Legacy writable disk flag"):
        validate_qemu_cmd_safety(
            ["qemu-system-x86_64", "-enable-kvm", "-no-reboot", "-hda", "/tmp/disk.img"],
            tmp_path,
        )

    with pytest.raises(ValueError, match="must include -enable-kvm"):
        validate_qemu_cmd_safety(["qemu-system-x86_64", "-no-reboot"], tmp_path)


def test_host_boot_snapshot_and_diff_detection(tmp_path: pathlib.Path) -> None:
    fake_boot = tmp_path / "boot"
    fake_boot.mkdir()
    (fake_boot / "config-test").write_text("CONFIG_KVM=y\n", encoding="utf-8")

    snap1 = snapshot_host_boot(fake_boot)
    snap2 = snapshot_host_boot(fake_boot)
    ok_diff = verify_host_boot_unchanged(snap1, snap2)
    assert ok_diff["unchanged"] is True
    assert ok_diff["hashed_file_count"] == 1

    (fake_boot / "config-test").write_text("CONFIG_KVM=n\n", encoding="utf-8")
    snap3 = snapshot_host_boot(fake_boot)
    bad_diff = verify_host_boot_unchanged(snap1, snap3)
    assert bad_diff["unchanged"] is False
    assert str(fake_boot / "config-test") in bad_diff["changed"]


def test_kvm_sandbox_module_pure_stdlib_ast() -> None:
    mod_path = pathlib.Path(__file__).resolve().parents[1] / "core" / "kvm_sandbox.py"
    tree = ast.parse(mod_path.read_text(encoding="utf-8"), filename=str(mod_path))
    allowed = set(sys.stdlib_module_names) | {"zoe_frontier_os"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in allowed and top not in ("importlib", "pytest", "guiai")
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            top = node.module.split(".")[0]
            assert top in allowed and top not in ("importlib", "pytest", "guiai")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                assert node.func.id not in ("__import__", "import_module")
            elif isinstance(node.func, ast.Attribute):
                assert node.func.attr != "import_module"


def test_live_isolated_kvm_iso_and_kernel_smoke() -> None:
    caps = probe_kvm_capabilities()
    if not caps["sandbox_ready"] or not caps["sandbox_isos"]:
        pytest.skip("KVM/OVMF or Zoe-GEM OS ISO not available on host")

    iso_report = run_isolated_kvm_boot_check(timeout_s=35.0)
    assert iso_report["contract"] == "zoe-kvm-sandbox-report/v1"
    assert iso_report["passed"] is True
    assert "ZOE_OS_BOOT_OK" in iso_report["boot_markers"]
    assert iso_report["framebuffer"]["non_blank"] is True
    assert iso_report["host_boot_integrity"]["unchanged"] is True
    json.dumps(iso_report, allow_nan=False)

    kern_report = run_isolated_kernel_initramfs_smoke(timeout_s=30.0)
    assert kern_report["contract"] == "zoe-kvm-sandbox-report/v1"
    assert kern_report["passed"] is True
    assert "ZOE_OS_BOOT_OK" in kern_report["boot_markers"]
    assert "ZOE_OS_POWEROFF" in kern_report["boot_markers"]
    assert kern_report["host_boot_integrity"]["unchanged"] is True
    json.dumps(kern_report, allow_nan=False)


def test_validate_qemu_cmd_safety_rejects_traversal_symlink_and_alt_disk_flags(
    tmp_path: pathlib.Path,
) -> None:
    sym_nvme = tmp_path / "ephemeral_link_nvme"
    sym_nvme.symlink_to("/dev/nvme0n1p2")

    bypass_cmds = [
        [
            "qemu-system-x86_64",
            "-enable-kvm",
            "-no-reboot",
            "-drive",
            "file=/tmp/../dev/nvme0n1p2,readonly=on",
        ],
        [
            "qemu-system-x86_64",
            "-enable-kvm",
            "-no-reboot",
            "-drive",
            "file=/tmp/../boot/vmlinuz,readonly=on",
        ],
        [
            "qemu-system-x86_64",
            "-enable-kvm",
            "-no-reboot",
            "-drive",
            f"file={sym_nvme},readonly=on",
        ],
        [
            "qemu-system-x86_64",
            "-enable-kvm",
            "-no-reboot",
            "--drive",
            "file=/dev/nvme0n1p2,readonly=on",
        ],
        [
            "qemu-system-x86_64",
            "-enable-kvm",
            "-no-reboot",
            "-cdrom",
            "/dev/sda2",
        ],
        [
            "qemu-system-x86_64",
            "-enable-kvm",
            "-no-reboot",
            "-fda",
            "/dev/sda2",
        ],
    ]
    for bad_cmd in bypass_cmds:
        with pytest.raises(ValueError):
            validate_qemu_cmd_safety(bad_cmd, tmp_path)
