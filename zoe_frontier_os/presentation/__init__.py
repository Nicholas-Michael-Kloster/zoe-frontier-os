"""GEM Presentation Team Suite (Milestone M3 — Features F12–F16)."""

from __future__ import annotations

from .collab import BUNDLE_FORMATS, PresentationCollabHub
from .draw_plus import ALIGN_MODES, DRAW_SHAPES, DrawPlusCanvas
from .graph import CHART_TYPES, GraphDocument
from .publisher import VALID_FRAME_KINDS, PublisherDocument
from .wordchart import (
    VALID_ALIGNS,
    VALID_BULLETS,
    WORDCHART_TEMPLATES,
    WORDCHART_ZONES,
    PresentationError,
    WordChartDoc,
)

__all__ = [
    "ALIGN_MODES",
    "BUNDLE_FORMATS",
    "CHART_TYPES",
    "DRAW_SHAPES",
    "DrawPlusCanvas",
    "GraphDocument",
    "PresentationCollabHub",
    "PresentationError",
    "PublisherDocument",
    "VALID_ALIGNS",
    "VALID_BULLETS",
    "VALID_FRAME_KINDS",
    "WORDCHART_TEMPLATES",
    "WORDCHART_ZONES",
    "WordChartDoc",
]
