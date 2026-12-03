"""Pure-stdlib Linux Workstation Profiler, ZOEZ2 Compaction Helper & Telemetry Exporter.

Provides read-only workstation profiling (CPU/governor/ISA flags, RAM/swap/zram,
mounted storage/scheduler, user systemd services), non-destructive ZOEZ2 file
compaction and verification with strict 64 MiB regular-file/no-symlink guards,
zoe-workstation-bench/v1 JSON telemetry capture, and declarative Phase B
optimization recommendations (never invokes sudo or deletes files).
"""
from __future__ import annotations

import dataclasses
import datetime
import json
import math
import os
import pathlib
import platform
import socket
import stat
import subprocess
import time
from typing import Any

from zoe_frontier_os.core.crypto_engine import (
    ZoeDigestStream,
    benchmark_algorithms,
    compress_zoez2,
    decompress_zoez2,
    detect_cpu_crypto_profile,
)

WORKSTATION_BENCH_CONTRACT = "zoe-workstation-bench/v1"
MAX_ZOEZ2_FRAME_BYTES = 64 * 1024 * 1024
MAX_ZOEZ2_ARCHIVE_BYTES = MAX_ZOEZ2_FRAME_BYTES + 262144
VALID_BENCH_PHASES: tuple[str, ...] = ("before", "after_phase_a", "after_phase_b")

_VIRTUAL_FS_TYPES: frozenset[str] = frozenset(
    {
        "autofs",
        "binfmt_misc",
        "bpf",
        "cgroup",
        "cgroup2",
        "configfs",
        "debugfs",
        "devpts",
        "devtmpfs",
        "efivarfs",
        "fuse.gvfsd-fuse",
        "fuse.portal",
        "fusectl",
        "hugetlbfs",
        "mqueue",
        "nsfs",
        "overlay",
        "proc",
        "pstore",
        "ramfs",
        "rpc_pipefs",
        "securityfs",
        "selinuxfs",
        "squashfs",
        "sysfs",
        "tmpfs",
        "tracefs",
    }
)


def _utc_now_iso() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _read_text_safe(path: pathlib.Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""


def _parse_meminfo() -> dict[str, int]:
    meminfo_path = pathlib.Path("/proc/meminfo")
    vals_kb: dict[str, int] = {}
    text = _read_text_safe(meminfo_path)
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        parts = rest.strip().split()
        if not parts:
            continue
        try:
            vals_kb[key.strip()] = int(parts[0])
        except ValueError:
            continue
    total_kb = vals_kb.get("MemTotal", 0)
    avail_kb = vals_kb.get("MemAvailable", vals_kb.get("MemFree", 0))
    swap_total_kb = vals_kb.get("SwapTotal", 0)
    swap_free_kb = vals_kb.get("SwapFree", 0)
    swap_used_kb = max(0, swap_total_kb - swap_free_kb)
    return {
        "total_mib": total_kb // 1024,
        "available_mib": avail_kb // 1024,
        "swap_total_mib": swap_total_kb // 1024,
        "swap_used_mib": swap_used_kb // 1024,
    }


def _read_zram_devices() -> list[dict[str, Any]]:
    sys_block = pathlib.Path("/sys/block")
    if not sys_block.is_dir():
        return []
    devices: list[dict[str, Any]] = []
    try:
        entries = sorted(sys_block.glob("zram*"))
    except OSError:
        return []
    for dev_dir in entries:
        disksize_raw = _read_text_safe(dev_dir / "disksize")
        try:
            disksize_bytes = int(disksize_raw) if disksize_raw else 0
        except ValueError:
            disksize_bytes = 0
        if disksize_bytes <= 0:
            continue
        comp_alg = _read_text_safe(dev_dir / "comp_algorithm")
        mm_stat_raw = _read_text_safe(dev_dir / "mm_stat")
        orig_bytes = 0
        compr_bytes = 0
        if mm_stat_raw:
            fields = mm_stat_raw.split()
            if len(fields) >= 2:
                try:
                    orig_bytes = int(fields[0])
                    compr_bytes = int(fields[1])
                except ValueError:
                    orig_bytes = 0
                    compr_bytes = 0
        devices.append(
            {
                "device": f"/dev/{dev_dir.name}",
                "disksize_mib": disksize_bytes // (1024 * 1024),
                "comp_algorithm": comp_alg or "unknown",
                "orig_data_bytes": orig_bytes,
                "compr_data_bytes": compr_bytes,
            }
        )
    return devices


def _block_base_for_device(device: str) -> str:
    name = pathlib.Path(device).name
    if not name:
        return ""
    if name.startswith(("nvme", "mmcblk", "loop")) and "p" in name:
        prefix, _, tail = name.rpartition("p")
        if tail.isdigit():
            return prefix
    stripped = name.rstrip("0123456789")
    return stripped or name


def _read_scheduler_for_device(device: str) -> str:
    base = _block_base_for_device(device)
    if not base:
        return "unknown"
    sched_path = pathlib.Path("/sys/block") / base / "queue" / "scheduler"
    raw = _read_text_safe(sched_path)
    return raw if raw else "unknown"


def _unescape_mount_field(val: str) -> str:
    return (
        val.replace("\\040", " ")
        .replace("\\011", "\t")
        .replace("\\012", "\n")
        .replace("\\134", "\\")
    )


def _read_storage_mounts() -> list[dict[str, Any]]:
    mounts_text = _read_text_safe(pathlib.Path("/proc/mounts"))
    if not mounts_text:
        return []
    seen_mounts: dict[str, dict[str, Any]] = {}
    for line in mounts_text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        device = _unescape_mount_field(parts[0])
        mountpoint = _unescape_mount_field(parts[1])
        fstype = parts[2]
        if fstype in _VIRTUAL_FS_TYPES:
            continue
        if mountpoint == "/media/local/research" or mountpoint.startswith(
            "/media/local/research/"
        ):
            continue
        if not device.startswith("/dev/") and mountpoint != "/":
            continue
        if device.startswith("/dev/loop"):
            continue
        try:
            st = os.statvfs(mountpoint)
        except OSError:
            continue
        size_bytes = int(st.f_blocks) * int(st.f_frsize)
        if size_bytes <= 0:
            continue
        free_bytes = int(st.f_bfree) * int(st.f_frsize)
        avail_bytes = int(st.f_bavail) * int(st.f_frsize)
        used_bytes = max(0, size_bytes - free_bytes)
        use_pct = round((used_bytes / size_bytes) * 100.0, 2)
        seen_mounts[mountpoint] = {
            "mount": mountpoint,
            "device": device,
            "fstype": fstype,
            "size_bytes": size_bytes,
            "used_bytes": used_bytes,
            "avail_bytes": avail_bytes,
            "use_pct": use_pct,
            "scheduler": _read_scheduler_for_device(device),
        }
    return [seen_mounts[k] for k in sorted(seen_mounts)]


def _read_user_systemd_status() -> dict[str, Any]:
    try:
        proc = subprocess.run(
            [
                "systemctl",
                "--user",
                "list-units",
                "--type=service",
                "--no-pager",
                "--no-legend",
                "--plain",
            ],
            capture_output=True,
            text=True,
            timeout=2.0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"available": False, "running_units": [], "failed_units": []}
    if proc.returncode != 0:
        return {"available": False, "running_units": [], "failed_units": []}
    running: list[str] = []
    failed: list[str] = []
    for line in proc.stdout.splitlines():
        cols = line.split(None, 4)
        if len(cols) < 4:
            continue
        unit, _load, active, sub = cols[:4]
        if active == "failed" or sub == "failed":
            failed.append(unit)
        elif active == "active" and sub == "running":
            running.append(unit)
    return {
        "available": True,
        "running_count": len(running),
        "running_units": running[:25],
        "failed_units": failed,
    }


def _run_zoez2_micro_bench() -> dict[str, Any]:
    sample = (
        b'{"contract":"zoe-workstation-bench/v1","cnsa":2.0,"hash":"sha384"}\n'
        * 1920
    )
    t0 = time.perf_counter()
    packed = compress_zoez2(sample, algorithm="sha384")
    t1 = time.perf_counter()
    restored, alg = decompress_zoez2(packed)
    t2 = time.perf_counter()
    verified = restored == sample and alg == "sha384"
    compress_ms = round(max(1e-6, (t1 - t0) * 1000.0), 3)
    decompress_ms = round(max(1e-6, (t2 - t1) * 1000.0), 3)
    ratio = round(len(packed) / max(1, len(sample)), 6)
    return {
        "sample_bytes": len(sample),
        "compressed_bytes": len(packed),
        "ratio": ratio,
        "compress_ms": compress_ms,
        "decompress_ms": decompress_ms,
        "sha384_verified": bool(verified),
    }


def capture_workstation_profile(
    phase: str = "before",
    run_bench: bool = False,
    bench_megabytes: int = 4,
) -> dict[str, Any]:
    """Capture a JSON-safe zoe-workstation-bench/v1 read-only workstation snapshot."""
    if not isinstance(phase, str) or phase not in VALID_BENCH_PHASES:
        raise ValueError(
            f"phase must be one of {VALID_BENCH_PHASES}, got {phase!r}"
        )
    if isinstance(bench_megabytes, bool) or not isinstance(bench_megabytes, int):
        raise ValueError("bench_megabytes must be an integer")
    if not (1 <= bench_megabytes <= 64):
        raise ValueError("bench_megabytes must be between 1 and 64")

    cpu_prof = detect_cpu_crypto_profile()
    governor = _read_text_safe(
        pathlib.Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    ) or "unknown"
    epp = _read_text_safe(
        pathlib.Path(
            "/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference"
        )
    ) or "unknown"

    mem = _parse_meminfo()
    zram_devices = _read_zram_devices()
    storage = _read_storage_mounts()
    services = _read_user_systemd_status()

    if run_bench:
        crypto_bench = [
            dataclasses.asdict(entry)
            for entry in benchmark_algorithms(megabytes=bench_megabytes)
        ]
        zoez2_bench = _run_zoez2_micro_bench()
    else:
        crypto_bench = []
        zoez2_bench = {
            "sample_bytes": 0,
            "compressed_bytes": 0,
            "ratio": 0.0,
            "compress_ms": 0.0,
            "decompress_ms": 0.0,
            "sha384_verified": False,
        }

    payload: dict[str, Any] = {
        "contract": WORKSTATION_BENCH_CONTRACT,
        "phase": phase,
        "captured_utc": _utc_now_iso(),
        "host": {
            "hostname": socket.gethostname(),
            "kernel": platform.release(),
            "arch": cpu_prof.arch,
            "cpu_model": cpu_prof.model,
            "crypto_flags": list(cpu_prof.crypto_flags),
            "dispatch_hint": cpu_prof.dispatch_hint,
            "cpu_governor": governor,
            "energy_performance_preference": epp,
        },
        "memory": {
            **mem,
            "zram_devices": zram_devices,
        },
        "storage": storage,
        "services": services,
        "crypto_bench": crypto_bench,
        "zoez2_bench": zoez2_bench,
        "constitutional": {
            "advisory_only": True,
            "clinical_action_authorized": False,
            "cure_claim": False,
            "sentience_claimed": False,
            "zoe_clone_claimed": False,
            "l5_agi_qualified": False,
            "executed": False,
            "tokens_used": 0,
        },
    }
    json.dumps(payload, allow_nan=False, sort_keys=True)
    return payload


def _validate_regular_file_under_limit(
    path: pathlib.Path, max_bytes: int = MAX_ZOEZ2_FRAME_BYTES
) -> int:
    """Validate symlink, regular-file, and <= 64 MiB invariants before reading."""
    if path.is_symlink():
        raise ValueError(f"Refusing symlink path: {path}")
    try:
        st = path.lstat()
    except FileNotFoundError as exc:
        raise ValueError(f"File does not exist: {path}") from exc
    except OSError as exc:
        raise ValueError(f"Cannot stat file {path}: {exc}") from exc

    if stat.S_ISLNK(st.st_mode):
        raise ValueError(f"Refusing symlink path: {path}")
    if not stat.S_ISREG(st.st_mode) or not path.is_file():
        raise ValueError(f"Path is not a regular file: {path}")
    if st.st_size > max_bytes:
        raise ValueError(
            f"File size {st.st_size} bytes exceeds ZOEZ2 64 MiB frame/archive limit ({max_bytes} bytes)"
        )
    return int(st.st_size)


def compact_to_zoez2(
    src_path: str | pathlib.Path,
    dst_path: str | pathlib.Path | None = None,
    algorithm: str = "sha384",
) -> dict[str, Any]:
    """Non-destructively pack a regular file <= 64 MiB into a verified .zoez2 archive."""
    src = pathlib.Path(src_path)
    size_bytes = _validate_regular_file_under_limit(src, MAX_ZOEZ2_FRAME_BYTES)

    alg = algorithm.lower().replace("-", "")
    if alg not in ("sha384", "sha512"):
        raise ValueError(f"ZOEZ2 requires sha384 or sha512, got: {algorithm}")

    dst = (
        pathlib.Path(dst_path)
        if dst_path is not None
        else pathlib.Path(f"{src}.zoez2")
    )
    if dst.is_symlink():
        raise ValueError(f"Refusing symlink destination path: {dst}")

    raw = src.read_bytes()
    if len(raw) > MAX_ZOEZ2_FRAME_BYTES:
        raise ValueError(
            f"Read payload size {len(raw)} bytes exceeds 64 MiB limit"
        )

    packed = compress_zoez2(raw, algorithm=alg)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(packed)

    source_digest = ZoeDigestStream(alg).update(raw).hexdigest()
    archive_sha384 = ZoeDigestStream("sha384").update(packed).hexdigest()
    ratio = round(len(packed) / size_bytes, 6) if size_bytes > 0 else 1.0
    if not math.isfinite(ratio):
        ratio = 1.0

    return {
        "ok": True,
        "non_destructive": True,
        "source_preserved": src.is_file(),
        "src_path": str(src),
        "dst_path": str(dst),
        "algorithm": alg,
        "original_bytes": len(raw),
        "compressed_bytes": len(packed),
        "savings_bytes": len(raw) - len(packed),
        "ratio": ratio,
        "source_digest": source_digest,
        "archive_sha384": archive_sha384,
        "executed": False,
        "sentience_claimed": False,
        "tokens_used": 0,
    }


def verify_zoez2_file(zoez2_path: str | pathlib.Path) -> dict[str, Any]:
    """Verify ZOEZ2 header, DEFLATE stream, and constant-time SHA-384/512 digest."""
    src = pathlib.Path(zoez2_path)
    _validate_regular_file_under_limit(src, MAX_ZOEZ2_ARCHIVE_BYTES)
    envelope = src.read_bytes()
    restored, alg = decompress_zoez2(envelope)
    restored_digest = ZoeDigestStream(alg).update(restored).hexdigest()
    restored_sha384 = ZoeDigestStream("sha384").update(restored).hexdigest()
    return {
        "ok": True,
        "verified": True,
        "zoez2_path": str(src),
        "algorithm": alg,
        "archive_bytes": len(envelope),
        "restored_bytes": len(restored),
        "restored_digest": restored_digest,
        "restored_sha384": restored_sha384,
        "executed": False,
        "sentience_claimed": False,
        "tokens_used": 0,
    }


def unpack_zoez2_file(
    zoez2_path: str | pathlib.Path,
    dst_path: str | pathlib.Path | None = None,
) -> dict[str, Any]:
    """Verify and unpack a .zoez2 archive into dst_path without deleting the archive."""
    src = pathlib.Path(zoez2_path)
    _validate_regular_file_under_limit(src, MAX_ZOEZ2_ARCHIVE_BYTES)
    if dst_path is not None:
        dst = pathlib.Path(dst_path)
    elif src.name.endswith(".zoez2") and len(src.name) > 6:
        dst = src.with_name(src.name[:-6])
    else:
        dst = src.with_name(f"{src.name}.unpacked")

    if dst.is_symlink():
        raise ValueError(f"Refusing symlink destination path: {dst}")

    envelope = src.read_bytes()
    restored, alg = decompress_zoez2(envelope)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(restored)

    restored_sha384 = ZoeDigestStream("sha384").update(restored).hexdigest()
    return {
        "ok": True,
        "verified": True,
        "non_destructive": True,
        "zoez2_path": str(src),
        "dst_path": str(dst),
        "algorithm": alg,
        "archive_bytes": len(envelope),
        "restored_bytes": len(restored),
        "restored_sha384": restored_sha384,
        "executed": False,
        "sentience_claimed": False,
        "tokens_used": 0,
    }


def build_phase_b_recommendations(profile: dict[str, Any]) -> dict[str, Any]:
    """Generate declarative, reversible Phase B host tuning proposals from telemetry."""
    if not isinstance(profile, dict):
        raise ValueError("profile must be a dict")

    mem = profile.get("memory", {}) if isinstance(profile.get("memory"), dict) else {}
    storage = profile.get("storage", []) if isinstance(profile.get("storage"), list) else []
    zram_devices = mem.get("zram_devices", [])
    swap_used_mib = int(mem.get("swap_used_mib", 0) or 0)
    swap_total_mib = int(mem.get("swap_total_mib", 0) or 0)

    recommendations: list[dict[str, Any]] = []
    if not zram_devices:
        recommendations.append(
            {
                "id": "SYS-01",
                "title": "Enable zstd zram compressed RAM swap (up to 8 GiB, priority 100)",
                "rationale": (
                    f"No zram device detected; swap_used_mib={swap_used_mib} / "
                    f"swap_total_mib={swap_total_mib} on disk swap."
                ),
                "requires_sudo": True,
                "reversible": True,
                "rollback": "sudo systemctl stop systemd-zram-setup@zram0.service && sudo rm -f /etc/systemd/zram-generator.conf && sudo systemctl daemon-reload",
            }
        )
        recommendations.append(
            {
                "id": "SYS-02",
                "title": "Apply reversible VM/I/O sysctl profile (/etc/sysctl.d/99-zoe-workstation.conf)",
                "rationale": "Smooths NVMe writeback and retains dentry/inode cache with zram active.",
                "requires_sudo": True,
                "reversible": True,
                "rollback": "sudo rm -f /etc/sysctl.d/99-zoe-workstation.conf && sudo sysctl --system",
            }
        )

    for entry in storage:
        if not isinstance(entry, dict):
            continue
        fstype = str(entry.get("fstype", "")).lower()
        mount = str(entry.get("mount", ""))
        use_pct = float(entry.get("use_pct", 0.0) or 0.0)
        if fstype in ("fuseblk", "ntfs-3g") and mount:
            recommendations.append(
                {
                    "id": "SYS-03",
                    "title": f"Switch {mount} from userspace FUSE ({fstype}) to in-kernel ntfs3",
                    "rationale": f"Reduces FUSE CPU overhead and directory-walk latency on {mount} ({use_pct:.1f}% full).",
                    "requires_sudo": True,
                    "reversible": True,
                    "rollback": "Restore /etc/fstab backup and remount via systemd",
                }
            )
        if use_pct >= 85.0:
            recommendations.append(
                {
                    "id": "STORAGE-WARN",
                    "title": f"High disk utilization on {mount} ({use_pct:.1f}%)",
                    "rationale": "Stage verified copy-only offload and non-destructive ZOEZ2 compaction before pruning.",
                    "requires_sudo": False,
                    "reversible": True,
                    "rollback": "Copy-only offload preserves all source files until explicit approval.",
                }
            )

    return {
        "ok": True,
        "contract": "zoe-phase-b-recommendations/v1",
        "requires_user_approval": True,
        "recommendations": recommendations,
        "advisory_only": True,
        "clinical_action_authorized": False,
        "sentience_claimed": False,
        "zoe_clone_claimed": False,
        "executed": False,
        "tokens_used": 0,
    }


def write_workstation_artifact(
    profile: dict[str, Any], out_path: str | pathlib.Path
) -> pathlib.Path:
    """Persist a zoe-workstation-bench/v1 snapshot cleanly with allow_nan=False."""
    dest = pathlib.Path(out_path)
    if dest.is_symlink():
        raise ValueError(f"Refusing symlink artifact path: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(profile, indent=2, sort_keys=True, allow_nan=False) + "\n"
    dest.write_text(rendered, encoding="utf-8")
    return dest
