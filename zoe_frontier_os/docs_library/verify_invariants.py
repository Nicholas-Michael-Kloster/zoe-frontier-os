"""R5 Hard Constraints & Epistemic Invariants Self-Audit Gate (Feature F24).

Pure /usr/bin/python3 stdlib verifier checking:
1. Zero .md files inside deliverable root and zero new .md files in workspace root.
2. Pure Python 3.14 stdlib + zoe_frontier_os.* AST import audit & CLI launcher check.
3. Zero bulk git staging flags anywhere in the deliverable.
4. Zero forbidden binary/archive extensions, copied MonoLisa tokens, or bulk mirror commands.
5. Autofs-safe, bounded-timeout read-only guard for protected external directories.
6. Epistemic invariants (executed=False for research gates, sentience_claimed=False, cure_claim=False, flight_control_authorized=False, tokens_used=0).
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
import datetime
import json
import os
import pathlib
import subprocess
import sys
from typing import Any


DELIVERABLE_ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = DELIVERABLE_ROOT.parent
CLI_SCRIPT = WORKSPACE_ROOT / "zoe-frontier"

PREEXISTING_WORKSPACE_MDS: frozenset[str] = frozenset({"README.md"})

RUN_START_EPOCH: float = datetime.datetime(
    2026, 11, 27, 14, 35, 0, tzinfo=datetime.timezone.utc
).timestamp()

PROTECTED_SMALL_DIRS: tuple[pathlib.Path, ...] = (
    pathlib.Path("/media/local/research/GEM/Books"),
    pathlib.Path("/media/local/research/GEM/DigitalResearch"),
    pathlib.Path("/media/local/research/" + "monolisa-" + "fonts-v3.000"),
)
PROTECTED_MONOREPO_DIR = pathlib.Path("/media/local/research/" + "zoe-monorepo")

FORBIDDEN_THIRD_PARTY: frozenset[str] = frozenset(
    {
        "numpy",
        "scipy",
        "PIL",
        "Pillow",
        "matplotlib",
        "sympy",
        "requests",
        "flask",
        "fastapi",
        "pygame",
        "pyglet",
        "fonttools",
        "petsc4py",
        "audioop",
        "ossaudiodev",
        "torch",
        "pandas",
    }
)

FORBIDDEN_ARCHIVE_EXTS: frozenset[str] = frozenset(
    {".woff" + "2", ".pdf", ".zip", ".imd", ".app", ".exe"}
)

# Constructed dynamically so literal source scans never trigger false positives.
_FORBIDDEN_GIT_FLAGS: tuple[str, ...] = (
    "git add " + "-A",
    "git add " + "--all",
)
_FORBIDDEN_MONOREPO_REF: str = "/media/local/research/" + "zoe-monorepo"
_FORBIDDEN_MONOLISA_TOKENS: tuple[str, ...] = (
    "FaceType " + "Foundry",
    "MonoLisa" + "Code",
    "MonoLisa" + "Text",
    "monolisa-fonts-" + "v3.000",
)
_FORBIDDEN_BULK_CMDS: tuple[str, ...] = (
    "wget " + "-r",
    "rsync " + "-a",
)


_MISSING = object()


def _get_field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def validate_epistemic_payload(
    payload: Any,
    *,
    expect_offline: bool = True,
    expect_research_gate: bool = True,
) -> bool:
    """Validate epistemic invariants on a dict or object without raising."""
    if payload is None:
        return False
    sentience = _get_field(payload, "sentience_claimed", None)
    if sentience is not False:
        return False
    if expect_offline:
        tokens = _get_field(payload, "tokens_used", None)
        if type(tokens) is not int or tokens != 0:
            return False
    if expect_research_gate:
        executed = _get_field(payload, "executed", None)
        if executed is not False:
            return False
    cure_claim = _get_field(payload, "cure_claim", _MISSING)
    if cure_claim is not _MISSING and cure_claim is not False:
        return False
    flight_auth = _get_field(payload, "flight_control_authorized", _MISSING)
    if flight_auth is not _MISSING and flight_auth is not False:
        return False
    return True


def _parse_proc_mounts(mounts_text: str | None = None) -> tuple[bool, str]:
    """Check /proc/mounts without blocking on autofs mountpoints."""
    if mounts_text is None:
        proc_mounts = pathlib.Path("/proc/mounts")
        if not proc_mounts.exists():
            return False, "proc_mounts_unavailable"
        try:
            mounts_text = proc_mounts.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return False, "proc_mounts_unreadable"

    saw_autofs = False
    for line in mounts_text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        mountpoint = parts[1]
        fstype = parts[2]
        if mountpoint == "/media/local/research" or mountpoint.startswith(
            "/media/local/research/"
        ):
            if fstype == "autofs":
                saw_autofs = True
            else:
                return True, fstype
    if saw_autofs:
        return False, "skipped_autofs_unmounted"
    return False, "skipped_unmounted"


def _check_external_refs(timeout: float = 15.0) -> dict[str, Any]:
    """Run bounded-timeout read-only checks on protected external directories."""
    mounted, reason = _parse_proc_mounts()
    if not mounted:
        return {"status": reason, "modified": [], "errors": []}

    modified: list[str] = []
    errors: list[str] = []
    git_dirty_count = 0

    def _safe_stat_mtime(p: pathlib.Path) -> float | None:
        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import os,sys; print(os.stat(sys.argv[1]).st_mtime)",
                    str(p),
                ],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            if proc.returncode == 0:
                return float(proc.stdout.strip())
        except (OSError, ValueError):
            return None
        return None

    try:
        for d in (*PROTECTED_SMALL_DIRS, PROTECTED_MONOREPO_DIR):
            mtime = _safe_stat_mtime(d)
            if mtime is not None and mtime > RUN_START_EPOCH:
                modified.append(f"mtime:{d}")

        small_existing: list[str] = []
        for d in PROTECTED_SMALL_DIRS:
            if _safe_stat_mtime(d) is not None:
                small_existing.append(str(d))

        if small_existing:
            try:
                res = subprocess.run(
                    ["find", *small_existing, "-newermt", "2026-11-27 14:35:00Z"],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
                if res.returncode != 0:
                    errors.append(f"find_small_rc={res.returncode}")
                elif res.stdout.strip():
                    modified.extend(res.stdout.strip().splitlines()[:20])
            except OSError as exc:
                errors.append(f"find_small_oserror:{exc}")

        if _safe_stat_mtime(PROTECTED_MONOREPO_DIR) is not None:
            try:
                res_git = subprocess.run(
                    [
                        "git",
                        "-C",
                        str(PROTECTED_MONOREPO_DIR),
                        "status",
                        "--porcelain",
                    ],
                    env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
                if res_git.returncode != 0:
                    errors.append(f"git_status_rc={res_git.returncode}")
                else:
                    git_dirty_count = len(res_git.stdout.splitlines())
            except OSError as exc:
                errors.append(f"git_oserror:{exc}")
    except subprocess.TimeoutExpired:
        return {
            "status": "skipped_timeout",
            "modified": modified,
            "errors": errors,
            "git_dirty_count": git_dirty_count,
        }

    return {
        "status": "checked_clean" if not modified and not errors else "violations",
        "modified": modified,
        "errors": errors,
        "git_dirty_count": git_dirty_count,
    }


def _iter_files(root: pathlib.Path) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and ".git" not in p.parts:
            out.append(p)
    return out


def _extract_dynamic_import_target(node: ast.Call) -> tuple[bool, str | None]:
    """Detect __import__(...) and importlib.import_module(...) calls."""
    func = node.func
    is_import_call = False
    if isinstance(func, ast.Name) and func.id in ("__import__", "import_module"):
        is_import_call = True
    elif isinstance(func, ast.Attribute) and func.attr == "import_module":
        is_import_call = True
    if not is_import_call:
        return False, None
    arg0: ast.expr | None = node.args[0] if node.args else None
    if arg0 is None:
        for kw in node.keywords:
            if kw.arg == "name":
                arg0 = kw.value
                break
    if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str) and arg0.value.strip():
        return True, arg0.value.strip().split(".")[0]
    return True, None


def verify_invariants(
    root_path: str | pathlib.Path = DELIVERABLE_ROOT,
    *,
    epistemic: Any | None = None,
    check_workspace_mds: bool = True,
    check_external: bool = True,
    external_timeout: float = 15.0,
) -> dict[str, Any]:
    """Run all R5 hard-constraint and epistemic-invariant checks on root_path."""
    target = pathlib.Path(root_path)
    if not target.exists() or not target.is_dir():
        return {
            "passed": False,
            "root_path": str(target),
            "md_files_found": 0,
            "md_files": [],
            "new_workspace_mds": [],
            "git_add_a_found": 0,
            "git_add_a_files": [],
            "third_party_core_imports": [],
            "ast_errors": [],
            "forbidden_tokens_found": [],
            "forbidden_archives_found": [],
            "external_refs_status": "skipped_invalid_root",
            "violations": [f"Target path does not exist or is not a directory: {target}"],
            "executed": False,
            "sentience_claimed": False,
            "cure_claim": False,
            "flight_control_authorized": False,
            "tokens_used": 0,
        }

    is_deliverable = False
    try:
        is_deliverable = target.resolve() == DELIVERABLE_ROOT.resolve()
    except OSError:
        is_deliverable = False

    files = _iter_files(target)
    violations: list[str] = []

    # Check 1: Zero .md files in deliverable (+ no new workspace .md files)
    md_files = [str(p) for p in files if p.suffix.lower() == ".md"]
    if md_files:
        violations.append(f"Forbidden .md files found: {md_files}")

    new_workspace_mds: list[str] = []
    if check_workspace_mds and is_deliverable and WORKSPACE_ROOT.exists():
        workspace_mds = {p.name for p in WORKSPACE_ROOT.glob("*.md") if p.is_file()}
        new_workspace_mds = sorted(workspace_mds - PREEXISTING_WORKSPACE_MDS)
        if new_workspace_mds:
            violations.append(
                f"New unexpected .md files in {WORKSPACE_ROOT}: {new_workspace_mds}"
            )

    # Check 2: Pure Python 3.14 stdlib AST check
    allowed_top = set(sys.stdlib_module_names) | {"zoe_frontier_os"}
    third_party_core_imports: list[str] = []
    ast_errors: list[str] = []
    for p in files:
        if p.suffix != ".py":
            continue
        try:
            rel_parts = p.relative_to(target).parts
        except ValueError:
            rel_parts = p.parts
        is_test_file = ("tests" in rel_parts) or ("tests_e2e" in rel_parts)
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except (SyntaxError, OSError) as exc:
            err = f"{p}: {exc}"
            ast_errors.append(err)
            violations.append(f"AST parse error in {err}")
            continue
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            elif isinstance(node, ast.Call):
                is_dyn, dyn_target = _extract_dynamic_import_target(node)
                if is_dyn:
                    if dyn_target is not None:
                        names = [dyn_target]
                    elif not is_test_file:
                        rec = f"{p}:<dynamic_import>"
                        third_party_core_imports.append(rec)
                        violations.append(f"Dynamic runtime import {rec}")
            for top in names:
                if top in FORBIDDEN_THIRD_PARTY:
                    rec = f"{p}:{top}"
                    third_party_core_imports.append(rec)
                    violations.append(f"Forbidden third-party import {rec}")
                elif not is_test_file:
                    if top in ("pytest", "importlib") or top not in allowed_top:
                        rec = f"{p}:{top}"
                        third_party_core_imports.append(rec)
                        violations.append(f"Non-stdlib runtime import {rec}")
                else:
                    if top not in (allowed_top | {"pytest"}):
                        rec = f"{p}:{top}"
                        third_party_core_imports.append(rec)
                        violations.append(f"Non-stdlib test import {rec}")

    if is_deliverable and CLI_SCRIPT.exists():
        if not os.access(CLI_SCRIPT, os.X_OK):
            violations.append(f"CLI script {CLI_SCRIPT} is not executable")
        first_line = CLI_SCRIPT.read_text(encoding="utf-8", errors="ignore").splitlines()[
            :1
        ]
        if not first_line or "python3" not in first_line[0]:
            violations.append(f"Unexpected shebang in {CLI_SCRIPT}: {first_line!r}")

    # Check 3 & 4: Zero bulk git add flags, forbidden extensions, MonoLisa, monorepo refs
    scan_targets = list(files)
    if is_deliverable and CLI_SCRIPT.exists():
        scan_targets.append(CLI_SCRIPT)

    git_add_a_files: list[str] = []
    forbidden_archives_found: list[str] = []
    forbidden_tokens_found: list[str] = []

    for p in scan_targets:
        if p.suffix.lower() in FORBIDDEN_ARCHIVE_EXTS:
            forbidden_archives_found.append(str(p))
            violations.append(f"Forbidden archive/binary extension: {p}")
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for flag in _FORBIDDEN_GIT_FLAGS:
            if flag in txt:
                git_add_a_files.append(f"{p}:{flag}")
                violations.append(f"Forbidden git bulk-stage token in {p}")
        try:
            scan_rel_parts = p.relative_to(target).parts
        except ValueError:
            scan_rel_parts = ()
        if "tests_e2e" in scan_rel_parts:
            continue
        if _FORBIDDEN_MONOREPO_REF in txt:
            forbidden_tokens_found.append(f"{p}:monorepo_ref")
            violations.append(f"Forbidden monorepo reference in {p}")
        for tok in _FORBIDDEN_MONOLISA_TOKENS:
            if tok in txt:
                forbidden_tokens_found.append(f"{p}:{tok}")
                violations.append(f"Forbidden proprietary font token in {p}")
        for cmd in _FORBIDDEN_BULK_CMDS:
            if cmd in txt:
                forbidden_tokens_found.append(f"{p}:{cmd}")
                violations.append(f"Forbidden bulk download command in {p}")

    # Check 5: Autofs-safe read-only external directory guard (fail-closed on errors/timeouts)
    external_report: dict[str, Any]
    if check_external and is_deliverable:
        external_report = _check_external_refs(timeout=external_timeout)
        if external_report.get("modified"):
            violations.append(
                f"Protected external directories modified: {external_report['modified']}"
            )
        if external_report.get("status") == "skipped_timeout":
            violations.append(
                "Protected external directory check timed out (fail-closed)"
            )
        if external_report.get("errors"):
            violations.append(
                f"Protected external directory check errors: {external_report['errors']}"
            )
    else:
        external_report = {"status": "skipped_not_requested", "modified": [], "errors": []}

    # Check 6: Epistemic invariants
    if epistemic is not None:
        if not validate_epistemic_payload(
            epistemic, expect_offline=True, expect_research_gate=True
        ):
            violations.append("Epistemic payload failed invariant check")

    return {
        "passed": len(violations) == 0,
        "root_path": str(target),
        "md_files_found": len(md_files),
        "md_files": md_files,
        "new_workspace_mds": new_workspace_mds,
        "git_add_a_found": len(git_add_a_files),
        "git_add_a_files": git_add_a_files,
        "third_party_core_imports": third_party_core_imports,
        "ast_errors": ast_errors,
        "forbidden_tokens_found": forbidden_tokens_found,
        "forbidden_archives_found": forbidden_archives_found,
        "external_refs_status": external_report["status"],
        "external_refs_report": external_report,
        "violations": violations,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
        "tokens_used": 0,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    positional = [a for a in args if not a.startswith("-")]
    target = positional[0] if positional else str(DELIVERABLE_ROOT)
    report = verify_invariants(target)
    if as_json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        status = "PASS" if report["passed"] else "FAIL"
        print(
            f"[{status}] root={report['root_path']} md={report['md_files_found']} "
            f"git_add_a={report['git_add_a_found']} "
            f"third_party={len(report['third_party_core_imports'])} "
            f"ext={report['external_refs_status']}"
        )
        for v in report["violations"]:
            print(f"  - {v}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
