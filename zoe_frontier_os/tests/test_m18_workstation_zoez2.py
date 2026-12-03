"""Tests for Milestone M1 (M18): Workstation Profiling, ZOEZ2 & crypto_engine Integration."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import tempfile
import threading
from unittest import mock
import urllib.error
import urllib.request
import zlib

import pytest

import zoe_frontier_os as zfo
from zoe_frontier_os import core as zfo_core
from zoe_frontier_os.cli import main as cli_main
from zoe_frontier_os.core.crypto_engine import compress_zoez2, decompress_zoez2
from zoe_frontier_os.core.workstation import (
    MAX_ZOEZ2_ARCHIVE_BYTES,
    MAX_ZOEZ2_FRAME_BYTES,
    WORKSTATION_BENCH_CONTRACT,
    build_phase_b_recommendations,
    capture_workstation_profile,
    compact_to_zoez2,
    unpack_zoez2_file,
    verify_zoez2_file,
    write_workstation_artifact,
)
from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.desktop.web_server import create_server
from zoe_frontier_os.desktop.workbench import (
    WorkbenchSession,
    build_workbench_desktop_html,
)
from zoe_frontier_os.docs_library.verify_invariants import verify_invariants
from zoe_frontier_os.teamwork.seats import SeatRegistry


_REPO_PACKAGE_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _http_raw(
    url: str,
    method: str = "GET",
    raw_body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    hdrs = dict(headers or {})
    if raw_body is not None and "Content-Type" not in hdrs:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=raw_body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        return exc.code, json.loads(body)


def test_package_reexports_crypto_and_workstation_symbols() -> None:
    expected = (
        "CpuCryptoProfile",
        "BenchEntry",
        "ZoeDigestStream",
        "detect_cpu_crypto_profile",
        "compress_zoez2",
        "decompress_zoez2",
        "benchmark_algorithms",
        "constant_time_equal",
        "WORKSTATION_BENCH_CONTRACT",
        "MAX_ZOEZ2_FRAME_BYTES",
        "capture_workstation_profile",
        "compact_to_zoez2",
        "verify_zoez2_file",
        "unpack_zoez2_file",
        "build_phase_b_recommendations",
        "write_workstation_artifact",
    )
    for sym in expected:
        assert hasattr(zfo_core, sym), f"Missing {sym} on zoe_frontier_os.core"
        assert hasattr(zfo, sym), f"Missing {sym} on zoe_frontier_os"


def test_workstation_profile_schema_and_recommendations(tmp_path: pathlib.Path) -> None:
    prof_fast = capture_workstation_profile(phase="before", run_bench=False)
    assert prof_fast["contract"] == WORKSTATION_BENCH_CONTRACT
    assert prof_fast["phase"] == "before"
    assert prof_fast["crypto_bench"] == []
    assert prof_fast["zoez2_bench"]["sample_bytes"] == 0
    assert prof_fast["memory"]["total_mib"] >= 0
    assert isinstance(prof_fast["storage"], list)
    assert prof_fast["constitutional"]["advisory_only"] is True
    assert prof_fast["constitutional"]["clinical_action_authorized"] is False
    assert prof_fast["constitutional"]["sentience_claimed"] is False
    assert prof_fast["constitutional"]["zoe_clone_claimed"] is False
    assert prof_fast["constitutional"]["executed"] is False
    json.dumps(prof_fast, allow_nan=False, sort_keys=True)

    prof_bench = capture_workstation_profile(
        phase="after_phase_a", run_bench=True, bench_megabytes=1
    )
    assert prof_bench["phase"] == "after_phase_a"
    assert [b["algorithm"] for b in prof_bench["crypto_bench"]] == [
        "SHA256",
        "SHA384",
        "SHA512",
    ]
    assert prof_bench["zoez2_bench"]["sha384_verified"] is True
    assert prof_bench["zoez2_bench"]["compressed_bytes"] < prof_bench["zoez2_bench"]["sample_bytes"]

    art = write_workstation_artifact(prof_bench, tmp_path / "bench.json")
    assert art.is_file()
    assert json.loads(art.read_text(encoding="utf-8"))["contract"] == WORKSTATION_BENCH_CONTRACT

    recs = build_phase_b_recommendations(
        {
            "memory": {"zram_devices": [], "swap_used_mib": 1024, "swap_total_mib": 4096},
            "storage": [{"mount": "/media/cowboy/research", "fstype": "fuseblk", "use_pct": 94.0}],
        }
    )
    assert recs["advisory_only"] is True
    assert recs["executed"] is False
    assert recs["requires_user_approval"] is True
    ids = {r["id"] for r in recs["recommendations"]}
    assert {"SYS-01", "SYS-02", "SYS-03", "STORAGE-WARN"}.issubset(ids)

    with pytest.raises(ValueError, match="phase"):
        capture_workstation_profile(phase="invalid_phase")
    with pytest.raises(ValueError, match="bench_megabytes"):
        capture_workstation_profile(bench_megabytes=65)


def test_zoez2_file_compaction_roundtrip_and_bitflip_rejection(tmp_path: pathlib.Path) -> None:
    src = tmp_path / "telemetry.jsonl"
    raw = (b'{"sister":"tosi","cnsa":2.0,"status":"verified"}\n') * 250
    src.write_bytes(raw)

    packed_info = compact_to_zoez2(src, algorithm="sha384")
    assert packed_info["ok"] is True
    assert packed_info["non_destructive"] is True
    assert packed_info["source_preserved"] is True
    assert src.read_bytes() == raw
    zoez2_path = pathlib.Path(packed_info["dst_path"])
    assert zoez2_path.is_file()
    assert packed_info["compressed_bytes"] < packed_info["original_bytes"] // 2

    ver_info = verify_zoez2_file(zoez2_path)
    assert ver_info["verified"] is True
    assert ver_info["algorithm"] == "sha384"
    assert ver_info["restored_bytes"] == len(raw)

    restored_path = tmp_path / "telemetry.restored.jsonl"
    unpacked_info = unpack_zoez2_file(zoez2_path, dst_path=restored_path)
    assert unpacked_info["verified"] is True
    assert restored_path.read_bytes() == raw

    corrupted = tmp_path / "corrupted.zoez2"
    blob = bytearray(zoez2_path.read_bytes())
    blob[20] ^= 0x01
    corrupted.write_bytes(bytes(blob))
    with pytest.raises(ValueError, match="mismatch|corrupted|bit-flip"):
        verify_zoez2_file(corrupted)


def test_zoez2_enforces_64mib_and_path_safety_before_reading(tmp_path: pathlib.Path) -> None:
    real_file = tmp_path / "real.txt"
    real_file.write_bytes(b"hello zoe")
    symlink_file = tmp_path / "link.txt"
    symlink_file.symlink_to(real_file)

    with pytest.raises(ValueError, match="symlink"):
        compact_to_zoez2(symlink_file)
    with pytest.raises(ValueError, match="symlink"):
        verify_zoez2_file(symlink_file)
    with pytest.raises(ValueError, match="regular file"):
        compact_to_zoez2(tmp_path)

    oversize = tmp_path / "oversize_sparse.bin"
    with oversize.open("wb") as fh:
        fh.seek(MAX_ZOEZ2_FRAME_BYTES)
        fh.write(b"X")
    assert oversize.stat().st_size == MAX_ZOEZ2_FRAME_BYTES + 1

    oversize_archive = tmp_path / "oversize_archive.zoez2"
    with oversize_archive.open("wb") as fh:
        fh.seek(MAX_ZOEZ2_ARCHIVE_BYTES)
        fh.write(b"X")
    assert oversize_archive.stat().st_size == MAX_ZOEZ2_ARCHIVE_BYTES + 1

    with mock.patch.object(
        pathlib.Path,
        "read_bytes",
        side_effect=AssertionError("read_bytes must not be called on oversize files"),
    ):
        with pytest.raises(ValueError, match="64 MiB"):
            compact_to_zoez2(oversize)
        with pytest.raises(ValueError, match="64 MiB"):
            verify_zoez2_file(oversize_archive)
        with pytest.raises(ValueError, match="64 MiB"):
            unpack_zoez2_file(oversize_archive)

    # Boundary: an incompressible 64 MiB payload + ZOEZ2/DEFLATE framing (~64 MiB + 5194 B)
    # exceeds MAX_ZOEZ2_FRAME_BYTES but MUST pass verify_zoez2_file & unpack_zoez2_file size guard.
    near_limit_archive = tmp_path / "incompressible_64m_framed.zoez2"
    with near_limit_archive.open("wb") as fh:
        fh.seek(MAX_ZOEZ2_FRAME_BYTES + 5193)
        fh.write(b"Z")
    assert near_limit_archive.stat().st_size == MAX_ZOEZ2_FRAME_BYTES + 5194
    assert near_limit_archive.stat().st_size <= MAX_ZOEZ2_ARCHIVE_BYTES

    with (
        mock.patch.object(pathlib.Path, "read_bytes", return_value=b"ZOEZ2-MOCK"),
        mock.patch(
            "zoe_frontier_os.core.workstation.decompress_zoez2",
            return_value=(b"ok", "sha384"),
        ),
    ):
        ver_near = verify_zoez2_file(near_limit_archive)
        assert ver_near["verified"] is True
        assert ver_near["restored_bytes"] == 2
        unpacked_near_dst = tmp_path / "incompressible_64m_framed.out"
        unp_near = unpack_zoez2_file(near_limit_archive, dst_path=unpacked_near_dst)
        assert unp_near["verified"] is True
    assert unpacked_near_dst.read_bytes() == b"ok"

    # Also verify decompress_zoez2 rejects declared length > 64 MiB and decompression bombs
    with pytest.raises(ValueError, match="too large"):
        decompress_zoez2(
            b"ZOEZ2\x38" + struct.pack(">I", MAX_ZOEZ2_FRAME_BYTES + 1) + (b"\x00" * 48) + b"\x03\x00"
        )
    bomb_body = zlib.compress(b"A" * 2048, level=9)[2:-4]
    bomb_env = b"ZOEZ2\x38" + struct.pack(">I", 10) + hashlib.sha384(b"A" * 10).digest() + bomb_body
    with pytest.raises(ValueError, match="exceeds declared length"):
        decompress_zoez2(bomb_env)


def test_cli_crypto_and_workstation_json(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli_main(["crypto", "profile", "--json"]) == 0
    prof = json.loads(capsys.readouterr().out)
    assert prof["ok"] is True
    assert prof["arch"]
    assert prof["executed"] is False

    assert cli_main(["crypto", "bench", "--megabytes", "1", "--json"]) == 0
    bench = json.loads(capsys.readouterr().out)
    assert bench["megabytes"] == 1
    assert len(bench["crypto_bench"]) == 3

    assert cli_main(["crypto", "bench", "--megabytes", "65", "--json"]) == 2
    capsys.readouterr()

    src = tmp_path / "sample.log"
    src.write_bytes(b"ZOEZ2-CLI-TEST-" * 100)
    zpath = tmp_path / "sample.log.zoez2"
    upath = tmp_path / "sample.out.log"

    assert cli_main(["crypto", "pack", str(src), "--dst", str(zpath), "--json"]) == 0
    pack_out = json.loads(capsys.readouterr().out)
    assert pack_out["source_preserved"] is True

    assert cli_main(["crypto", "unpack", str(zpath), "--verify-only", "--json"]) == 0
    ver_out = json.loads(capsys.readouterr().out)
    assert ver_out["verified"] is True

    assert cli_main(["crypto", "unpack", str(zpath), "--dst", str(upath), "--json"]) == 0
    unp_out = json.loads(capsys.readouterr().out)
    assert unp_out["verified"] is True
    assert upath.read_bytes() == src.read_bytes()

    ws_out_file = tmp_path / "ws_profile.json"
    assert (
        cli_main(
            [
                "workstation",
                "profile",
                "--phase",
                "before",
                "--recommendations",
                "--out",
                str(ws_out_file),
                "--json",
            ]
        )
        == 0
    )
    ws_prof = json.loads(capsys.readouterr().out)
    assert ws_prof["contract"] == WORKSTATION_BENCH_CONTRACT
    assert ws_prof["phase_b_recommendations"]["advisory_only"] is True
    assert ws_out_file.is_file()

    assert cli_main(["workstation", "bench", "--megabytes", "1", "--json"]) == 0
    ws_bench = json.loads(capsys.readouterr().out)
    assert ws_bench["zoez2_bench"]["sha384_verified"] is True
    assert len(ws_bench["crypto_bench"]) == 3


def test_http_workstation_crypto_endpoints_and_workbench_integrity(
    tmp_path: pathlib.Path,
) -> None:
    shell = DesktopShell(
        workspace=str(tmp_path / "workspace"),
        state_dir=str(tmp_path / "state"),
        scrap_dir=str(tmp_path / "scrap"),
        snapshot_dir=str(tmp_path / "snapshots"),
    )
    reg = SeatRegistry(registry_path=str(tmp_path / "config" / "honeycomb_rooms.json"))
    html_doc = build_workbench_desktop_html(reg, shell)
    assert html_doc.count('class="tab-btn') == 12
    assert "workstationDiagnosticsPanel" in html_doc
    m = re.search(r"<script>(.*?)</script>", html_doc, re.S)
    assert m is not None
    if shutil.which("node"):
        js_file = tmp_path / "workbench_m18.js"
        js_file.write_text(m.group(1), encoding="utf-8")
        proc = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr

    sess = WorkbenchSession(reg, shell)
    ws_tool_res = sess.run_tool("workstation_profile", {"phase": "before", "run_bench": False})
    assert ws_tool_res["contract"] == WORKSTATION_BENCH_CONTRACT
    cb_tool_res = sess.run_tool("crypto_bench", {"megabytes": 1})
    assert cb_tool_res["megabytes"] == 1
    assert len(cb_tool_res["crypto_bench"]) == 3

    srv = create_server("127.0.0.1", 0, registry=reg, shell=shell)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        st, prof = _http_raw(f"{base}/api/workstation/profile")
        assert st == 200
        assert prof["contract"] == WORKSTATION_BENCH_CONTRACT
        assert prof["loopback_only"] is True
        assert prof["crypto_bench"] == []
        assert prof["constitutional"]["executed"] is False

        st_get, bench_get = _http_raw(f"{base}/api/crypto/bench?megabytes=1")
        assert st_get == 200
        assert bench_get["megabytes"] == 1
        assert len(bench_get["crypto_bench"]) == 3

        st_post, bench_post = _http_raw(
            f"{base}/api/crypto/bench",
            method="POST",
            raw_body=json.dumps({"megabytes": 2}).encode("utf-8"),
        )
        assert st_post == 200
        assert bench_post["megabytes"] == 2

        for bad_q in ("0", "65", "-1", "abc", "NaN", "1.5", "true", ""):
            st_bad, err_bad = _http_raw(f"{base}/api/crypto/bench?megabytes={bad_q}")
            assert st_bad == 400, f"Expected 400 for megabytes={bad_q!r}, got {st_bad}"
            assert err_bad["ok"] is False

        for bad_raw in (
            b'{"megabytes": 0}',
            b'{"megabytes": 65}',
            b'{"megabytes": true}',
            b'{"megabytes": 2.5}',
            b'{"megabytes": null}',
            b'{"megabytes": NaN}',
            b'{"megabytes": Infinity}',
        ):
            st_bad_p, err_bad_p = _http_raw(
                f"{base}/api/crypto/bench",
                method="POST",
                raw_body=bad_raw,
            )
            assert st_bad_p == 400, f"Expected 400 for {bad_raw!r}, got {st_bad_p}"
            assert err_bad_p["ok"] is False

        st_host, _ = _http_raw(
            f"{base}/api/workstation/profile",
            headers={"Host": "evil.example:8780"},
        )
        assert st_host == 403

        st_orig, _ = _http_raw(
            f"{base}/api/crypto/bench",
            method="POST",
            raw_body=b'{"megabytes": 1}',
            headers={"Origin": "https://evil.example"},
        )
        assert st_orig == 403
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=2.0)


def test_repo_invariants_remain_pure_stdlib_and_zero_md() -> None:
    inv = verify_invariants(_REPO_PACKAGE_ROOT)
    assert inv["passed"] is True, inv
    assert inv["md_files_found"] == 0
    assert inv["third_party_core_imports"] == []


def test_zoez2_differential_header_edge_payloads_and_corruption(
    tmp_path: pathlib.Path,
) -> None:
    cases = [
        ("empty", b""),
        ("one_byte", b"\x42"),
        ("random_64k", os.urandom(64 * 1024)),
        ("rep_2m", b'{"sister":"mono","cnsa":2.0}\n' * 75000),
    ]
    for name, raw in cases:
        for alg, code_byte, digest_len, hash_fn in (
            ("sha384", 0x38, 48, hashlib.sha384),
            ("sha512", 0x52, 64, hashlib.sha512),
        ):
            src = tmp_path / f"{name}_{alg}.bin"
            src.write_bytes(raw)
            packed = compact_to_zoez2(src, algorithm=alg)
            zpath = pathlib.Path(packed["dst_path"])
            blob = zpath.read_bytes()

            assert blob[:5] == b"ZOEZ2"
            assert blob[5] == code_byte
            (hdr_len,) = struct.unpack(">I", blob[6:10])
            assert hdr_len == len(raw)
            assert blob[10 : 10 + digest_len] == hash_fn(raw).digest()

            decomp = zlib.decompressobj(-15)
            restored_ind = decomp.decompress(blob[10 + digest_len :]) + decomp.flush()
            assert decomp.eof is True
            assert decomp.unused_data == b""
            assert restored_ind == raw

            unpacked_path = tmp_path / f"{name}_{alg}.out"
            unpack_res = unpack_zoez2_file(zpath, dst_path=unpacked_path)
            assert unpack_res["verified"] is True
            assert unpacked_path.read_bytes() == raw

    with pytest.raises(ValueError, match="does not exist"):
        compact_to_zoez2(tmp_path / "missing.bin")

    # Bit flips across magic, alg byte, length field, digest, and deflate stream
    flip_src = tmp_path / "flip_payload.txt"
    flip_src.write_bytes(b"ZOEZ2 bit-flip coverage payload " * 16)
    z_flip = pathlib.Path(compact_to_zoez2(flip_src, algorithm="sha384")["dst_path"])
    orig_blob = z_flip.read_bytes()
    for pos in (0, 4, 5, 6, 9, 10, 57, 58):
        mut = bytearray(orig_blob)
        mut[pos] ^= 0x01
        bad_file = tmp_path / f"mut_{pos}.zoez2"
        bad_file.write_bytes(bytes(mut))
        with pytest.raises(ValueError):
            verify_zoez2_file(bad_file)

    # Trailing unauthenticated garbage bytes after DEFLATE EOB must be rejected
    trailing_blob = compress_zoez2(b"zoez2-trailing-check", algorithm="sha384") + b"\x00"
    with pytest.raises(ValueError):
        decompress_zoez2(trailing_blob)


def test_http_workstation_crypto_additional_edge_guards(
    tmp_path: pathlib.Path,
) -> None:
    shell = DesktopShell(
        workspace=str(tmp_path / "workspace"),
        state_dir=str(tmp_path / "state"),
        scrap_dir=str(tmp_path / "scrap"),
        snapshot_dir=str(tmp_path / "snapshots"),
    )
    reg = SeatRegistry(registry_path=str(tmp_path / "config" / "honeycomb_rooms.json"))
    srv = create_server("127.0.0.1", 0, registry=reg, shell=shell)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for bad_q in ("Infinity", "-Infinity", "1&megabytes=2"):
            st_q, err_q = _http_raw(f"{base}/api/crypto/bench?megabytes={bad_q}")
            assert st_q == 400
            assert err_q["ok"] is False

        for bad_body in (b"{not-json", b"[]", b'{"megabytes": "1"}', b'{"megabytes": -Infinity}'):
            st_b, err_b = _http_raw(
                f"{base}/api/crypto/bench",
                method="POST",
                raw_body=bad_body,
            )
            assert st_b == 400
            assert err_b["ok"] is False

        oversized = b'{"megabytes": 1, "pad": "' + (b"A" * (1024 * 1024 + 64)) + b'"}'
        st_big, err_big = _http_raw(
            f"{base}/api/crypto/bench",
            method="POST",
            raw_body=oversized,
        )
        assert st_big == 413
        assert err_big["ok"] is False

        st_null_orig, _ = _http_raw(
            f"{base}/api/workstation/profile",
            headers={"Origin": "null"},
        )
        assert st_null_orig == 403
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=2.0)
