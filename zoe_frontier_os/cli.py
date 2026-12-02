"""Unified CLI for Zoe Creative Intelligence Frontier OS & /teamwork/teamwork."""

from __future__ import annotations

import argparse
import inspect
import json
import sys
from typing import Any

from zoe_frontier_os import CONTRACT, EPISTEMIC_INVARIANTS, OS_NAME, __version__
from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.desktop.tk_desktop import TkGemDesktop
from zoe_frontier_os.desktop.web_server import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    search_docs_with_fallback,
    serve,
    validate_loopback_host,
)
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
            f"{OS_NAME} v{__version__} ({CONTRACT}) — "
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

    except (ValueError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
