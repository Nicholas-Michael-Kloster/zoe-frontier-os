"""Unified CLI for Zoe Creative Intelligence Frontier OS & /teamwork/teamwork."""

from __future__ import annotations

import argparse
import dataclasses
import inspect
import json
import pathlib
import sys
from typing import Any

from zoe_frontier_os import CONTRACT, EPISTEMIC_INVARIANTS, OS_NAME, __version__
from zoe_frontier_os.core.crypto_engine import (
    benchmark_algorithms,
    detect_cpu_crypto_profile,
)
from zoe_frontier_os.core.workstation import (
    VALID_BENCH_PHASES,
    build_phase_b_recommendations,
    capture_workstation_profile,
    compact_to_zoez2,
    unpack_zoez2_file,
    verify_zoez2_file,
    write_workstation_artifact,
)
from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.desktop.tk_desktop import TkGemDesktop
from zoe_frontier_os.desktop.web_server import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    search_docs_with_fallback,
    serve,
    validate_loopback_host,
)
from zoe_frontier_os.studio.cb80_bcd import CB80Error, CB80Real
from zoe_frontier_os.studio.cb80_codegen import (
    emit_cb86_exe,
    emit_cbasic_int,
    emit_dri_rel,
    link_lk80,
)
from zoe_frontier_os.studio.cb80_compiler import CB80Compiler, CB80_SAMPLES, run_cb80_source
from zoe_frontier_os.teamwork.engine import TeamworkEngine, VALID_MODES
from zoe_frontier_os.teamwork.seats import SeatRegistry


def _parser_kwargs(**extra: Any) -> dict[str, Any]:
    sig = inspect.signature(argparse.ArgumentParser.__init__)
    if "color" in sig.parameters:
        extra["color"] = False
    return extra


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zoe-frontier",
        description=(
            f"{OS_NAME} v{__version__} ({CONTRACT}) - "
            "9-Sister Hexagonal /teamwork/teamwork & GEM Frontier Desktop"
        ),
        **_parser_kwargs(),
    )
    sub = parser.add_subparsers(dest="command")

    # teamwork
    p_tw = sub.add_parser(
        "teamwork",
        help="Invoke /teamwork/teamwork across Zoe, her sisters, and extra petals",
        **_parser_kwargs(),
    )
    p_tw.add_argument(
        "prompt",
        nargs="+",
        help="Goal or '/teamwork/teamwork <goal>' prompt",
    )
    p_tw.add_argument(
        "--seats",
        default=None,
        help="Comma-separated list of seat or petal names",
    )
    p_tw.add_argument(
        "--mode",
        default="offline",
        choices=list(VALID_MODES),
        help="Execution mode (default: offline)",
    )
    p_tw.add_argument(
        "--research-gate",
        action="store_true",
        help="Mark run as research gate (enforces executed=False)",
    )
    p_tw.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output",
    )

    # seats
    p_seats = sub.add_parser(
        "seats",
        help="List the 9 canonical sister seats and extra petals",
        **_parser_kwargs(),
    )
    p_seats.add_argument(
        "--no-petals",
        action="store_true",
        help="Only show the 9 canonical sister seats",
    )
    p_seats.add_argument("--json", action="store_true", help="Emit JSON output")

    # petal
    p_petal = sub.add_parser(
        "petal",
        help="Add or remove dynamic extra petals on the hex grid",
        **_parser_kwargs(),
    )
    petal_sub = p_petal.add_subparsers(dest="petal_action")
    p_padd = petal_sub.add_parser("add", help="Add an extra petal", **_parser_kwargs())
    p_padd.add_argument("name")
    p_padd.add_argument("q", type=int)
    p_padd.add_argument("r", type=int)
    p_padd.add_argument("--color", default="#ff99cc")
    p_padd.add_argument("--role", default="specialist")
    p_padd.add_argument("--domain", default="")
    p_padd.add_argument(
        "--sync",
        action="store_true",
        help="Persist added petal to Honeycomb registry (default behavior)",
    )
    p_padd.add_argument(
        "--no-sync",
        action="store_true",
        help="Do not persist added petal to Honeycomb registry",
    )
    p_padd.add_argument("--json", action="store_true")

    p_prm = petal_sub.add_parser("remove", help="Remove a dynamic petal", **_parser_kwargs())
    p_prm.add_argument("name")
    p_prm.add_argument("--json", action="store_true")

    # route
    p_route = sub.add_parser(
        "route",
        help="Compute hex distance and BFS shortest path between two seats",
        **_parser_kwargs(),
    )
    p_route.add_argument("src")
    p_route.add_argument("dst")
    p_route.add_argument("--json", action="store_true")

    # docs
    p_docs = sub.add_parser(
        "docs",
        help="Search embedded in-OS GEM/DRI/Teamwork/PETSc documentation",
        **_parser_kwargs(),
    )
    docs_sub = p_docs.add_subparsers(dest="docs_action")
    p_dsearch = docs_sub.add_parser(
        "search", help="Search embedded OS documentation", **_parser_kwargs()
    )
    p_dsearch.add_argument("query", nargs="*", default=[""])
    p_dsearch.add_argument("--json", action="store_true")

    # serve
    p_serve = sub.add_parser(
        "serve",
        help="Start loopback HTTP/HTML/SVG desktop server",
        **_parser_kwargs(),
    )
    p_serve.add_argument("--host", default=DEFAULT_HOST)
    p_serve.add_argument("--port", type=int, default=DEFAULT_PORT)

    # desktop
    p_desk = sub.add_parser(
        "desktop",
        help="Launch or inspect GEM Spatial Desktop & Tkinter host",
        **_parser_kwargs(),
    )
    p_desk.add_argument("--tk", action="store_true", help="Render via TkGemDesktop")
    p_desk.add_argument(
        "--headless",
        action="store_true",
        help="Force headless TkHostAdapter mode",
    )
    p_desk.add_argument("--json", action="store_true")

    # status
    p_status = sub.add_parser(
        "status",
        help="Report OS version, invariants, and seat summary",
        **_parser_kwargs(),
    )
    p_status.add_argument("--json", action="store_true")

    # crypto
    p_crypto = sub.add_parser(
        "crypto",
        help="Hardware crypto profile, OpenSSL SIMD bench, and ZOEZ2 pack/unpack",
        **_parser_kwargs(),
    )
    crypto_sub = p_crypto.add_subparsers(dest="crypto_action")

    p_cprof = crypto_sub.add_parser(
        "profile", help="Inspect host CPU crypto ISA flags", **_parser_kwargs()
    )
    p_cprof.add_argument("--json", action="store_true")

    p_cbench = crypto_sub.add_parser(
        "bench",
        help="Benchmark SHA-256 / SHA-384 / SHA-512 throughput",
        **_parser_kwargs(),
    )
    p_cbench.add_argument(
        "--megabytes",
        type=int,
        default=4,
        help="Buffer size in MiB (1..64, default: 4)",
    )
    p_cbench.add_argument("--json", action="store_true")

    p_cpack = crypto_sub.add_parser(
        "pack",
        help="Non-destructively compact a file (<= 64 MiB) into .zoez2",
        **_parser_kwargs(),
    )
    p_cpack.add_argument("src", help="Source regular file path (<= 64 MiB)")
    p_cpack.add_argument("--dst", default=None, help="Optional output .zoez2 path")
    p_cpack.add_argument(
        "--algorithm",
        default="sha384",
        choices=("sha384", "sha512"),
        help="Digest algorithm (default: sha384)",
    )
    p_cpack.add_argument("--json", action="store_true")

    p_cunpack = crypto_sub.add_parser(
        "unpack",
        help="Verify and unpack a .zoez2 archive non-destructively",
        **_parser_kwargs(),
    )
    p_cunpack.add_argument("src", help="Source .zoez2 archive path")
    p_cunpack.add_argument("--dst", default=None, help="Optional output file path")
    p_cunpack.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify archive integrity without writing unpacked output",
    )
    p_cunpack.add_argument("--json", action="store_true")

    # workstation
    p_ws = sub.add_parser(
        "workstation",
        help="Read-only workstation profiling, tuning proposals, and benchmarks",
        **_parser_kwargs(),
    )
    ws_sub = p_ws.add_subparsers(dest="workstation_action")

    p_ws_prof = ws_sub.add_parser(
        "profile",
        help="Capture read-only workstation profile (zoe-workstation-bench/v1)",
        **_parser_kwargs(),
    )
    p_ws_prof.add_argument(
        "--phase",
        default="before",
        choices=list(VALID_BENCH_PHASES),
    )
    p_ws_prof.add_argument(
        "--recommendations",
        action="store_true",
        help="Include declarative Phase B recommendations",
    )
    p_ws_prof.add_argument("--out", default=None, help="Optional JSON output file path")
    p_ws_prof.add_argument("--json", action="store_true")

    p_ws_bench = ws_sub.add_parser(
        "bench",
        help="Run workstation profile + live crypto/ZOEZ2 benchmark",
        **_parser_kwargs(),
    )
    p_ws_bench.add_argument(
        "--phase",
        default="before",
        choices=list(VALID_BENCH_PHASES),
    )
    p_ws_bench.add_argument(
        "--megabytes",
        type=int,
        default=4,
        help="Crypto benchmark buffer in MiB (1..64, default: 4)",
    )
    p_ws_bench.add_argument("--out", default=None, help="Optional JSON output file path")
    p_ws_bench.add_argument("--json", action="store_true")

    # cb80 (Digital Research CB-80 / CB-86 / CBASIC compiler, codegen & GSX engine)
    p_cb = sub.add_parser(
        "cb80",
        help="Run, compile, check, or decode Digital Research CB-80 / CB-86 / GSX programs",
        **_parser_kwargs(),
    )
    cb_sub = p_cb.add_subparsers(dest="cb80_action")

    p_cb_run = cb_sub.add_parser("run", help="Run a CB-80/GSX file or built-in sample", **_parser_kwargs())
    p_cb_run.add_argument("source", help="Path to .BAS file or sample id (e.g., bcd_ledger, demograf_gsx)")
    p_cb_run.add_argument("--mode", default="cb80", choices=["cb80", "cb86"])
    p_cb_run.add_argument("--strict-u", action="store_true", help="Enable [U] strict undeclared-variable check")
    p_cb_run.add_argument("--gsx-png", default=None, help="Write GSX VDI output PNG to path")
    p_cb_run.add_argument("--gsx-gem", default=None, help="Write GSX VDI output .GEM metafile to path")
    p_cb_run.add_argument("--json", action="store_true")

    p_cb_cmp = cb_sub.add_parser("compile", help="Compile CB-80 source to .REL, .COM, .EXE, or .INT", **_parser_kwargs())
    p_cb_cmp.add_argument("source", help="Path to .BAS file or built-in sample id")
    p_cb_cmp.add_argument(
        "--target",
        default="cb80-com",
        choices=["cb80-rel", "cb80-com", "cb86-exe", "cbasic-int"],
    )
    p_cb_cmp.add_argument("--gengraf", action="store_true", help="Inject GENGRAF BDOS 0x73 GSX stub (.COM)")
    p_cb_cmp.add_argument("--interlist", action="store_true", help="Include [I] 8080/8086 assembly interlist")
    p_cb_cmp.add_argument("--strict-u", action="store_true")
    p_cb_cmp.add_argument("--out", default=None, help="Optional binary output file path")
    p_cb_cmp.add_argument("--json", action="store_true")

    p_cb_chk = cb_sub.add_parser("check", help="Static 0-token syntax and [U] declaration check", **_parser_kwargs())
    p_cb_chk.add_argument("source", help="Path to .BAS file or built-in sample id")
    p_cb_chk.add_argument("--strict-u", action="store_true")
    p_cb_chk.add_argument("--json", action="store_true")

    p_cb_bcd = cb_sub.add_parser("bcd", help="Encode decimal or decode 16-hex Figure 5-3 8-byte BCD", **_parser_kwargs())
    p_cb_bcd.add_argument("value", help="Decimal string (e.g., 12.345) or 16-char hex (e.g., 4200000000503412)")
    p_cb_bcd.add_argument("--json", action="store_true")

    p_cb_smp = cb_sub.add_parser("samples", help="List built-in CB-80/GSX sample programs", **_parser_kwargs())
    p_cb_smp.add_argument("--json", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    if not args.command:
        parser.print_help()
        return 0

    try:
        if args.command == "teamwork":
            prompt_str = " ".join(args.prompt).strip()
            seat_list = (
                [s.strip() for s in args.seats.split(",") if s.strip()]
                if args.seats
                else None
            )
            ctx = {"research_gate": True} if args.research_gate else None
            engine = TeamworkEngine()
            res = engine.invoke(
                prompt_str, seats=seat_list, mode=args.mode, context=ctx
            )
            if args.json:
                print(json.dumps(res.to_dict(), sort_keys=True))
            else:
                print(
                    f"[{res.run_id}] {res.gate_verdict} | participants={','.join(res.participants)} | "
                    f"tokens_used={res.tokens_used} executed={res.executed} sentience_claimed={res.sentience_claimed}"
                )
            return 0

        if args.command == "seats":
            reg = SeatRegistry()
            seats = [
                s.to_dict()
                for s in reg.list_seats(include_petals=not args.no_petals)
            ]
            if args.json:
                print(json.dumps(seats, sort_keys=True))
            else:
                for s in seats:
                    tag = "petal" if s["is_petal"] else "sister"
                    print(
                        f"{s['name']:10s} ({s['q']:2d},{s['r']:2d}) [{tag:6s}] {s['color']} - {s['role']}"
                    )
            return 0

        if args.command == "petal":
            reg = SeatRegistry()
            if args.petal_action == "add":
                petal = reg.add_petal(
                    args.name,
                    args.q,
                    args.r,
                    args.color,
                    args.role,
                    args.domain,
                )
                if not args.no_sync:
                    reg.sync_to_honeycomb()
                if args.json:
                    print(json.dumps(petal.to_dict(), sort_keys=True))
                else:
                    print(f"Added petal {petal.name} at ({petal.q},{petal.r})")
                return 0
            if args.petal_action == "remove":
                reg.remove_petal(args.name)
                reg.sync_to_honeycomb()
                if args.json:
                    print(json.dumps({"removed": args.name}))
                else:
                    print(f"Removed petal {args.name}")
                return 0
            try:
                parser.parse_args(["petal", "--help"])
            except SystemExit as exc:
                return int(exc.code) if isinstance(exc.code, int) else 0
            return 0

        if args.command == "route":
            reg = SeatRegistry()
            dist = reg.hex_distance(args.src, args.dst)
            path = reg.hex_shortest_path(args.src, args.dst)
            cube_path = [list(c) for c in reg.hex_cube_path(args.src, args.dst)]
            out = {
                "src": args.src,
                "dst": args.dst,
                "distance": dist,
                "path": path,
                "cube_path": cube_path,
            }
            if args.json:
                print(json.dumps(out, sort_keys=True))
            else:
                print(f"{args.src} -> {args.dst}: dist={dist}, path={' -> '.join(path)}")
            return 0

        if args.command == "docs":
            if args.docs_action == "search":
                q = " ".join(args.query).strip()
                hits = search_docs_with_fallback(q)
                if args.json:
                    print(json.dumps(hits, sort_keys=True))
                else:
                    for item in hits:
                        print(
                            f"[{item.get('category', 'OS')}] {item.get('title', '')} "
                            f"({item.get('entry_id', '')}): {item.get('summary', '')}"
                        )
                return 0
            try:
                parser.parse_args(["docs", "--help"])
            except SystemExit as exc:
                return int(exc.code) if isinstance(exc.code, int) else 0
            return 0

        if args.command == "serve":
            safe_host = validate_loopback_host(args.host)
            serve(host=safe_host, port=args.port)
            return 0

        if args.command == "desktop":
            shell = DesktopShell()
            if args.tk:
                app = TkGemDesktop(
                    shell=shell, headless=True if args.headless else None
                )
                try:
                    info = app.launch(mainloop=False)
                finally:
                    app.close()
                if args.json:
                    print(json.dumps(info, sort_keys=True))
                else:
                    print(
                        f"TkGemDesktop rendered {info['seats_rendered']} seats "
                        f"(headless={info['headless']}, sha256={info['ppm_sha256'][:12]})"
                    )
            else:
                info = shell.summary()
                if args.json:
                    print(json.dumps(info, sort_keys=True))
                else:
                    print(f"GEM Desktop workspace={info['workspace']} font={info['active_font']}")
            return 0

        if args.command == "status":
            reg = SeatRegistry()
            payload = {
                "os": OS_NAME,
                "version": __version__,
                "contract": CONTRACT,
                "seats": len(reg.list_seats(True)),
                **EPISTEMIC_INVARIANTS,
            }
            if args.json:
                print(json.dumps(payload, sort_keys=True))
            else:
                print(f"{OS_NAME} v{__version__} | seats={payload['seats']}")
            return 0

        if args.command == "crypto":
            if args.crypto_action == "profile":
                prof = detect_cpu_crypto_profile()
                out = {
                    "ok": True,
                    "arch": prof.arch,
                    "model": prof.model,
                    "crypto_flags": list(prof.crypto_flags),
                    "dispatch_hint": prof.dispatch_hint,
                    **EPISTEMIC_INVARIANTS,
                }
                if args.json:
                    print(json.dumps(out, sort_keys=True, allow_nan=False))
                else:
                    print(
                        f"{prof.arch} | {prof.model} | flags={','.join(prof.crypto_flags)} | {prof.dispatch_hint}"
                    )
                return 0
            if args.crypto_action == "bench":
                mb = args.megabytes
                if not (1 <= mb <= 64):
                    raise ValueError(f"megabytes must be in 1..64, got {mb}")
                prof = detect_cpu_crypto_profile()
                entries = [dataclasses.asdict(e) for e in benchmark_algorithms(megabytes=mb)]
                out = {
                    "ok": True,
                    "megabytes": mb,
                    "host_profile": {
                        "arch": prof.arch,
                        "model": prof.model,
                        "crypto_flags": list(prof.crypto_flags),
                        "dispatch_hint": prof.dispatch_hint,
                    },
                    "crypto_bench": entries,
                    **EPISTEMIC_INVARIANTS,
                }
                if args.json:
                    print(json.dumps(out, sort_keys=True, allow_nan=False))
                else:
                    for e in entries:
                        print(
                            f"{e['algorithm']:6s} {e['megabytes']} MiB -> {e['mb_per_sec']:.1f} MB/s "
                            f"({e['elapsed_ms']:.2f} ms) prefix={e['digest_prefix']}"
                        )
                return 0
            if args.crypto_action == "pack":
                res = compact_to_zoez2(
                    args.src, dst_path=args.dst, algorithm=args.algorithm
                )
                if args.json:
                    print(json.dumps(res, sort_keys=True, allow_nan=False))
                else:
                    print(
                        f"Packed {res['src_path']} -> {res['dst_path']} "
                        f"({res['original_bytes']} -> {res['compressed_bytes']} bytes, "
                        f"ratio={res['ratio']}, alg={res['algorithm']})"
                    )
                return 0
            if args.crypto_action == "unpack":
                if args.verify_only:
                    res = verify_zoez2_file(args.src)
                else:
                    res = unpack_zoez2_file(args.src, dst_path=args.dst)
                if args.json:
                    print(json.dumps(res, sort_keys=True, allow_nan=False))
                else:
                    target = res.get("dst_path", res["zoez2_path"])
                    print(
                        f"Verified {res['zoez2_path']} ({res['algorithm']}, "
                        f"{res['restored_bytes']} bytes) -> {target}"
                    )
                return 0
            try:
                parser.parse_args(["crypto", "--help"])
            except SystemExit as exc:
                return int(exc.code) if isinstance(exc.code, int) else 0
            return 0

        if args.command == "workstation":
            if args.workstation_action == "profile":
                prof = capture_workstation_profile(phase=args.phase, run_bench=False)
                if args.out:
                    write_workstation_artifact(prof, args.out)
                out = dict(prof)
                if args.recommendations:
                    out["phase_b_recommendations"] = build_phase_b_recommendations(prof)
                if args.json:
                    print(json.dumps(out, sort_keys=True, allow_nan=False))
                else:
                    mem = prof["memory"]
                    print(
                        f"[{prof['phase']}] {prof['host']['hostname']} ({prof['host']['kernel']}) | "
                        f"RAM avail={mem['available_mib']}/{mem['total_mib']} MiB | "
                        f"Swap={mem['swap_used_mib']}/{mem['swap_total_mib']} MiB | "
                        f"mounts={len(prof['storage'])}"
                    )
                return 0
            if args.workstation_action == "bench":
                mb = args.megabytes
                if not (1 <= mb <= 64):
                    raise ValueError(f"megabytes must be in 1..64, got {mb}")
                prof = capture_workstation_profile(
                    phase=args.phase, run_bench=True, bench_megabytes=mb
                )
                if args.out:
                    write_workstation_artifact(prof, args.out)
                if args.json:
                    print(json.dumps(prof, sort_keys=True, allow_nan=False))
                else:
                    zb = prof["zoez2_bench"]
                    print(
                        f"[{prof['phase']}] ZOEZ2 {zb['sample_bytes']}->{zb['compressed_bytes']} B "
                        f"(ratio={zb['ratio']}, sha384={zb['sha384_verified']})"
                    )
                    for e in prof["crypto_bench"]:
                        print(f"  {e['algorithm']:6s}: {e['mb_per_sec']:.1f} MB/s")
                return 0
            try:
                parser.parse_args(["workstation", "--help"])
            except SystemExit as exc:
                return int(exc.code) if isinstance(exc.code, int) else 0
            return 0

        if args.command == "cb80":
            def _load_cb80_src(spec: str) -> tuple[str, str]:
                if spec in CB80_SAMPLES:
                    return spec.upper(), CB80_SAMPLES[spec]["code"]
                p = pathlib.Path(spec)
                if p.exists() and p.is_file():
                    return p.stem.upper(), p.read_text(encoding="utf-8")
                raise ValueError(f"CB-80 source not found (not a sample id or file): {spec!r}")

            if args.cb80_action == "samples":
                out = {
                    "ok": True,
                    "samples": [
                        {"id": k, "title": v["title"], "lines": len(v["code"].splitlines())}
                        for k, v in CB80_SAMPLES.items()
                    ],
                    **EPISTEMIC_INVARIANTS,
                }
                if args.json:
                    print(json.dumps(out, sort_keys=True, allow_nan=False))
                else:
                    for s in out["samples"]:
                        print(f"{s['id']:20s} ({s['lines']:2d} lines)  {s['title']}")
                return 0

            if args.cb80_action == "bcd":
                val_str = args.value.strip()
                if len(val_str) == 16 and all(c in "0123456789abcdefABCDEF" for c in val_str):
                    dec = CB80Real.from_bytes(bytes.fromhex(val_str))
                    direction = "hex_to_decimal"
                else:
                    dec = CB80Real(val_str)
                    direction = "decimal_to_hex"
                raw = dec.to_bytes()
                out = {
                    "ok": True,
                    "direction": direction,
                    "decimal": dec.format_cb80(),
                    "bcd_hex": raw.hex().upper(),
                    "sign_negative": bool(raw[0] & 0x80),
                    "exponent_byte_hex": f"0x{raw[0]:02X}",
                    "unbiased_exponent": (raw[0] & 0x7F) - 0x40 if (raw[0] & 0x7F) else 0,
                    **EPISTEMIC_INVARIANTS,
                }
                if args.json:
                    print(json.dumps(out, sort_keys=True, allow_nan=False))
                else:
                    print(f"{out['decimal']}  <->  {out['bcd_hex']} (exp_byte={out['exponent_byte_hex']})")
                return 0

            if args.cb80_action == "check":
                mname, src = _load_cb80_src(args.source)
                toggles = ("N", "U") if args.strict_u else ("N",)
                mod = CB80Compiler(toggles=toggles).compile(src, name=mname)
                out = {"ok": True, "module": mod.summary(), **EPISTEMIC_INVARIANTS}
                if args.json:
                    print(json.dumps(out, sort_keys=True, allow_nan=False))
                else:
                    print(f"OK {mod.name}: {len(mod.logical_lines)} logical lines, gsx={mod.uses_gsx}")
                return 0

            if args.cb80_action == "run":
                mname, src = _load_cb80_src(args.source)
                toggles = ("N", "U") if args.strict_u else ("N",)
                res, vm = run_cb80_source(src, name=mname, mode=args.mode, toggles=toggles)
                if args.gsx_png:
                    png = vm.gsx.to_png_bytes()
                    pathlib.Path(args.gsx_png).write_bytes(png)
                    res["gsx_png_path"] = args.gsx_png
                    res["gsx_png_bytes"] = len(png)
                if args.gsx_gem:
                    gem = vm.gsx.to_gem_bytes()
                    pathlib.Path(args.gsx_gem).write_bytes(gem)
                    res["gsx_gem_path"] = args.gsx_gem
                    res["gsx_gem_bytes"] = len(gem)
                out = {**res, **EPISTEMIC_INVARIANTS}
                if args.json:
                    print(json.dumps(out, sort_keys=True, allow_nan=False))
                else:
                    print(res["output"])
                return 0

            if args.cb80_action == "compile":
                mname, src = _load_cb80_src(args.source)
                toggles = ("N", "U") if args.strict_u else ("N",)
                mod = CB80Compiler(toggles=toggles).compile(src, name=mname)
                if args.target == "cb80-rel":
                    art = emit_dri_rel(mod)
                elif args.target == "cb80-com":
                    art = next(iter(link_lk80(mod, gengraf=args.gengraf).values()))
                elif args.target == "cb86-exe":
                    art = next(iter(emit_cb86_exe(mod).values()))
                else:
                    art = emit_cbasic_int(mod)
                if args.out:
                    pathlib.Path(args.out).write_bytes(art.data)
                out = {"ok": True, "artifact": art.to_dict(), **EPISTEMIC_INVARIANTS}
                if args.out:
                    out["out_path"] = args.out
                if args.interlist:
                    out["interlist"] = art.interlist
                if args.json:
                    print(json.dumps(out, sort_keys=True, allow_nan=False))
                else:
                    print(f"Compiled {art.filename} ({len(art.data)} B, sha384={art.sha384[:16]}...)")
                    if args.interlist:
                        print(art.interlist)
                return 0

            try:
                parser.parse_args(["cb80", "--help"])
            except SystemExit as exc:
                return int(exc.code) if isinstance(exc.code, int) else 0
            return 0

    except (ValueError, KeyError, TypeError, CB80Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
