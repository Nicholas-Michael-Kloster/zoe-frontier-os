"""Everyday /teamwork/teamwork Multi-Agent Workflow Engine for Zoe & Her Sisters."""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import threading
from typing import Any, Sequence

from zoe_frontier_os.core.dri_os import iff_encode
from .seats import Seat, SeatRegistry

TEAMWORK_PHASES: tuple[str, ...] = (
    "Explore",
    "Plan",
    "Collaborate",
    "Review",
    "Challenge",
    "Forensic Audit",
    "Gate Verdict",
)

VALID_MODES: tuple[str, ...] = ("offline", "dry_run", "agy", "mcp")
_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_COMMAND_PREFIX_RE = re.compile(r"^/teamwork(?:/teamwork)?(?:\s+|$)")


@dataclass
class TeamworkRunResult:
    """Structured result for a /teamwork/teamwork invocation."""

    ok: bool
    run_id: str
    goal: str
    mode: str
    participants: list[str]
    routes: dict[str, list[str]]
    phases: list[dict[str, Any]]
    seat_contributions: dict[str, dict[str, Any]]
    artifacts: list[dict[str, Any]]
    gate_verdict: str
    sentience_claimed: bool = False
    tokens_used: int = 0
    executed: bool = False
    research_gate: bool = False
    timestamp_utc: str = ""
    hooks: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "run_id": self.run_id,
            "goal": self.goal,
            "mode": self.mode,
            "participants": list(self.participants),
            "routes": {k: list(v) for k, v in self.routes.items()},
            "phases": [dict(p) for p in self.phases],
            "seat_contributions": {
                k: dict(v) for k, v in self.seat_contributions.items()
            },
            "artifacts": [dict(a) for a in self.artifacts],
            "gate_verdict": self.gate_verdict,
            "sentience_claimed": self.sentience_claimed,
            "tokens_used": self.tokens_used,
            "executed": self.executed,
            "research_gate": self.research_gate,
            "timestamp_utc": self.timestamp_utc,
            "hooks": dict(self.hooks),
        }

    def __getitem__(self, key: str) -> Any:
        data = self.to_dict()
        if key in data:
            return data[key]
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key in self.to_dict()


class TeamworkEngine:
    """Runs deterministic offline or hook-backed /teamwork/teamwork workflows."""

    def __init__(
        self,
        registry: SeatRegistry | None = None,
        state_dir: str | pathlib.Path | None = None,
    ) -> None:
        self.registry = registry if registry is not None else SeatRegistry()
        self._explicit_state_dir = (
            pathlib.Path(state_dir) if state_dir is not None else None
        )
        self._run_counter = 0
        self._lock = threading.RLock()

    def _resolve_state_dir(self) -> pathlib.Path:
        if self._explicit_state_dir is not None:
            return self._explicit_state_dir
        env_dir = os.environ.get("ZOE_FRONTIER_STATE_DIR", "").strip()
        if env_dir:
            return pathlib.Path(env_dir)
        return pathlib.Path.home() / ".zoe" / "frontier_os"

    @staticmethod
    def _extract_goal(command_or_prompt: str) -> str:
        if not isinstance(command_or_prompt, str):
            raise ValueError("Teamwork prompt must be a string")
        text = command_or_prompt.strip()
        if not text:
            raise ValueError("Teamwork prompt cannot be empty")
        match = _COMMAND_PREFIX_RE.match(text)
        if match:
            text = text[match.end() :].strip()
            if not text:
                raise ValueError("Teamwork command requires a non-empty goal")
        return text

    def _select_participants(
        self, goal: str, seats: Sequence[str] | None
    ) -> list[str]:
        if seats is not None:
            if isinstance(seats, str):
                raise ValueError("seats must be a sequence of seat names, not a string")
            requested = [str(s).strip() for s in seats]
            if not requested:
                raise ValueError("seats cannot be empty")
            ordered: list[str] = []
            seen: set[str] = set()
            for name in requested:
                if not name or not self.registry.has_seat(name):
                    raise ValueError(f"Unknown seat or petal: {name!r}")
                if name not in seen:
                    seen.add(name)
                    ordered.append(name)
            return ordered

        tokens = set(_TOKEN_RE.findall(goal.lower()))
        all_seats = self.registry.list_seats(include_petals=True)
        if tokens & {"all", "sisters", "petals", "every"}:
            return [s.name for s in all_seats]

        selected: list[str] = []
        seen_sel: set[str] = set()

        def _add(seat_name: str) -> None:
            if self.registry.has_seat(seat_name) and seat_name not in seen_sel:
                seen_sel.add(seat_name)
                selected.append(seat_name)

        for baseline in ("zoe", "gemma", "mono"):
            _add(baseline)

        for seat in all_seats:
            seat_tokens = {seat.name.lower()} | {kw.lower() for kw in seat.keywords}
            if tokens & seat_tokens:
                _add(seat.name)

        return selected

    def _build_routes(self, participants: list[str]) -> dict[str, list[str]]:
        hub = "zoe" if self.registry.has_seat("zoe") else participants[0]
        routes: dict[str, list[str]] = {}
        for name in participants:
            bfs_path = self.registry.hex_shortest_path(hub, name)
            if bfs_path:
                routes[name] = bfs_path
            else:
                cube_steps = self.registry.hex_cube_path(hub, name)
                routes[name] = [f"{hub}@{cube_steps[0]}", f"{name}@{cube_steps[-1]}"]
        return routes

    @staticmethod
    def _seat_contribution(
        seat: Seat, goal: str, route: list[str], ctx: dict[str, Any]
    ) -> dict[str, Any]:
        doc_entries = ctx.get("doc_entries") or []
        doc_note = (
            f" referencing docs={list(doc_entries)[:3]}" if doc_entries else ""
        )
        return {
            "seat": seat.name,
            "coords": [seat.q, seat.r],
            "color": seat.color,
            "role": seat.role,
            "domain": seat.domain,
            "is_petal": seat.is_petal,
            "route_from_hub": list(route),
            "summary": (
                f"[{seat.name} ({seat.q},{seat.r})] {seat.role} "
                f"evaluated '{goal}'{doc_note}"
            ),
        }

    def invoke(
        self,
        command_or_prompt: str,
        seats: Sequence[str] | None = None,
        mode: str = "offline",
        context: dict[str, Any] | None = None,
    ) -> TeamworkRunResult:
        goal = self._extract_goal(command_or_prompt)
        if not isinstance(mode, str) or mode not in VALID_MODES:
            raise ValueError(
                f"Invalid teamwork mode {mode!r}; expected one of {VALID_MODES}"
            )
        if context is not None and not isinstance(context, dict):
            raise TypeError("context must be a dict or None")
        ctx = dict(context or {})

        participants = self._select_participants(goal, seats)
        routes = self._build_routes(participants)

        digest = hashlib.sha256(
            f"{goal}|{mode}|{','.join(participants)}".encode("utf-8")
        ).hexdigest()[:10]
        runs_dir = self._resolve_state_dir() / "teamwork_runs"
        with self._lock:
            while True:
                self._run_counter += 1
                run_id = f"tw-{digest}-{self._run_counter:04d}"
                if (
                    not (runs_dir / f"{run_id}.json").exists()
                    and not (runs_dir / f"{run_id}.iff").exists()
                ):
                    break
        ts = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

        contributions: dict[str, dict[str, Any]] = {}
        for name in participants:
            seat = self.registry.get_seat(name)
            contributions[name] = self._seat_contribution(
                seat, goal, routes[name], ctx
            )

        from zoe_frontier_os.desktop.host_access import (
            host_agent_run,
            host_mcp,
            resolve_agy_bin,
        )

        research_gate = bool(ctx.get("research_gate", False))
        execute_live = bool(ctx.get("execute", True)) and (mode in ("agy", "mcp")) and (not research_gate)
        agy_real_path = resolve_agy_bin()
        hooks: dict[str, Any] = {
            "mode": mode,
            "agy_cli_available": bool(agy_real_path or shutil.which("agy")),
            "agy_real_binary": agy_real_path,
            "network_calls": 0,
        }
        tokens_used = 0
        executed = False
        run_ok = True
        gate_verdict = "PASS (epistemic-clean)"

        if mode in ("agy", "mcp") and not research_gate and not execute_live:
            hooks["dispatch_note"] = (
                "Hook registered in deterministic local envelope (0 external tokens)"
            )
        elif execute_live and mode == "agy":
            agent_kw: dict[str, Any] = {
                "effort": str(ctx.get("effort", "medium")),
            }
            if ctx.get("cwd") is not None:
                agent_kw["cwd"] = ctx.get("cwd")
            if ctx.get("model") is not None:
                agent_kw["model"] = ctx.get("model")
            if ctx.get("timeout") is not None:
                agent_kw["timeout"] = float(ctx["timeout"])
            try:
                agent_res = host_agent_run(goal, **agent_kw)
            except Exception as exc:
                agent_res = {
                    "ok": False,
                    "reply": "",
                    "returncode": -1,
                    "stderr": str(exc),
                    "binary": agy_real_path,
                    "executed": False,
                    "sentience_claimed": False,
                }
            hooks["agent_result"] = agent_res
            hooks["agy_binary"] = agent_res.get("binary")
            hooks["network_calls"] = 1 if agent_res.get("ok") else 0
            executed = bool(agent_res.get("executed", False))
            tokens_used = int(agent_res.get("tokens_used", 0))
            run_ok = bool(agent_res.get("ok", False))
            gate_verdict = "PASS (live-agy)" if run_ok else "FAIL (live-agy)"
        elif execute_live and mode == "mcp":
            server_name = str(ctx.get("server") or "zoe-stem-layering")
            tool_name = ctx.get("tool")
            mcp_kw: dict[str, Any] = {"server": server_name}
            if ctx.get("timeout") is not None:
                mcp_kw["timeout"] = float(ctx["timeout"])
            if ctx.get("config_path") is not None:
                mcp_kw["config_path"] = pathlib.Path(str(ctx["config_path"]))
            try:
                if tool_name:
                    mcp_res = host_mcp(
                        "call_tool",
                        tool=str(tool_name),
                        arguments=ctx.get("arguments") or {},
                        **mcp_kw,
                    )
                else:
                    mcp_res = host_mcp("list_tools", **mcp_kw)
            except Exception as exc:
                mcp_res = {
                    "ok": False,
                    "server": server_name,
                    "error": str(exc),
                    "executed": False,
                    "sentience_claimed": False,
                }
            hooks["mcp_result"] = mcp_res
            executed = bool(mcp_res.get("executed", False))
            tokens_used = int(mcp_res.get("tokens_used", 0))
            run_ok = bool(mcp_res.get("ok", False))
            gate_verdict = "PASS (live-mcp)" if run_ok else "FAIL (live-mcp)"

        phases: list[dict[str, Any]] = []
        lead = participants[0]
        verifier = "mono" if "mono" in contributions else participants[-1]
        for idx, phase_name in enumerate(TEAMWORK_PHASES, start=1):
            owner = verifier if phase_name in ("Review", "Challenge", "Forensic Audit") else lead
            phases.append(
                {
                    "step": idx,
                    "phase": phase_name,
                    "owner": owner,
                    "participants": list(participants),
                    "status": "PASS" if run_ok else "FAIL",
                    "notes": f"{phase_name} completed for '{goal}' across {len(participants)} seat(s)",
                }
            )

        artifacts = self._persist_run_artifacts(
            run_id=run_id,
            goal=goal,
            mode=mode,
            participants=participants,
            routes=routes,
            phases=phases,
            contributions=contributions,
            executed=executed,
            tokens_used=tokens_used,
            research_gate=research_gate,
            timestamp_utc=ts,
            hooks=hooks,
        )

        return TeamworkRunResult(
            ok=run_ok,
            run_id=run_id,
            goal=goal,
            mode=mode,
            participants=participants,
            routes=routes,
            phases=phases,
            seat_contributions=contributions,
            artifacts=artifacts,
            gate_verdict=gate_verdict,
            sentience_claimed=False,
            tokens_used=tokens_used,
            executed=executed,
            research_gate=research_gate,
            timestamp_utc=ts,
            hooks=hooks,
        )

    def _persist_run_artifacts(
        self,
        *,
        run_id: str,
        goal: str,
        mode: str,
        participants: list[str],
        routes: dict[str, list[str]],
        phases: list[dict[str, Any]],
        contributions: dict[str, dict[str, Any]],
        executed: bool,
        tokens_used: int = 0,
        research_gate: bool,
        timestamp_utc: str,
        hooks: dict[str, Any],
    ) -> list[dict[str, Any]]:
        runs_dir = self._resolve_state_dir() / "teamwork_runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "run_id": run_id,
            "goal": goal,
            "mode": mode,
            "participants": participants,
            "routes": routes,
            "phases": phases,
            "seat_contributions": contributions,
            "sentience_claimed": False,
            "tokens_used": tokens_used,
            "executed": executed,
            "research_gate": research_gate,
            "timestamp_utc": timestamp_utc,
            "hooks": hooks,
        }
        raw_json = json.dumps(record, indent=2, sort_keys=True).encode("utf-8")
        json_path = runs_dir / f"{run_id}.json"
        json_path.write_bytes(raw_json)

        iff_path = runs_dir / f"{run_id}.iff"
        iff_blob = iff_encode(
            "ZTWK",
            [
                ("RUNI", json.dumps({"run_id": run_id, "mode": mode}).encode("utf-8")),
                ("BODY", raw_json),
            ],
        )
        iff_path.write_bytes(iff_blob)

        return [
            {"kind": "teamwork_capsule_json", "path": str(json_path)},
            {"kind": "teamwork_capsule_iff", "path": str(iff_path)},
        ]
