"""Isolated QEMU/KVM & OVMF Sandbox Verification for Zoe Frontier OS.

Pure Python stdlib wrapper over ``qemu-system-x86_64`` and ``xorriso`` for
non-destructive custom-kernel, initramfs, and Zoe-GEM OS ISO verification inside
ephemeral temporary sandboxes. Never modifies host ``/boot``, GRUB, EFI, or any
persistent disk image.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import socket
import stat
import subprocess
import tempfile
import time
from typing import Any, Mapping, Sequence

DEFAULT_ISO_CANDIDATES: tuple[pathlib.Path, ...] = (
    pathlib.Path("/home/cowboy/.zoe/os-build/zoe-gem-os.iso"),
    pathlib.Path("/home/cowboy/.zoe/os-build/zoe-gem-os-lts.iso"),
)
DEFAULT_OVMF_CODE_CANDIDATES: tuple[pathlib.Path, ...] = (
    pathlib.Path("/usr/share/OVMF/OVMF_CODE_4M.fd"),
    pathlib.Path("/usr/share/ovmf/OVMF.fd"),
)
DEFAULT_OVMF_VARS_CANDIDATES: tuple[pathlib.Path, ...] = (
    pathlib.Path("/usr/share/OVMF/OVMF_VARS_4M.fd"),
)
DEFAULT_ALPINE_CACHE_KERNELS: tuple[pathlib.Path, ...] = (
    pathlib.Path("/home/cowboy/.zoe/os-cache/alpine-virt/vmlinuz-virt"),
    pathlib.Path("/home/cowboy/.zoe/os-cache/alpine-lts/vmlinuz-lts"),
)

_BOOT_MARKERS: tuple[str, ...] = (
    "ZOE_OS_BOOT_OK",
    "ZOE_OS_NET_OK",
    "ZOE_OS_PERSIST_OK",
    "ZOE_OS_HW_OK",
    "ZOE_OS_FB_OK",
    "ZOE_OS_READY_FOR_INPUT",
    "ZOE_OS_POWEROFF",
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_HOST_BLOCK_PREFIXES: tuple[str, ...] = (
    "/dev/nvme",
    "/dev/sd",
    "/dev/vd",
    "/dev/hd",
    "/dev/mapper",
    "/dev/disk",
    "/dev/block",
    "/dev/dm-",
    "/dev/loop",
    "/dev/mmcblk",
    "/boot",
)


def constitutional_metadata() -> dict[str, Any]:
    """Return constitutional and epistemic invariants for sandbox reports."""
    return {
        "advisory_only": True,
        "clinical_action_authorized": False,
        "cure_claim": False,
        "sentience_claimed": False,
        "zoe_clone_claimed": False,
        "l5_agi_qualified": False,
        "flight_control_authorized": False,
        "executed": False,
        "loopback_only": True,
        "tokens_used": 0,
    }


def _utc_now_iso() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _read_cpu_virt_flags() -> list[str]:
    cpuinfo = pathlib.Path("/proc/cpuinfo")
    if not cpuinfo.is_file():
        return []
    found: list[str] = []
    try:
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            low = line.lower()
            if (low.startswith("flags") or low.startswith("features")) and ":" in line:
                tokens = set(low.split(":", 1)[1].split())
                for flag in ("vmx", "svm", "ept", "vpid"):
                    if flag in tokens and flag not in found:
                        found.append(flag)
                break
    except OSError:
        return []
    return found


def _first_existing(paths: Sequence[pathlib.Path]) -> pathlib.Path | None:
    for p in paths:
        if p.is_file():
            return p
    return None


def probe_kvm_capabilities() -> dict[str, Any]:
    """Inspect KVM device access, QEMU/OVMF tooling, CPU virt flags, and sandbox images."""
    kvm_path = pathlib.Path("/dev/kvm")
    kvm_exists = kvm_path.exists()
    kvm_rw = bool(kvm_exists and os.access(kvm_path, os.R_OK | os.W_OK))

    qemu_bin = shutil.which("qemu-system-x86_64")
    qemu_img_bin = shutil.which("qemu-img")
    xorriso_bin = shutil.which("xorriso")
    ovmf_code = _first_existing(DEFAULT_OVMF_CODE_CANDIDATES)
    ovmf_vars = _first_existing(DEFAULT_OVMF_VARS_CANDIDATES)
    virt_flags = _read_cpu_virt_flags()

    sandbox_isos: list[dict[str, Any]] = []
    for iso in DEFAULT_ISO_CANDIDATES:
        if iso.is_file():
            try:
                st = iso.stat()
                sandbox_isos.append(
                    {
                        "path": str(iso),
                        "size_bytes": int(st.st_size),
                        "readable": os.access(iso, os.R_OK),
                    }
                )
            except OSError:
                pass

    cached_kernels: list[dict[str, Any]] = []
    for k in DEFAULT_ALPINE_CACHE_KERNELS:
        if k.is_file():
            try:
                st = k.stat()
                cached_kernels.append(
                    {
                        "path": str(k),
                        "size_bytes": int(st.st_size),
                        "readable": os.access(k, os.R_OK),
                    }
                )
            except OSError:
                pass

    host_boot_kernels: list[dict[str, Any]] = []
    boot_dir = pathlib.Path("/boot")
    if boot_dir.is_dir():
        for entry in sorted(boot_dir.glob("vmlinuz-*")):
            try:
                st = entry.lstat()
                host_boot_kernels.append(
                    {
                        "path": str(entry),
                        "size_bytes": int(st.st_size),
                        "readable": os.access(entry, os.R_OK),
                    }
                )
            except OSError:
                pass

    ready = bool(
        kvm_rw
        and qemu_bin
        and ovmf_code is not None
        and ("vmx" in virt_flags or "svm" in virt_flags)
    )

    return {
        "contract": "zoe-kvm-capabilities/v1",
        "probed_utc": _utc_now_iso(),
        "kvm_device": str(kvm_path),
        "kvm_exists": kvm_exists,
        "kvm_rw_access": kvm_rw,
        "cpu_virt_flags": virt_flags,
        "qemu_system_x86_64": qemu_bin,
        "qemu_img": qemu_img_bin,
        "xorriso": xorriso_bin,
        "ovmf_code": str(ovmf_code) if ovmf_code is not None else None,
        "ovmf_vars": str(ovmf_vars) if ovmf_vars is not None else None,
        "sandbox_isos": sandbox_isos,
        "cached_kernels": cached_kernels,
        "host_boot_kernels_readonly": host_boot_kernels,
        "sandbox_ready": ready,
        "constitutional": constitutional_metadata(),
    }


def snapshot_host_boot(boot_dir: pathlib.Path = pathlib.Path("/boot")) -> dict[str, Any]:
    """Capture a read-only stat + SHA-256 snapshot of /boot without altering anything."""
    entries: list[dict[str, Any]] = []
    overall = hashlib.sha256()

    if boot_dir.is_dir():
        candidates: list[pathlib.Path] = []
        for pattern in ("*", "grub/*"):
            candidates.extend(sorted(boot_dir.glob(pattern)))
        seen: set[pathlib.Path] = set()
        for p in sorted(candidates):
            if p in seen:
                continue
            seen.add(p)
            try:
                st = p.lstat()
            except OSError:
                continue
            rec: dict[str, Any] = {
                "path": str(p),
                "mode": int(st.st_mode),
                "size": int(st.st_size),
                "mtime_ns": int(st.st_mtime_ns),
                "ino": int(st.st_ino),
                "sha256": None,
            }
            if p.is_file() and not p.is_symlink() and os.access(p, os.R_OK):
                h = hashlib.sha256()
                try:
                    with p.open("rb") as fh:
                        while True:
                            chunk = fh.read(65536)
                            if not chunk:
                                break
                            h.update(chunk)
                    rec["sha256"] = h.hexdigest()
                except OSError:
                    rec["sha256"] = None
            entries.append(rec)
            line = (
                f"{rec['path']}|{rec['mode']}|{rec['size']}|"
                f"{rec['mtime_ns']}|{rec['ino']}|{rec['sha256']}\n"
            )
            overall.update(line.encode("utf-8"))

    return {
        "boot_dir": str(boot_dir),
        "entry_count": len(entries),
        "hashed_file_count": sum(1 for e in entries if e["sha256"] is not None),
        "snapshot_sha256": overall.hexdigest(),
        "entries": entries,
    }


def verify_host_boot_unchanged(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
) -> dict[str, Any]:
    """Compare two /boot snapshots and report whether zero modifications occurred."""
    before_map = {e["path"]: e for e in before.get("entries", [])}
    after_map = {e["path"]: e for e in after.get("entries", [])}
    added = sorted(set(after_map) - set(before_map))
    removed = sorted(set(before_map) - set(after_map))
    changed = sorted(
        k for k in (set(before_map) & set(after_map)) if before_map[k] != after_map[k]
    )
    unchanged = (
        before.get("snapshot_sha256") == after.get("snapshot_sha256")
        and not added
        and not removed
        and not changed
    )
    return {
        "unchanged": unchanged,
        "before_snapshot_sha256": before.get("snapshot_sha256"),
        "after_snapshot_sha256": after.get("snapshot_sha256"),
        "hashed_file_count": after.get("hashed_file_count", 0),
        "added": added,
        "removed": removed,
        "changed": changed,
    }


def _parse_drive_kv(spec: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in spec.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _matches_host_block_or_boot(candidate: str) -> bool:
    for prefix in _HOST_BLOCK_PREFIXES:
        if candidate == prefix or candidate.startswith(prefix):
            return True
    return False


def _extract_blockdev_paths(obj: Any) -> list[str]:
    paths: list[str] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if k in ("filename", "file", "path") and isinstance(v, str) and v.strip():
                paths.append(v.strip())
            elif isinstance(v, (Mapping, list, tuple)):
                paths.extend(_extract_blockdev_paths(v))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            paths.extend(_extract_blockdev_paths(item))
    return paths


def _assert_safe_host_path(
    raw_path: str,
    eph_resolved: pathlib.Path,
    *,
    flag_desc: str,
    require_readonly_if_non_ephemeral: bool,
    is_readonly: bool,
) -> None:
    cleaned = raw_path.strip()
    if not cleaned:
        raise ValueError(f"{flag_desc} entry missing path")

    candidates = [cleaned, os.path.normpath(cleaned), os.path.abspath(cleaned)]
    raw_obj = pathlib.Path(cleaned)
    try:
        resolved_obj = raw_obj.resolve(strict=False)
        candidates.append(str(resolved_obj))
    except OSError:
        resolved_obj = pathlib.Path(os.path.abspath(cleaned))

    is_sym = False
    try:
        is_sym = raw_obj.is_symlink()
    except OSError:
        is_sym = False

    if is_sym:
        try:
            link_target = os.readlink(raw_obj)
            candidates.append(link_target)
            candidates.append(os.path.normpath(link_target))
            if not os.path.isabs(link_target):
                candidates.append(
                    str((raw_obj.parent / link_target).resolve(strict=False))
                )
        except OSError:
            pass

    for cand in candidates:
        if _matches_host_block_or_boot(cand):
            raise ValueError(f"Host device/boot path forbidden in {flag_desc}: {cleaned}")

    for check_p in (raw_obj, resolved_obj):
        try:
            st = check_p.stat()
            if stat.S_ISBLK(st.st_mode):
                raise ValueError(
                    f"Host device/boot path forbidden in {flag_desc}: {cleaned}"
                )
        except OSError:
            pass

    try:
        raw_abs = pathlib.Path(os.path.abspath(cleaned))
        raw_in_eph = raw_abs.is_relative_to(eph_resolved)
    except OSError:
        raw_in_eph = False

    try:
        resolved_in_eph = resolved_obj.is_relative_to(eph_resolved)
    except OSError:
        resolved_in_eph = False

    if is_sym and raw_in_eph and not resolved_in_eph:
        raise ValueError(
            f"Symlink inside ephemeral sandbox resolves outside sandbox in {flag_desc}: {cleaned}"
        )
    if is_sym and not resolved_in_eph and not is_readonly:
        raise ValueError(
            f"Writable symlink target outside ephemeral sandbox forbidden in {flag_desc}: {cleaned}"
        )

    inside_ephemeral = resolved_in_eph and (not is_sym or raw_in_eph)
    if require_readonly_if_non_ephemeral and not inside_ephemeral and not is_readonly:
        raise ValueError(
            f"Non-ephemeral {flag_desc} must declare readonly=on: {cleaned}"
        )


def _iter_normalized_qemu_flags(cmd: Sequence[str]) -> list[tuple[str, str | None]]:
    out: list[tuple[str, str | None]] = []
    takes_arg = {
        "-drive",
        "-cdrom",
        "-fda",
        "-fdb",
        "-sd",
        "-pflash",
        "-mtdblock",
        "-blockdev",
        "-hda",
        "-hdb",
        "-hdc",
        "-hdd",
        "-kernel",
        "-initrd",
        "-bios",
    }
    i = 1
    while i < len(cmd):
        tok = cmd[i]
        norm = tok[1:] if tok.startswith("--") else tok
        if "=" in norm and norm.startswith("-"):
            flag_name, inline_val = norm.split("=", 1)
            out.append((flag_name, inline_val))
            i += 1
            continue
        if norm in takes_arg:
            if i + 1 >= len(cmd):
                raise ValueError(f"QEMU flag {tok} missing required argument")
            out.append((norm, cmd[i + 1]))
            i += 2
            continue
        out.append((norm, None))
        i += 1
    return out


def validate_qemu_cmd_safety(
    cmd: Sequence[str],
    ephemeral_dir: pathlib.Path,
) -> None:
    """Assert that a QEMU command cannot touch host block devices or persistent disks."""
    if not cmd or pathlib.Path(cmd[0]).name != "qemu-system-x86_64":
        raise ValueError("QEMU command must invoke qemu-system-x86_64")

    parsed_flags = _iter_normalized_qemu_flags(cmd)
    flag_names = {name for name, _val in parsed_flags}
    if "-enable-kvm" not in flag_names:
        raise ValueError("Isolated KVM command must include -enable-kvm")
    if "-no-reboot" not in flag_names:
        raise ValueError("Isolated KVM command must include -no-reboot")

    eph_resolved = ephemeral_dir.resolve(strict=False)
    for flag_name, val in parsed_flags:
        if flag_name in ("-hda", "-hdb", "-hdc", "-hdd"):
            raise ValueError(f"Legacy writable disk flag {flag_name} is forbidden")
        if flag_name == "-drive":
            assert val is not None
            kv = _parse_drive_kv(val)
            file_arg = kv.get("file") or kv.get("filename") or ""
            if not file_arg:
                raise ValueError("-drive entry missing file=")
            is_ro = kv.get("readonly") == "on" or kv.get("read-only") == "on"
            _assert_safe_host_path(
                file_arg,
                eph_resolved,
                flag_desc="-drive",
                require_readonly_if_non_ephemeral=True,
                is_readonly=is_ro,
            )
        elif flag_name == "-blockdev":
            assert val is not None
            spec = val.strip()
            raw_json = spec[5:] if spec.startswith("json:") else spec
            if raw_json.startswith("{"):
                try:
                    bd_obj = json.loads(raw_json)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON in -blockdev: {spec}") from exc
                is_ro = bool(bd_obj.get("read-only") is True)
                for bpath in _extract_blockdev_paths(bd_obj):
                    _assert_safe_host_path(
                        bpath,
                        eph_resolved,
                        flag_desc="-blockdev",
                        require_readonly_if_non_ephemeral=True,
                        is_readonly=is_ro,
                    )
            else:
                kv = _parse_drive_kv(spec)
                is_ro = kv.get("read-only") == "on" or kv.get("readonly") == "on"
                for key in ("file.filename", "filename", "file", "path"):
                    if key in kv and kv[key]:
                        _assert_safe_host_path(
                            kv[key],
                            eph_resolved,
                            flag_desc="-blockdev",
                            require_readonly_if_non_ephemeral=True,
                            is_readonly=is_ro,
                        )
        elif flag_name in ("-cdrom", "-kernel", "-initrd", "-bios"):
            assert val is not None
            _assert_safe_host_path(
                val,
                eph_resolved,
                flag_desc=flag_name,
                require_readonly_if_non_ephemeral=False,
                is_readonly=True,
            )
        elif flag_name in ("-fda", "-fdb", "-sd", "-pflash", "-mtdblock"):
            assert val is not None
            _assert_safe_host_path(
                val,
                eph_resolved,
                flag_desc=flag_name,
                require_readonly_if_non_ephemeral=True,
                is_readonly=False,
            )


def build_isolated_qemu_iso_cmd(
    iso_path: pathlib.Path,
    ovmf_code: pathlib.Path,
    ovmf_vars_copy: pathlib.Path,
    serial_log: pathlib.Path,
    monitor_socket: pathlib.Path,
    ephemeral_dir: pathlib.Path,
    *,
    qemu_bin: str = "qemu-system-x86_64",
    memory_mb: int = 768,
    smp: int = 2,
) -> list[str]:
    """Construct a read-only OVMF+KVM QEMU command for an ISO sandbox check."""
    mem = max(256, min(2048, int(memory_mb)))
    cpus = max(1, min(4, int(smp)))
    cmd = [
        qemu_bin,
        "-enable-kvm",
        "-machine",
        "q35",
        "-cpu",
        "host",
        "-m",
        f"{mem}M",
        "-smp",
        str(cpus),
        "-drive",
        f"if=pflash,format=raw,readonly=on,file={ovmf_code}",
        "-drive",
        f"if=pflash,format=raw,file={ovmf_vars_copy}",
        "-drive",
        f"file={iso_path},media=cdrom,readonly=on,if=ide",
        "-boot",
        "d",
        "-netdev",
        "user,id=net0",
        "-device",
        "virtio-net-pci,netdev=net0",
        "-vga",
        "none",
        "-device",
        "VGA,xres=1024,yres=768",
        "-display",
        "none",
        "-serial",
        f"file:{serial_log}",
        "-monitor",
        f"unix:{monitor_socket},server,nowait",
        "-no-reboot",
    ]
    validate_qemu_cmd_safety(cmd, ephemeral_dir)
    return cmd


def build_isolated_qemu_kernel_cmd(
    kernel_path: pathlib.Path,
    initramfs_path: pathlib.Path,
    serial_log: pathlib.Path,
    ephemeral_dir: pathlib.Path,
    *,
    cmdline: str = "console=ttyS0,115200 zoe.autotest=1 quiet loglevel=3",
    qemu_bin: str = "qemu-system-x86_64",
    memory_mb: int = 768,
    smp: int = 2,
) -> list[str]:
    """Construct a direct -kernel/-initrd KVM QEMU sandbox command with zero host disks."""
    mem = max(256, min(2048, int(memory_mb)))
    cpus = max(1, min(4, int(smp)))
    cmd = [
        qemu_bin,
        "-enable-kvm",
        "-machine",
        "q35",
        "-cpu",
        "host",
        "-m",
        f"{mem}M",
        "-smp",
        str(cpus),
        "-kernel",
        str(kernel_path),
        "-initrd",
        str(initramfs_path),
        "-append",
        cmdline,
        "-netdev",
        "user,id=net0",
        "-device",
        "virtio-net-pci,netdev=net0",
        "-display",
        "none",
        "-serial",
        f"file:{serial_log}",
        "-monitor",
        "none",
        "-no-reboot",
        "-snapshot",
    ]
    validate_qemu_cmd_safety(cmd, ephemeral_dir)
    return cmd


def _clean_serial_text(raw: str) -> str:
    text = _ANSI_RE.sub(" ", raw)
    return re.sub(r"\s+", " ", text).strip()


def _extract_boot_markers(serial_text: str) -> list[str]:
    return [m for m in _BOOT_MARKERS if m in serial_text]


def _inspect_ppm_framebuffer(ppm_path: pathlib.Path) -> dict[str, Any]:
    if not ppm_path.is_file():
        return {"captured": False, "non_blank": False}
    data = ppm_path.read_bytes()
    nl1 = data.find(b"\n")
    nl2 = data.find(b"\n", nl1 + 1) if nl1 >= 0 else -1
    nl3 = data.find(b"\n", nl2 + 1) if nl2 >= 0 else -1
    if nl3 < 0 or not data.startswith(b"P6\n"):
        return {"captured": True, "size_bytes": len(data), "non_blank": False}
    header_dims = data[nl1 + 1 : nl2].decode("ascii", errors="ignore").split()
    width = int(header_dims[0]) if len(header_dims) >= 2 else 0
    height = int(header_dims[1]) if len(header_dims) >= 2 else 0
    pixels = data[nl3 + 1 :]
    sampled_colors = {
        pixels[i : i + 3] for i in range(0, max(0, len(pixels) - 2), 192)
    }
    non_zero_samples = sum(1 for b in pixels[::64] if b != 0)
    return {
        "captured": True,
        "size_bytes": len(data),
        "width": width,
        "height": height,
        "non_zero_samples": non_zero_samples,
        "unique_sampled_colors": len(sampled_colors),
        "non_blank": bool(non_zero_samples > 0 and len(sampled_colors) > 1),
    }


def _send_monitor_commands(mon_sock: pathlib.Path, commands: Sequence[str]) -> bool:
    if not mon_sock.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(3.0)
            sock.connect(str(mon_sock))
            payload = "".join(f"{c}\n" for c in commands).encode("utf-8")
            sock.sendall(payload)
            time.sleep(0.4)
        return True
    except OSError:
        return False


def _resolve_sandbox_iso(iso_path: str | pathlib.Path | None) -> pathlib.Path:
    if iso_path is not None:
        p = pathlib.Path(iso_path).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Sandbox ISO not found: {p}")
        return p
    found = _first_existing(DEFAULT_ISO_CANDIDATES)
    if found is None:
        raise FileNotFoundError(
            "No sandbox ISO found under /home/cowboy/.zoe/os-build/"
        )
    return found


def run_isolated_kvm_boot_check(
    iso_path: str | pathlib.Path | None = None,
    timeout_s: float = 35.0,
    memory_mb: int = 768,
) -> dict[str, Any]:
    """Boot an ISO in an isolated ephemeral OVMF+KVM VM and verify serial + framebuffer."""
    caps = probe_kvm_capabilities()
    if not caps["sandbox_ready"]:
        raise RuntimeError(
            f"KVM sandbox prerequisites missing: kvm_rw={caps['kvm_rw_access']}, "
            f"qemu={caps['qemu_system_x86_64']}, ovmf={caps['ovmf_code']}, "
            f"virt_flags={caps['cpu_virt_flags']}"
        )

    iso = _resolve_sandbox_iso(iso_path)
    ovmf_code = pathlib.Path(caps["ovmf_code"])
    ovmf_vars_src = (
        pathlib.Path(caps["ovmf_vars"]) if caps["ovmf_vars"] else None
    )
    boot_before = snapshot_host_boot()

    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="zoe_kvm_iso_") as tmp_dir:
        tmp_path = pathlib.Path(tmp_dir)
        serial_log = tmp_path / "serial.log"
        mon_sock = tmp_path / "monitor.sock"
        ppm_path = tmp_path / "framebuffer.ppm"
        ovmf_vars_copy = tmp_path / "OVMF_VARS.fd"

        if ovmf_vars_src is not None and ovmf_vars_src.is_file():
            shutil.copy2(ovmf_vars_src, ovmf_vars_copy)
        else:
            ovmf_vars_copy.write_bytes(b"\x00" * (540 * 1024))

        cmd = build_isolated_qemu_iso_cmd(
            iso_path=iso,
            ovmf_code=ovmf_code,
            ovmf_vars_copy=ovmf_vars_copy,
            serial_log=serial_log,
            monitor_socket=mon_sock,
            ephemeral_dir=tmp_path,
            qemu_bin=str(caps["qemu_system_x86_64"]),
            memory_mb=memory_mb,
        )

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        markers: list[str] = []
        raw_serial = ""
        try:
            deadline = t0 + max(5.0, float(timeout_s))
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                if serial_log.is_file():
                    raw_serial = serial_log.read_text(encoding="utf-8", errors="ignore")
                    markers = _extract_boot_markers(raw_serial)
                    if "ZOE_OS_FB_OK" in markers or "ZOE_OS_POWEROFF" in markers:
                        time.sleep(0.8)
                        break
                time.sleep(0.5)

            if proc.poll() is None:
                _send_monitor_commands(mon_sock, [f"screendump {ppm_path}", "quit"])
                try:
                    proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5.0)
            else:
                proc.wait(timeout=2.0)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5.0)

        stderr_text = ""
        if proc.stderr is not None:
            stderr_text = proc.stderr.read().decode("utf-8", errors="ignore").strip()
        if serial_log.is_file():
            raw_serial = serial_log.read_text(encoding="utf-8", errors="ignore")
        markers = _extract_boot_markers(raw_serial)
        clean_serial = _clean_serial_text(raw_serial)
        framebuffer = _inspect_ppm_framebuffer(ppm_path)

    elapsed_s = round(time.monotonic() - t0, 2)
    boot_after = snapshot_host_boot()
    boot_proof = verify_host_boot_unchanged(boot_before, boot_after)

    passed = bool(
        "ZOE_OS_BOOT_OK" in markers
        and framebuffer.get("non_blank", False)
        and boot_proof["unchanged"]
    )

    return {
        "contract": "zoe-kvm-sandbox-report/v1",
        "mode": "ovmf_iso_boot",
        "tested_utc": _utc_now_iso(),
        "passed": passed,
        "iso_path": str(iso),
        "iso_size_bytes": int(iso.stat().st_size),
        "qemu_cmd": cmd,
        "elapsed_s": elapsed_s,
        "qemu_returncode": proc.returncode,
        "qemu_stderr": stderr_text,
        "boot_markers": markers,
        "serial_bytes": len(raw_serial.encode("utf-8", errors="ignore")),
        "serial_tail": clean_serial[-800:],
        "framebuffer": framebuffer,
        "host_boot_integrity": boot_proof,
        "constitutional": constitutional_metadata(),
    }


def run_isolated_kernel_initramfs_smoke(
    kernel_path: str | pathlib.Path | None = None,
    initramfs_path: str | pathlib.Path | None = None,
    iso_fallback: str | pathlib.Path | None = None,
    cmdline: str = "console=ttyS0,115200 zoe.autotest=1 quiet loglevel=3",
    timeout_s: float = 30.0,
    memory_mb: int = 768,
) -> dict[str, Any]:
    """Boot a kernel+initramfs directly inside KVM without touching host /boot."""
    caps = probe_kvm_capabilities()
    if not caps["kvm_rw_access"] or not caps["qemu_system_x86_64"]:
        raise RuntimeError("KVM or qemu-system-x86_64 unavailable for kernel smoke test")

    boot_before = snapshot_host_boot()
    t0 = time.monotonic()

    with tempfile.TemporaryDirectory(prefix="zoe_kvm_kern_") as tmp_dir:
        tmp_path = pathlib.Path(tmp_dir)
        serial_log = tmp_path / "serial.log"

        if kernel_path is not None and initramfs_path is not None:
            k_path = pathlib.Path(kernel_path).expanduser().resolve()
            r_path = pathlib.Path(initramfs_path).expanduser().resolve()
            if not k_path.is_file() or not r_path.is_file():
                raise FileNotFoundError("Provided kernel_path or initramfs_path missing")
            source_desc = f"direct:{k_path.name}+{r_path.name}"
        else:
            if not caps["xorriso"]:
                raise RuntimeError("xorriso required to extract sandbox kernel/initrd from ISO")
            iso = _resolve_sandbox_iso(iso_fallback)
            k_path = tmp_path / "vmlinuz"
            r_path = tmp_path / "initrd.img"
            subprocess.run(
                [
                    str(caps["xorriso"]),
                    "-indev",
                    str(iso),
                    "-osirrox",
                    "on",
                    "-extract",
                    "/boot/vmlinuz",
                    str(k_path),
                    "-extract",
                    "/boot/initrd.img",
                    str(r_path),
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=15.0,
            )
            source_desc = f"extracted_from_iso:{iso}"

        cmd = build_isolated_qemu_kernel_cmd(
            kernel_path=k_path,
            initramfs_path=r_path,
            serial_log=serial_log,
            ephemeral_dir=tmp_path,
            cmdline=cmdline,
            qemu_bin=str(caps["qemu_system_x86_64"]),
            memory_mb=memory_mb,
        )

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        raw_serial = ""
        markers: list[str] = []
        try:
            deadline = t0 + max(5.0, float(timeout_s))
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                if serial_log.is_file():
                    raw_serial = serial_log.read_text(encoding="utf-8", errors="ignore")
                    markers = _extract_boot_markers(raw_serial)
                    if "ZOE_OS_POWEROFF" in markers:
                        break
                time.sleep(0.4)
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=4.0)
            else:
                proc.wait(timeout=2.0)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=4.0)

        stderr_text = ""
        if proc.stderr is not None:
            stderr_text = proc.stderr.read().decode("utf-8", errors="ignore").strip()
        if serial_log.is_file():
            raw_serial = serial_log.read_text(encoding="utf-8", errors="ignore")
        markers = _extract_boot_markers(raw_serial)
        clean_serial = _clean_serial_text(raw_serial)

    elapsed_s = round(time.monotonic() - t0, 2)
    boot_after = snapshot_host_boot()
    boot_proof = verify_host_boot_unchanged(boot_before, boot_after)

    passed = bool(
        "ZOE_OS_BOOT_OK" in markers
        and ("ZOE_OS_POWEROFF" in markers or "ZOE_OS_READY_FOR_INPUT" in markers)
        and boot_proof["unchanged"]
    )

    return {
        "contract": "zoe-kvm-sandbox-report/v1",
        "mode": "direct_kernel_initramfs_autotest",
        "tested_utc": _utc_now_iso(),
        "passed": passed,
        "artifact_source": source_desc,
        "cmdline": cmdline,
        "qemu_cmd": cmd,
        "elapsed_s": elapsed_s,
        "qemu_returncode": proc.returncode,
        "qemu_stderr": stderr_text,
        "boot_markers": markers,
        "serial_bytes": len(raw_serial.encode("utf-8", errors="ignore")),
        "serial_tail": clean_serial[-800:],
        "host_boot_integrity": boot_proof,
        "constitutional": constitutional_metadata(),
    }
