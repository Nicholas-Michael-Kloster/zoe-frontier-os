"""Embedded In-OS Learnable/Teachable Documentation Library & Invariant Guard (M6)."""

from __future__ import annotations

from typing import Any

from .catalog import DOC_CATEGORIES, DocEntry, DocsLibrary
from .teacher import (
    DocsTeacher,
    InteractiveTeacher,
    open_as_hypercard,
    open_as_publisher,
    open_as_wordchart,
    run_tutorial_step,
    teach_sister,
)

__all__ = [
    "DOC_CATEGORIES",
    "DocEntry",
    "DocsLibrary",
    "DocsTeacher",
    "InteractiveTeacher",
    "open_as_hypercard",
    "open_as_publisher",
    "open_as_wordchart",
    "run_tutorial_step",
    "teach_sister",
    "validate_epistemic_payload",
    "verify_invariants",
]


def __getattr__(name: str) -> Any:
    if name in {"validate_epistemic_payload", "verify_invariants"}:
        from .verify_invariants import validate_epistemic_payload, verify_invariants

        globals()["validate_epistemic_payload"] = validate_epistemic_payload
        globals()["verify_invariants"] = verify_invariants
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
