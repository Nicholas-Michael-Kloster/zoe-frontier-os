"""Zoe Frontier OS Creative Studio & PC-Era Revivals (M4: F17–F20)."""

from .drawing_studio import DrawingStudio, PAT_COUNT, PAT_FILE_SIZE
from .flight_sim import FlightSim, FlightState
from .music_maker import (
    NOTE_FREQS,
    SIDEngine,
    SIDFilter,
    SIDVoice,
    VALID_FILTER_MODES,
    VALID_WAVEFORMS,
    note_to_freq,
)
from .pc_revivals import PCRevivalsWorkbench, REVIVALS_CATALOG, VIC2Compositor

__all__ = [
    "DrawingStudio",
    "FlightSim",
    "FlightState",
    "NOTE_FREQS",
    "PAT_COUNT",
    "PAT_FILE_SIZE",
    "PCRevivalsWorkbench",
    "REVIVALS_CATALOG",
    "SIDEngine",
    "SIDFilter",
    "SIDVoice",
    "VALID_FILTER_MODES",
    "VALID_WAVEFORMS",
    "VIC2Compositor",
    "note_to_freq",
]
