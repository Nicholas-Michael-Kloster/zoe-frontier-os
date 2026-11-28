"""Creative Studio: MOS 6581 SID-Inspired Synthesizer, Tracker & Multi-Track Composer (F17, M2: F10).

Pure Python 3 stdlib implementation featuring:
- 24-bit integer phase accumulators per voice
- Triangle, Sawtooth, Variable Pulse (12-bit duty), and deterministic 23-bit LFSR Noise
- Hard Sync & Ring Modulation routed along the canonical 3-voice SID ring (0<-2, 1<-0, 2<-1)
- Per-voice ADSR envelope state machine with zero-duration safety
- Stability-clamped Chamberlin State-Variable Resonant Filter (LP, BP, HP, NOTCH, OFF)
- Step-pattern sequencer, pure-stdlib 16-bit PCM .WAV export, .SIDZ & EA IFF-85 ZSID codecs
- Multi-track 3-9 sister composer (SIDTrack, SIDSongProject, MultiTrackSIDComposer) with
  pattern playlists, mute/solo, step accents, and presets
- VDI oscilloscope & pure-Python DFT spectrum plotters + 9-sister/petal voice collaboration

Attribution & Inspiration:
    Honors Bob Yannes, architect of the MOS Technology 6581 Sound Interface Device (1982,
    Commodore 64), and pioneering C64 tracker composers Rob Hubbard and Martin Galway.
    Original implementation written from scratch for Zoe Frontier OS.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import io
import json
import math
import pathlib
import re
import struct
from typing import Any, Sequence
import wave
import zlib

from zoe_frontier_os.core.dri_os import DRIError, iff_decode, iff_encode
from zoe_frontier_os.core.vdi import (
    ALI_LEFT,
    ALI_TOP,
    FIS_SOLID,
    LT_SOLID,
    MD_REPLACE,
    VDIWorkstation,
)
from zoe_frontier_os.teamwork.seats import SeatRegistry


VALID_WAVEFORMS: tuple[str, ...] = ("triangle", "sawtooth", "pulse", "noise", "off")
VALID_FILTER_MODES: tuple[str, ...] = ("LP", "BP", "HP", "NOTCH", "OFF")

SID_CLOCK_PAL: float = 985248.0
SID_CLOCK_NTSC: float = 1022727.0
MIN_SID_BPM: float = 1.0
MAX_SID_BPM: float = 10000.0

_NOTE_SEMITONES: dict[str, int] = {
    "C": 0,
    "C#": 1,
    "DB": 1,
    "D": 2,
    "D#": 3,
    "EB": 3,
    "E": 4,
    "FB": 4,
    "E#": 5,
    "F": 5,
    "F#": 6,
    "GB": 6,
    "G": 7,
    "G#": 8,
    "AB": 8,
    "A": 9,
    "A#": 10,
    "BB": 10,
    "B": 11,
    "CB": 11,
    "B#": 0,
}

_NOTE_RE = re.compile(r"^([A-Ga-g][#bB]?)-?([0-8])$")


def _build_note_table() -> dict[str, float]:
    table: dict[str, float] = {}
    names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
    flats = {1: "Db", 3: "Eb", 6: "Gb", 8: "Ab", 10: "Bb"}
    for octave in range(0, 9):
        for semi, name in enumerate(names):
            midi = (octave + 1) * 12 + semi
            freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
            table[f"{name}{octave}"] = freq
            if semi in flats:
                table[f"{flats[semi]}{octave}"] = freq
    return table


NOTE_FREQS: dict[str, float] = _build_note_table()


def note_to_freq(note_or_freq: str | int | float) -> float:
    """Convert a musical note name (e.g. 'C4', 'A#3', 'Bb4') or Hz number to frequency."""
    if isinstance(note_or_freq, (int, float)) and not isinstance(note_or_freq, bool):
        val = float(note_or_freq)
        if not math.isfinite(val) or val < 0.0:
            raise ValueError(f"Frequency must be finite and non-negative, got {note_or_freq!r}")
        return val
    if not isinstance(note_or_freq, str):
        raise ValueError(f"Invalid note/frequency: {note_or_freq!r}")
    token = note_or_freq.strip()
    if not token:
        raise ValueError("Note name cannot be empty")
    upper = token.upper()
    if upper in ("REST", "---", "OFF", "."):
        return 0.0
    m = _NOTE_RE.match(token)
    if not m:
        try:
            val = float(token)
        except ValueError as exc:
            raise ValueError(f"Unknown musical note: {note_or_freq!r}") from exc
        if not math.isfinite(val) or val < 0.0:
            raise ValueError(f"Frequency must be finite and non-negative, got {note_or_freq!r}")
        return val
    pitch_raw, oct_raw = m.group(1).upper(), int(m.group(2))
    semi = _NOTE_SEMITONES.get(pitch_raw)
    if semi is None:
        raise ValueError(f"Unknown musical note: {note_or_freq!r}")
    midi = (oct_raw + 1) * 12 + semi
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def freq_to_sid_reg(freq: float, clock_hz: float = SID_CLOCK_PAL) -> int:
    """Convert frequency (Hz) to 16-bit MOS 6581 SID Fn register value."""
    if isinstance(freq, bool) or not isinstance(freq, (int, float)):
        raise ValueError(f"freq must be a finite number, got {freq!r}")
    if isinstance(clock_hz, bool) or not isinstance(clock_hz, (int, float)):
        raise ValueError(f"clock_hz must be a finite number, got {clock_hz!r}")
    f = float(freq)
    clk = float(clock_hz)
    if not math.isfinite(f):
        raise ValueError(f"freq must be finite, got {freq!r}")
    if not math.isfinite(clk) or clk <= 0.0:
        raise ValueError(f"clock_hz must be positive and finite, got {clock_hz!r}")
    if f <= 0.0:
        return 0
    # Saturation threshold: (f * (1 << 24)) / clk >= 65536.0  <=>  f >= clk / 256.0
    if f >= clk / 256.0:
        return 0xFFFF
    if f <= 1e290:
        fn = int(round((f * (1 << 24)) / clk))
    else:
        fn = int(round((f / clk) * (1 << 24)))
    return max(0, min(0xFFFF, fn))


@dataclass
class SIDVoice:
    """Configuration for one SID voice channel."""

    index: int
    waveform: str = "triangle"
    freq: float = 220.0
    pw: float = 0.5
    adsr: tuple[float, float, float, float] = (0.01, 0.05, 0.7, 0.1)
    sync: bool = False
    ring_mod: bool = False
    gate: bool = False
    active: bool = False
    filter_enabled: bool = True
    seat: str = "zoe"
    volume: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SIDFilter:
    """Global SID Chamberlin State-Variable Filter configuration."""

    mode: str = "OFF"
    cutoff: float = 4000.0
    resonance: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SIDEngine:
    """MOS 6581 SID-inspired polyphonic synthesizer, tracker, and exporter."""

    LFSR_SEED: int = 0x7FFFF8

    def __init__(
        self,
        sample_rate: int = 22050,
        voices: int = 3,
        bpm: float = 120.0,
        clock_hz: float = SID_CLOCK_PAL,
    ) -> None:
        if not isinstance(sample_rate, (int, float)) or isinstance(sample_rate, bool):
            raise ValueError(f"Invalid sample_rate: {sample_rate!r}")
        if not math.isfinite(float(sample_rate)):
            raise ValueError(f"sample_rate must be positive and finite, got {sample_rate!r}")
        sr = int(sample_rate)
        if sr <= 0 or sr < 8000:
            raise ValueError(f"sample_rate must be >= 8000 Hz, got {sample_rate!r}")
        if not isinstance(voices, int) or isinstance(voices, bool) or voices < 1:
            raise ValueError(f"voices must be >= 1, got {voices!r}")
        bpm_val = self._validate_bpm(bpm)
        clock_val = self._req_finite_float(clock_hz, "clock_hz")
        if clock_val <= 0.0:
            raise ValueError(f"clock_hz must be positive and finite, got {clock_hz!r}")

        self.sample_rate: int = sr
        self.num_voices: int = voices
        self.bpm: float = bpm_val
        self.clock_hz: float = clock_val
        self.voices: list[SIDVoice] = [SIDVoice(index=i) for i in range(voices)]
        self.filter: SIDFilter = SIDFilter()
        self.patterns: list[dict[str, Any]] = []
        self._last_samples: list[int] = []
        self.master_gain: float = 0.85

    def _validate_voice_index(self, voice_idx: int) -> int:
        if not isinstance(voice_idx, int) or isinstance(voice_idx, bool):
            raise ValueError(f"Voice index must be an int, got {voice_idx!r}")
        if not (0 <= voice_idx < self.num_voices):
            raise IndexError(f"Voice index {voice_idx} out of range 0..{self.num_voices - 1}")
        return voice_idx

    def set_voice(
        self,
        voice_idx: int,
        waveform: str = "triangle",
        freq: float | str = 220.0,
        pw: float = 0.5,
        adsr: Sequence[float] = (0.01, 0.05, 0.7, 0.1),
        sync: bool = False,
        ring_mod: bool = False,
        gate: bool = True,
        filter_enabled: bool = True,
        seat: str | None = None,
        volume: float = 1.0,
    ) -> dict[str, Any]:
        idx = self._validate_voice_index(voice_idx)
        if not isinstance(waveform, str):
            raise ValueError(f"Invalid waveform: {waveform!r}")
        wf = waveform.strip().lower()
        if wf not in VALID_WAVEFORMS:
            raise ValueError(f"Unknown waveform {waveform!r}; expected one of {VALID_WAVEFORMS}")

        hz = note_to_freq(freq)
        max_hz = self.sample_rate * 0.45
        hz = max(0.0, min(max_hz, hz))

        pw_f = self._req_finite_float(pw, "pw")
        pw_clamped = max(0.0, min(1.0, pw_f))

        if isinstance(adsr, (str, bytes)) or not hasattr(adsr, "__len__") or len(adsr) != 4:
            raise ValueError("ADSR must be a 4-tuple (attack, decay, sustain, release)")
        a = self._req_finite_float(adsr[0], "adsr[0]")
        d = self._req_finite_float(adsr[1], "adsr[1]")
        s = self._req_finite_float(adsr[2], "adsr[2]")
        r = self._req_finite_float(adsr[3], "adsr[3]")
        adsr_clean = (
            max(0.0, a),
            max(0.0, d),
            max(0.0, min(1.0, s)),
            max(0.0, r),
        )
        vol_f = self._req_finite_float(volume, "volume")
        vol_clamped = max(0.0, min(1.0, vol_f))

        v = self.voices[idx]
        v.waveform = wf
        v.freq = hz
        v.pw = pw_clamped
        v.adsr = adsr_clean
        v.sync = bool(sync)
        v.ring_mod = bool(ring_mod)
        v.gate = bool(gate) and (wf != "off")
        v.active = wf != "off"
        v.filter_enabled = bool(filter_enabled)
        v.volume = vol_clamped
        if seat is not None:
            v.seat = str(seat)
        return v.to_dict()

    def set_filter(
        self,
        mode: str = "LP",
        cutoff: float = 1000.0,
        resonance: float = 0.5,
    ) -> dict[str, Any]:
        if not isinstance(mode, str):
            raise ValueError(f"Invalid filter mode: {mode!r}")
        m = mode.strip().upper()
        if m not in VALID_FILTER_MODES:
            raise ValueError(f"Unknown filter mode {mode!r}; expected one of {VALID_FILTER_MODES}")
        fc = self._req_finite_float(cutoff, "cutoff")
        res = self._req_finite_float(resonance, "resonance")
        self.filter.mode = m
        self.filter.cutoff = max(20.0, min(self.sample_rate * 0.45, fc))
        self.filter.resonance = max(0.0, min(0.99, res))
        return self.filter.to_dict()

    def add_pattern(
        self,
        name: str,
        steps: Sequence[tuple[Any, ...] | dict[str, Any]],
        bpm: float | None = None,
        step_ticks: int = 4,
        loop: bool = True,
    ) -> dict[str, Any]:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Pattern name must be a non-empty string")
        if bpm is not None:
            self.bpm = self._validate_bpm(bpm)
        if not isinstance(step_ticks, int) or isinstance(step_ticks, bool) or step_ticks <= 0:
            raise ValueError("step_ticks must be a positive integer")

        parsed_steps: list[dict[str, Any]] = []
        for raw in steps:
            if isinstance(raw, dict):
                step_idx = self._req_int(raw.get("step", 0), "step")
                note_val = raw.get("note", raw.get("freq", "C4"))
                wf_raw = str(raw.get("waveform", "pulse"))
                pw_val = self._req_finite_float(raw.get("pw", 0.5), "pw")
                v_idx = self._req_int(raw.get("voice", raw.get("voice_idx", 0)), "voice")
                raw_adsr = raw.get("adsr", (0.005, 0.05, 0.75, 0.08))
                if not isinstance(raw_adsr, (tuple, list)) or len(raw_adsr) != 4:
                    raise ValueError("ADSR must be a 4-element sequence (attack, decay, sustain, release)")
                adsr_floats: list[float] = []
                for aval in raw_adsr:
                    if isinstance(aval, bool) or not isinstance(aval, (int, float)):
                        raise ValueError("ADSR elements must be finite numbers")
                    fav = float(aval)
                    if not math.isfinite(fav):
                        raise ValueError("ADSR values must be finite")
                    adsr_floats.append(fav)
                adsr_val = (adsr_floats[0], adsr_floats[1], adsr_floats[2], adsr_floats[3])
                sync_val = bool(raw.get("sync", False))
                ring_val = bool(raw.get("ring_mod", False))
                seat_val = raw.get("seat")
                gate_override = raw.get("gate") if "gate" in raw else None
                accent_val = bool(raw.get("accent", False)) if "accent" in raw else False
                vol_val = (
                    max(0.0, min(1.0, self._req_finite_float(raw["volume"], "volume")))
                    if "volume" in raw and raw["volume"] is not None
                    else None
                )
            elif isinstance(raw, (tuple, list)):
                if len(raw) < 3:
                    raise ValueError("Pattern step tuple must have at least (step, note, waveform)")
                step_idx = self._req_int(raw[0], "step")
                note_val = raw[1]
                wf_raw = str(raw[2])
                pw_val = 0.5
                v_idx = 0
                adsr_val = (0.005, 0.05, 0.75, 0.08)
                sync_val = False
                ring_val = False
                seat_val = None
                gate_override = None
                accent_val = False
                vol_val = None
                if len(raw) == 4:
                    extra = raw[3]
                    if isinstance(extra, int) and not isinstance(extra, bool):
                        v_idx = extra
                    else:
                        pw_val = self._req_finite_float(extra, "pw")
                elif len(raw) >= 5:
                    pw_val = self._req_finite_float(raw[3], "pw")
                    v_idx = self._req_int(raw[4], "voice")
                if len(raw) >= 6:
                    raw_adsr = raw[5]
                    if not isinstance(raw_adsr, (tuple, list)) or len(raw_adsr) != 4:
                        raise ValueError("ADSR must be a 4-element sequence (attack, decay, sustain, release)")
                    adsr_floats = []
                    for aval in raw_adsr:
                        if isinstance(aval, bool) or not isinstance(aval, (int, float)):
                            raise ValueError("ADSR elements must be finite numbers")
                        fav = float(aval)
                        if not math.isfinite(fav):
                            raise ValueError("ADSR values must be finite")
                        adsr_floats.append(fav)
                    adsr_val = (adsr_floats[0], adsr_floats[1], adsr_floats[2], adsr_floats[3])
                if len(raw) >= 7:
                    sync_val = bool(raw[6])
                if len(raw) >= 8:
                    ring_val = bool(raw[7])
            else:
                raise ValueError(f"Unsupported pattern step type: {type(raw).__name__}")

            if step_idx < 0:
                raise ValueError(f"Pattern step index must be >= 0, got {step_idx}")
            self._validate_voice_index(v_idx)
            wf = wf_raw.strip().lower()
            if wf not in VALID_WAVEFORMS:
                raise ValueError(f"Unknown waveform {wf_raw!r} in pattern")
            freq_hz = note_to_freq(note_val)
            is_rest = freq_hz == 0.0 or wf == "off"
            step_gate = (not is_rest) and (True if gate_override is None else bool(gate_override))
            step_entry: dict[str, Any] = {
                "step": step_idx,
                "freq": max(0.0, min(self.sample_rate * 0.45, freq_hz)),
                "waveform": wf,
                "pw": max(0.0, min(1.0, pw_val)),
                "voice": v_idx,
                "adsr": [max(0.0, adsr_val[0]), max(0.0, adsr_val[1]), max(0.0, min(1.0, adsr_val[2])), max(0.0, adsr_val[3])],
                "sync": sync_val,
                "ring_mod": ring_val,
                "gate": step_gate,
                "seat": str(seat_val) if seat_val is not None else None,
            }
            if accent_val:
                step_entry["accent"] = True
            if vol_val is not None:
                step_entry["volume"] = vol_val
            parsed_steps.append(step_entry)

        pat = {
            "name": name.strip(),
            "step_ticks": step_ticks,
            "loop": bool(loop),
            "length_steps": (max((s["step"] for s in parsed_steps), default=-1) + 1),
            "steps": parsed_steps,
        }
        self.patterns.append(pat)
        return pat

    def assign_sister_voices(
        self,
        seats: Sequence[str] | None = None,
        registry: SeatRegistry | None = None,
    ) -> dict[int, str]:
        """Assign voices onto canonical 9-sister seats and/or dynamic extra petals."""
        reg = registry if registry is not None else SeatRegistry()
        if seats is None:
            chosen = [s.name for s in reg.list_seats(include_petals=True)]
        else:
            chosen = [str(s) for s in seats]
            for s in chosen:
                reg.get_seat(s)
        if not chosen:
            raise ValueError("At least one sister seat or petal is required")

        while self.num_voices < len(chosen):
            idx = len(self.voices)
            self.voices.append(SIDVoice(index=idx))
            self.num_voices = len(self.voices)

        mapping: dict[int, str] = {}
        for idx, seat_name in enumerate(chosen):
            self.voices[idx].seat = seat_name
            mapping[idx] = seat_name
        return mapping

    def _waveform_sample(
        self,
        wf: str,
        acc: int,
        pw12: int,
        mod_msb: int,
        ring_mod: bool,
        lfsr: int,
    ) -> float:
        if wf == "sawtooth":
            return ((acc >> 12) / 2047.5) - 1.0
        if wf == "triangle":
            msb = (acc >> 23) & 1
            if ring_mod:
                msb ^= mod_msb
            tri12 = (acc >> 11) & 0xFFF
            if msb:
                tri12 = 0xFFF - tri12
            return (tri12 / 2047.5) - 1.0
        if wf == "pulse":
            return 1.0 if ((acc >> 12) < pw12) else -1.0
        if wf == "noise":
            return ((lfsr >> 11) / 2047.5) - 1.0
        return 0.0

    def render_samples(self, duration_sec: float = 1.0) -> list[int]:
        """Synthesize signed 16-bit mono PCM samples deterministically."""
        bpm_val = self._validate_bpm(self.bpm)
        dur = self._req_finite_float(duration_sec, "duration_sec")
        if dur <= 0.0:
            raise ValueError(f"duration_sec must be positive and finite, got {duration_sec!r}")

        sr = self.sample_rate
        n_samples = max(1, int(round(dur * sr)))
        n_voices = self.num_voices

        has_pattern_events = any(p["steps"] for p in self.patterns)
        has_active_voice = any(v.active and v.gate for v in self.voices)
        if not has_active_voice and not has_pattern_events:
            self._last_samples = [0] * n_samples
            return list(self._last_samples)

        # Build step schedule keyed by sample index (respecting per-pattern step_ticks)
        events_at_sample: dict[int, list[dict[str, Any]]] = {}
        for pat in self.patterns:
            steps = pat["steps"]
            if not steps:
                continue
            ticks = int(pat.get("step_ticks", 4))
            if ticks <= 0:
                ticks = 4
            step_sec = (60.0 / bpm_val) * (ticks / 16.0)
            samples_per_step = max(1, int(round(step_sec * sr)))
            pat_len = max(1, int(pat.get("length_steps", 1)))
            by_step: dict[int, list[dict[str, Any]]] = {}
            for ev in steps:
                by_step.setdefault(ev["step"], []).append(ev)
            total_steps = (n_samples + samples_per_step - 1) // samples_per_step
            for s_idx in range(total_steps):
                lookup = (s_idx % pat_len) if pat.get("loop", True) else s_idx
                if lookup in by_step:
                    samp_pos = s_idx * samples_per_step
                    if samp_pos < n_samples:
                        events_at_sample.setdefault(samp_pos, []).extend(by_step[lookup])

        # Per-voice runtime synthesis state
        acc = [0] * n_voices
        lfsr = [self.LFSR_SEED] * n_voices
        prev_bit19 = [0] * n_voices
        prev_msb = [0] * n_voices
        wrapped = [False] * n_voices

        wf_cur = [v.waveform for v in self.voices]
        freq_cur = [v.freq for v in self.voices]
        pw_cur = [v.pw for v in self.voices]
        sync_cur = [v.sync for v in self.voices]
        ring_cur = [v.ring_mod for v in self.voices]
        active_cur = [v.active for v in self.voices]
        gate_cur = [v.gate for v in self.voices]
        adsr_cur = [v.adsr for v in self.voices]
        filt_cur = [v.filter_enabled for v in self.voices]
        vol_cur = [v.volume for v in self.voices]
        accent_cur = [1.0] * n_voices

        # ADSR states: 0=IDLE, 1=ATTACK, 2=DECAY, 3=SUSTAIN, 4=RELEASE
        env_state = [1 if (active_cur[i] and gate_cur[i]) else 0 for i in range(n_voices)]
        env_val = [0.0] * n_voices

        # Chamberlin SVF state (2x oversampled for unconditional stability)
        fmode = self.filter.mode
        fc = self.filter.cutoff
        res = self.filter.resonance
        svf_f = min(2.0 * math.sin(math.pi * fc / (2.0 * sr)), 0.90)
        svf_q = max(0.05, 1.0 - res * 0.95)
        lp = 0.0
        bp = 0.0

        inv_n = 1.0 / max(1, n_voices)
        out_samples: list[int] = [0] * n_samples
        two_24 = 16777216.0

        for n in range(n_samples):
            if n in events_at_sample:
                for ev in events_at_sample[n]:
                    vi = ev["voice"]
                    wf_cur[vi] = ev["waveform"]
                    freq_cur[vi] = ev["freq"]
                    pw_cur[vi] = ev["pw"]
                    sync_cur[vi] = ev["sync"]
                    ring_cur[vi] = ev["ring_mod"]
                    adsr_cur[vi] = tuple(ev["adsr"])
                    if "volume" in ev and ev["volume"] is not None:
                        vol_cur[vi] = ev["volume"]
                    accent_cur[vi] = 1.25 if ev.get("accent") else 1.0
                    if ev["gate"]:
                        active_cur[vi] = True
                        gate_cur[vi] = True
                        env_state[vi] = 1
                    else:
                        gate_cur[vi] = False
                        if env_state[vi] != 0:
                            env_state[vi] = 4

            # Advance phase accumulators & LFSRs
            for i in range(n_voices):
                inc = int(round((freq_cur[i] * two_24) / sr)) if freq_cur[i] > 0.0 else 0
                raw_next = acc[i] + inc
                wrapped[i] = raw_next >= 0x1000000
                acc[i] = raw_next & 0xFFFFFF
                bit19 = (acc[i] >> 19) & 1
                if bit19 == 1 and prev_bit19[i] == 0:
                    fb = ((lfsr[i] >> 22) ^ (lfsr[i] >> 17)) & 1
                    nxt_lfsr = ((lfsr[i] << 1) | fb) & 0x7FFFFF
                    lfsr[i] = nxt_lfsr if nxt_lfsr != 0 else self.LFSR_SEED
                prev_bit19[i] = bit19

            # Apply Hard Sync along SID ring: modulator is (i - 1) % n_voices
            if n_voices > 1:
                for i in range(n_voices):
                    if sync_cur[i]:
                        mod_i = (i - 1) % n_voices
                        if wrapped[mod_i]:
                            acc[i] = 0

            filtered_mix = 0.0
            bypass_mix = 0.0

            for i in range(n_voices):
                # ADSR step
                a_s, d_s, sus, r_s = adsr_cur[i]
                st = env_state[i]
                if st == 1:  # ATTACK
                    if a_s <= 0.0:
                        env_val[i] = 1.0
                        env_state[i] = 2
                    else:
                        env_val[i] += 1.0 / (a_s * sr)
                        if env_val[i] >= 1.0:
                            env_val[i] = 1.0
                            env_state[i] = 2
                elif st == 2:  # DECAY
                    if d_s <= 0.0:
                        env_val[i] = sus
                        env_state[i] = 3
                    else:
                        coeff_d = 1.0 - math.exp(-1.0 / (d_s * sr))
                        env_val[i] += (sus - env_val[i]) * coeff_d
                        if abs(env_val[i] - sus) < 1e-4:
                            env_val[i] = sus
                            env_state[i] = 3
                elif st == 3:  # SUSTAIN
                    env_val[i] = sus
                    if not gate_cur[i]:
                        env_state[i] = 4
                elif st == 4:  # RELEASE
                    if r_s <= 0.0:
                        env_val[i] = 0.0
                        env_state[i] = 0
                    else:
                        env_val[i] *= math.exp(-1.0 / (r_s * sr))
                        if env_val[i] < 1e-5:
                            env_val[i] = 0.0
                            env_state[i] = 0

                if not active_cur[i] or env_val[i] <= 0.0:
                    continue

                mod_i = (i - 1) % n_voices
                mod_msb = (acc[mod_i] >> 23) & 1
                pw12 = max(0, min(4095, int(round(pw_cur[i] * 4095.0))))
                sig = self._waveform_sample(
                    wf_cur[i], acc[i], pw12, mod_msb, ring_cur[i], lfsr[i]
                )
                sample_v = sig * env_val[i] * vol_cur[i] * accent_cur[i] * inv_n
                if filt_cur[i]:
                    filtered_mix += sample_v
                else:
                    bypass_mix += sample_v

            for i in range(n_voices):
                prev_msb[i] = (acc[i] >> 23) & 1

            if fmode == "OFF":
                total = filtered_mix + bypass_mix
            else:
                # 2x oversampled Chamberlin SVF
                for _ in range(2):
                    lp += svf_f * bp
                    hp = filtered_mix - lp - svf_q * bp
                    bp += svf_f * hp
                notch = lp + hp
                if fmode == "LP":
                    filt_out = lp
                elif fmode == "BP":
                    filt_out = bp
                elif fmode == "HP":
                    filt_out = hp
                else:
                    filt_out = notch
                if not math.isfinite(filt_out):
                    lp = 0.0
                    bp = 0.0
                    filt_out = 0.0
                total = filt_out + bypass_mix

            scaled = max(-1.0, min(1.0, total * self.master_gain))
            out_samples[n] = max(-32767, min(32767, int(round(scaled * 32767.0))))

        self._last_samples = out_samples
        return list(out_samples)

    def render_wav_bytes(self, duration_sec: float = 1.0) -> bytes:
        """Render synthesis + patterns to an in-memory RIFF/WAVE 16-bit PCM byte buffer."""
        samples = self.render_samples(duration_sec)
        pcm = struct.pack(f"<{len(samples)}h", *samples) if samples else b""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm)
        return buf.getvalue()

    def render_waveform_to_vdi(
        self, ws: VDIWorkstation, duration_sec: float = 0.1
    ) -> VDIWorkstation:
        """Draw time-domain oscilloscope trace onto a GEM VDIWorkstation."""
        samples = self._last_samples if self._last_samples else self.render_samples(duration_sec)
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_clip(False)
        ws.vsf_interior(FIS_SOLID)
        ws.vsf_color(0)
        ws.v_bar(0, 0, ws.width - 1, ws.height - 1)

        mid_y = ws.height // 2
        ws.vsl_color(8)
        ws.vsl_type(LT_SOLID)
        ws.vsl_width(1)
        ws.v_pline([(0, mid_y), (ws.width - 1, mid_y)])

        n = len(samples)
        pts: list[tuple[int, int]] = []
        if n == 0:
            pts = [(0, mid_y), (ws.width - 1, mid_y)]
        else:
            step = max(1, n // max(2, ws.width))
            window = samples[::step][: max(2, ws.width)]
            span_x = max(1, ws.width - 1)
            amp = max(4, (ws.height - 24) // 2)
            for idx, smp in enumerate(window):
                x = int(round((idx / max(1, len(window) - 1)) * span_x))
                y = int(round(mid_y - (smp / 32767.0) * amp))
                y = max(2, min(ws.height - 3, y))
                pts.append((x, y))
            if len(pts) == 1:
                pts.append((ws.width - 1, pts[0][1]))

        ws.vsl_color(3)
        ws.vsl_width(1)
        ws.v_pline(pts)
        ws.vst_color(1)
        ws.vst_alignment(ALI_LEFT, ALI_TOP)
        ws.vst_height(10)
        ws.v_gtext(6, 4, f"SID {self.sample_rate}Hz SVF:{self.filter.mode}")
        return ws

    def render_spectrum_to_vdi(
        self,
        ws: VDIWorkstation,
        bins: int = 24,
        duration_sec: float = 0.1,
    ) -> VDIWorkstation:
        """Compute pure-Python DFT magnitude spectrum and render bars onto VDIWorkstation."""
        samples = self._last_samples if self._last_samples else self.render_samples(duration_sec)
        n_fft = min(128, len(samples)) if samples else 64
        if n_fft < 8:
            mags = [0.0] * bins
        else:
            win = [samples[i] / 32767.0 for i in range(n_fft)]
            mags = []
            for k in range(1, bins + 1):
                re_sum = 0.0
                im_sum = 0.0
                ang_step = -2.0 * math.pi * k / n_fft
                for n_idx, x_val in enumerate(win):
                    ang = ang_step * n_idx
                    re_sum += x_val * math.cos(ang)
                    im_sum += x_val * math.sin(ang)
                mags.append(math.hypot(re_sum, im_sum) / n_fft)

        peak = max(mags) if mags else 1.0
        if peak <= 1e-12:
            peak = 1.0

        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vsf_interior(FIS_SOLID)
        ws.vsf_color(0)
        ws.v_bar(0, 0, ws.width - 1, ws.height - 1)

        margin_x = 8
        bottom_y = ws.height - 10
        usable_h = max(8, ws.height - 26)
        bar_w = max(2, (ws.width - 2 * margin_x) // max(1, bins))
        ws.vsf_color(4)
        for idx, m in enumerate(mags):
            x1 = margin_x + idx * bar_w
            x2 = min(ws.width - 2, x1 + max(1, bar_w - 2))
            bh = int(round((m / peak) * usable_h))
            if bh > 0:
                ws.v_bar(x1, bottom_y - bh, x2, bottom_y)
        ws.vst_color(1)
        ws.vst_height(10)
        ws.v_gtext(6, 4, f"SID DFT ({bins} bins)")
        return ws

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "ZSIDZ1",
            "sample_rate": self.sample_rate,
            "num_voices": self.num_voices,
            "bpm": self.bpm,
            "clock_hz": self.clock_hz,
            "master_gain": self.master_gain,
            "voices": [v.to_dict() for v in self.voices],
            "filter": self.filter.to_dict(),
            "patterns": list(self.patterns),
        }

    @staticmethod
    def _req_finite_float(val: Any, name: str) -> float:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f"{name} must be a finite number, got {val!r}")
        out = float(val)
        if not math.isfinite(out):
            raise ValueError(f"{name} must be finite, got {val!r}")
        return out

    @staticmethod
    def _validate_bpm(bpm: Any) -> float:
        val = SIDEngine._req_finite_float(bpm, "bpm")
        if val < MIN_SID_BPM or val > MAX_SID_BPM:
            raise ValueError(
                f"bpm must be between {MIN_SID_BPM} and {MAX_SID_BPM}, got {bpm!r}"
            )
        return val

    @staticmethod
    def _req_int(val: Any, name: str) -> int:
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError(f"{name} must be an integer, got {val!r}")
        return int(val)

    def load_dict(self, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict) or data.get("schema") != "ZSIDZ1":
            raise ValueError("Invalid SID score payload (missing ZSIDZ1 schema)")
        try:
            sr_raw = data["sample_rate"]
            nv_raw = data["num_voices"]
            bpm_raw = data["bpm"]
            voices_raw = data["voices"]
            filter_raw = data["filter"]
        except KeyError as exc:
            raise ValueError(f"Missing required SID score field: {exc}") from exc

        sr = self._req_int(sr_raw, "sample_rate")
        nv = self._req_int(nv_raw, "num_voices")
        bpm = self._validate_bpm(bpm_raw)
        clk = self._req_finite_float(data.get("clock_hz", SID_CLOCK_PAL), "clock_hz")
        mgain = self._req_finite_float(data.get("master_gain", 0.85), "master_gain")
        if sr < 8000 or nv < 1 or clk <= 0.0 or mgain < 0.0:
            raise ValueError("Corrupt SID score parameters")
        if not isinstance(voices_raw, list) or len(voices_raw) != nv:
            raise ValueError("voices must be a list matching num_voices")

        new_voices: list[SIDVoice] = []
        for idx, vd in enumerate(voices_raw):
            if not isinstance(vd, dict):
                raise ValueError(f"Voice {idx} must be a dict")
            try:
                wf_raw = vd["waveform"]
                freq_raw = vd["freq"]
                pw_raw = vd["pw"]
                adsr_raw = vd["adsr"]
                sync_raw = vd["sync"]
                ring_raw = vd["ring_mod"]
                gate_raw = vd["gate"]
                active_raw = vd["active"]
            except KeyError as exc:
                raise ValueError(f"Voice {idx} missing required field: {exc}") from exc

            if not isinstance(wf_raw, str):
                raise ValueError(f"Voice {idx} waveform must be str, got {wf_raw!r}")
            wf = wf_raw.strip().lower()
            if wf not in VALID_WAVEFORMS:
                raise ValueError(f"Unknown waveform {wf_raw!r} in voice {idx}")

            freq = self._req_finite_float(freq_raw, f"voices[{idx}].freq")
            if freq < 0.0:
                raise ValueError(f"voices[{idx}].freq must be >= 0.0, got {freq}")
            pw = self._req_finite_float(pw_raw, f"voices[{idx}].pw")
            if not isinstance(adsr_raw, (list, tuple)) or len(adsr_raw) != 4:
                raise ValueError(f"voices[{idx}].adsr must be a 4-element sequence")
            adsr_vals = tuple(
                self._req_finite_float(x, f"voices[{idx}].adsr[{j}]")
                for j, x in enumerate(adsr_raw)
            )
            if any(x < 0.0 for x in adsr_vals):
                raise ValueError(f"voices[{idx}].adsr values must be >= 0.0")
            vol = self._req_finite_float(vd.get("volume", 1.0), f"voices[{idx}].volume")
            if vol < 0.0:
                raise ValueError(f"voices[{idx}].volume must be >= 0.0")
            v_idx = self._req_int(vd.get("index", idx), f"voices[{idx}].index")
            seat_raw = vd.get("seat", "zoe")
            if not isinstance(seat_raw, str):
                raise ValueError(f"voices[{idx}].seat must be str")

            new_voices.append(
                SIDVoice(
                    index=v_idx,
                    waveform=wf,
                    freq=max(0.0, min(sr * 0.45, freq)),
                    pw=max(0.0, min(1.0, pw)),
                    adsr=(
                        adsr_vals[0],
                        adsr_vals[1],
                        max(0.0, min(1.0, adsr_vals[2])),
                        adsr_vals[3],
                    ),
                    sync=bool(sync_raw),
                    ring_mod=bool(ring_raw),
                    gate=bool(gate_raw) and (wf != "off"),
                    active=bool(active_raw) and (wf != "off"),
                    filter_enabled=bool(vd.get("filter_enabled", True)),
                    seat=seat_raw,
                    volume=max(0.0, min(1.0, vol)),
                )
            )

        if not isinstance(filter_raw, dict):
            raise ValueError("filter must be a dict")
        try:
            f_mode_raw = filter_raw["mode"]
            f_cut_raw = filter_raw["cutoff"]
            f_res_raw = filter_raw["resonance"]
        except KeyError as exc:
            raise ValueError(f"filter missing required field: {exc}") from exc
        if not isinstance(f_mode_raw, str):
            raise ValueError("filter.mode must be a string")
        f_mode = f_mode_raw.strip().upper()
        if f_mode not in VALID_FILTER_MODES:
            raise ValueError(f"Unknown filter mode {f_mode_raw!r}")
        f_cut = self._req_finite_float(f_cut_raw, "filter.cutoff")
        f_res = self._req_finite_float(f_res_raw, "filter.resonance")

        patterns_raw = data.get("patterns", [])
        if not isinstance(patterns_raw, list):
            raise ValueError("patterns must be a list")
        new_patterns: list[dict[str, Any]] = []
        for p_idx, pat in enumerate(patterns_raw):
            if not isinstance(pat, dict):
                raise ValueError(f"patterns[{p_idx}] must be a dict")
            p_name = pat.get("name")
            if not isinstance(p_name, str) or not p_name.strip():
                raise ValueError(f"patterns[{p_idx}].name must be a non-empty string")
            p_ticks = self._req_int(pat.get("step_ticks", 4), f"patterns[{p_idx}].step_ticks")
            if p_ticks <= 0:
                raise ValueError(f"patterns[{p_idx}].step_ticks must be > 0")
            p_steps = pat.get("steps", [])
            if not isinstance(p_steps, list):
                raise ValueError(f"patterns[{p_idx}].steps must be a list")
            cleaned_steps: list[dict[str, Any]] = []
            for s_idx, ev in enumerate(p_steps):
                if not isinstance(ev, dict):
                    raise ValueError(f"patterns[{p_idx}].steps[{s_idx}] must be a dict")
                try:
                    ev_step = self._req_int(ev["step"], "step")
                    ev_voice = self._req_int(ev["voice"], "voice")
                    ev_wf_raw = ev["waveform"]
                    ev_freq = self._req_finite_float(ev["freq"], "freq")
                    ev_pw = self._req_finite_float(ev["pw"], "pw")
                    ev_adsr = ev["adsr"]
                except KeyError as exc:
                    raise ValueError(f"Pattern step missing field: {exc}") from exc
                if ev_step < 0 or not (0 <= ev_voice < nv):
                    raise ValueError(f"Invalid step/voice index in pattern {p_name!r}")
                if not isinstance(ev_wf_raw, str) or ev_wf_raw.strip().lower() not in VALID_WAVEFORMS:
                    raise ValueError(f"Invalid waveform in pattern {p_name!r}: {ev_wf_raw!r}")
                if ev_freq < 0.0 or not isinstance(ev_adsr, (list, tuple)) or len(ev_adsr) != 4:
                    raise ValueError(f"Invalid freq/adsr in pattern {p_name!r}")
                ev_adsr_f = [self._req_finite_float(x, "step.adsr") for x in ev_adsr]
                if any(x < 0.0 for x in ev_adsr_f):
                    raise ValueError(f"Negative ADSR in pattern {p_name!r}")
                cleaned_steps.append(
                    {
                        "step": ev_step,
                        "freq": max(0.0, min(sr * 0.45, ev_freq)),
                        "waveform": ev_wf_raw.strip().lower(),
                        "pw": max(0.0, min(1.0, ev_pw)),
                        "voice": ev_voice,
                        "adsr": [ev_adsr_f[0], ev_adsr_f[1], max(0.0, min(1.0, ev_adsr_f[2])), ev_adsr_f[3]],
                        "sync": bool(ev.get("sync", False)),
                        "ring_mod": bool(ev.get("ring_mod", False)),
                        "gate": bool(ev.get("gate", True)),
                        "seat": str(ev["seat"]) if ev.get("seat") is not None else None,
                        **({"accent": True} if ev.get("accent") else {}),
                        **({"volume": max(0.0, min(1.0, self._req_finite_float(ev["volume"], "step.volume")))} if ev.get("volume") is not None else {}),
                    }
                )
            new_patterns.append(
                {
                    "name": p_name.strip(),
                    "step_ticks": p_ticks,
                    "loop": bool(pat.get("loop", True)),
                    "length_steps": max((s["step"] for s in cleaned_steps), default=-1) + 1,
                    "steps": cleaned_steps,
                }
            )

        self.sample_rate = sr
        self.num_voices = nv
        self.bpm = bpm
        self.clock_hz = clk
        self.master_gain = mgain
        self.voices = new_voices
        self.set_filter(f_mode, f_cut, f_res)
        self.patterns = new_patterns
        self._last_samples = []
        return self.to_dict()

    def save_score(self, path: str | pathlib.Path) -> str:
        """Save score as .iff (EA IFF-85 FORM ZSID) or .sidz (compressed ZSIDZ1)."""
        bpm_f = self._validate_bpm(self.bpm)
        target = pathlib.Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = self.to_dict()
        raw_json = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        if target.suffix.lower() == ".iff":
            try:
                vhdr = struct.pack(">IHf", self.sample_rate, self.num_voices, bpm_f)
            except OverflowError as exc:
                raise ValueError(f"Invalid bpm for IFF header: {exc}") from exc
            synt = json.dumps(
                {"voices": payload["voices"], "filter": payload["filter"]},
                sort_keys=True,
            ).encode("utf-8")
            patn = json.dumps(payload["patterns"], sort_keys=True).encode("utf-8")
            blob = iff_encode(
                "ZSID",
                [
                    ("VHDR", vhdr),
                    ("SYNT", synt),
                    ("PATN", patn),
                    ("BODY", raw_json),
                    ("ANNO", b"Zoe Creative Intelligence Frontier SID Studio"),
                ],
            )
            target.write_bytes(blob)
        elif target.suffix.lower() == ".json":
            target.write_bytes(json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"))
        else:
            target.write_bytes(b"SIDZ1\n" + zlib.compress(raw_json, level=6))
        return str(target)

    def load_score(self, path: str | pathlib.Path) -> dict[str, Any]:
        """Load score from .iff or .sidz/.json; raises ValueError on corrupt data."""
        target = pathlib.Path(path)
        try:
            raw = target.read_bytes()
        except OSError as exc:
            raise ValueError(f"Cannot read SID score {path!r}: {exc}") from exc

        if raw.startswith(b"FORM"):
            try:
                form_type, chunks = iff_decode(raw)
            except DRIError as exc:
                raise ValueError(f"Invalid IFF score: {exc}") from exc
            if form_type != "ZSID":
                raise ValueError(f"Expected IFF FORM type 'ZSID', got {form_type!r}")
            chunk_map = {cid: cdata for cid, cdata in chunks}
            if "BODY" in chunk_map:
                try:
                    data = json.loads(chunk_map["BODY"].decode("utf-8"))
                except Exception as exc:
                    raise ValueError(f"Corrupt ZSID BODY chunk: {exc}") from exc
                return self.load_dict(data)
            raise ValueError("Missing BODY chunk in ZSID IFF score")

        if raw.startswith(b"SIDZ1\n"):
            try:
                decompressed = zlib.decompress(raw[6:])
                data = json.loads(decompressed.decode("utf-8"))
            except Exception as exc:
                raise ValueError(f"Corrupt .sidz score: {exc}") from exc
            return self.load_dict(data)

        if raw.lstrip().startswith(b"{"):
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                raise ValueError(f"Corrupt JSON SID score: {exc}") from exc
            return self.load_dict(data)

        raise ValueError(f"Unrecognized or corrupt SID score file: {path!r}")


# ======================================================================
# Multi-Track MOS 6581 SID Composer / Player (M2: F10)
# ======================================================================

CANONICAL_SISTER_VOICES: tuple[str, ...] = (
    "zoe",
    "gemma",
    "tosi",
    "mono",
    "tetra",
    "eliza",
    "sage",
    "flora",
    "lumen",
)

SISTER_TRACK_DEFAULTS: dict[str, dict[str, Any]] = {
    "zoe": {"name": "Zoe Lead", "waveform": "pulse", "pw": 0.42, "adsr": (0.005, 0.06, 0.72, 0.10), "volume": 0.90},
    "gemma": {"name": "Gemma Arp", "waveform": "sawtooth", "pw": 0.50, "adsr": (0.004, 0.05, 0.65, 0.08), "volume": 0.80},
    "tosi": {"name": "Tosi Bass", "waveform": "triangle", "pw": 0.50, "adsr": (0.004, 0.07, 0.82, 0.09), "volume": 0.92},
    "mono": {"name": "Mono Pulse", "waveform": "pulse", "pw": 0.25, "adsr": (0.003, 0.04, 0.55, 0.06), "volume": 0.75},
    "tetra": {"name": "Tetra Sync", "waveform": "sawtooth", "pw": 0.50, "adsr": (0.008, 0.08, 0.68, 0.12), "volume": 0.78},
    "eliza": {"name": "Eliza Pad", "waveform": "triangle", "pw": 0.50, "adsr": (0.020, 0.10, 0.75, 0.16), "volume": 0.72},
    "sage": {"name": "Sage Harm", "waveform": "pulse", "pw": 0.65, "adsr": (0.010, 0.08, 0.65, 0.12), "volume": 0.74},
    "flora": {"name": "Flora Chime", "waveform": "triangle", "pw": 0.50, "adsr": (0.006, 0.09, 0.58, 0.15), "volume": 0.76},
    "lumen": {"name": "Lumen Perc", "waveform": "noise", "pw": 0.50, "adsr": (0.001, 0.04, 0.12, 0.04), "volume": 0.70},
}


@dataclass
class SIDTrack:
    """Configuration for a single track in MultiTrackSIDComposer."""

    index: int
    seat: str
    name: str
    waveform: str = "pulse"
    pw: float = 0.5
    adsr: tuple[float, float, float, float] = (0.008, 0.08, 0.65, 0.12)
    sync: bool = False
    ring_mod: bool = False
    volume: float = 0.85
    mute: bool = False
    solo: bool = False
    filter_enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "seat": self.seat,
            "name": self.name,
            "waveform": self.waveform,
            "pw": self.pw,
            "adsr": list(self.adsr),
            "sync": self.sync,
            "ring_mod": self.ring_mod,
            "volume": self.volume,
            "mute": self.mute,
            "solo": self.solo,
            "filter_enabled": self.filter_enabled,
        }


@dataclass
class SIDSongProject:
    """Serializable multi-track SID song project container."""

    title: str
    bpm: float
    sample_rate: int
    clock_hz: float
    tracks: list[SIDTrack]
    filter: SIDFilter
    patterns: dict[str, dict[str, Any]]
    order: list[str]

    def to_dict(self) -> dict[str, Any]:
        pat_out: dict[str, Any] = {}
        for pname, pdata in self.patterns.items():
            tracks_json: dict[str, list[dict[str, Any]]] = {}
            for tidx, step_list in pdata["tracks"].items():
                tracks_json[str(tidx)] = [dict(st) for st in step_list]
            pat_out[pname] = {
                "name": pname,
                "num_steps": pdata["num_steps"],
                "step_ticks": pdata["step_ticks"],
                "tracks": tracks_json,
            }
        return {
            "schema": "ZSIDM1",
            "title": self.title,
            "bpm": self.bpm,
            "sample_rate": self.sample_rate,
            "clock_hz": self.clock_hz,
            "tracks": [t.to_dict() for t in self.tracks],
            "filter": self.filter.to_dict(),
            "patterns": pat_out,
            "order": list(self.order),
        }


MULTITRACK_PRESETS: dict[str, dict[str, Any]] = {
    "honeycomb_overture": {
        "title": "Honeycomb Overture",
        "num_tracks": 4,
        "bpm": 136.0,
        "filter": {"mode": "LP", "cutoff": 2200.0, "resonance": 0.42},
        "tracks": [
            {"seat": "zoe", "waveform": "pulse", "pw": 0.38, "volume": 0.90},
            {"seat": "gemma", "waveform": "sawtooth", "pw": 0.50, "volume": 0.78},
            {"seat": "tosi", "waveform": "triangle", "pw": 0.50, "volume": 0.92},
            {"seat": "lumen", "waveform": "noise", "pw": 0.50, "adsr": [0.001, 0.04, 0.15, 0.04], "volume": 0.68, "filter_enabled": False},
        ],
        "patterns": {
            "A": {
                "num_steps": 8,
                "step_ticks": 3,
                "tracks": {
                    "0": [
                        {"note": "E5", "gate": True, "accent": True},
                        {"note": "G5", "gate": True, "accent": False},
                        {"note": "B5", "gate": True, "accent": True},
                        {"note": "G5", "gate": True, "accent": False},
                        {"note": "A5", "gate": True, "accent": True},
                        {"note": "F#5", "gate": True, "accent": False},
                        {"note": "E5", "gate": True, "accent": False},
                        {"note": "REST", "gate": False, "accent": False},
                    ],
                    "1": [
                        {"note": "E4", "gate": True, "accent": False},
                        {"note": "B4", "gate": True, "accent": False},
                        {"note": "G4", "gate": True, "accent": False},
                        {"note": "B4", "gate": True, "accent": False},
                        {"note": "D4", "gate": True, "accent": False},
                        {"note": "A4", "gate": True, "accent": False},
                        {"note": "E4", "gate": True, "accent": False},
                        {"note": "B4", "gate": True, "accent": False},
                    ],
                    "2": [
                        {"note": "E2", "gate": True, "accent": True},
                        {"note": "E3", "gate": True, "accent": False},
                        {"note": "E2", "gate": True, "accent": False},
                        {"note": "G2", "gate": True, "accent": False},
                        {"note": "D2", "gate": True, "accent": True},
                        {"note": "D3", "gate": True, "accent": False},
                        {"note": "E2", "gate": True, "accent": False},
                        {"note": "B2", "gate": True, "accent": False},
                    ],
                    "3": [
                        {"note": "C5", "gate": True, "accent": True},
                        {"note": "REST", "gate": False, "accent": False},
                        {"note": "C6", "gate": True, "accent": False},
                        {"note": "REST", "gate": False, "accent": False},
                        {"note": "C5", "gate": True, "accent": True},
                        {"note": "REST", "gate": False, "accent": False},
                        {"note": "C6", "gate": True, "accent": False},
                        {"note": "C6", "gate": True, "accent": False},
                    ],
                },
            },
            "B": {
                "num_steps": 8,
                "step_ticks": 3,
                "tracks": {
                    "0": [
                        {"note": "C5", "gate": True, "accent": True},
                        {"note": "E5", "gate": True, "accent": False},
                        {"note": "G5", "gate": True, "accent": True},
                        {"note": "B5", "gate": True, "accent": False},
                        {"note": "A5", "gate": True, "accent": True},
                        {"note": "G5", "gate": True, "accent": False},
                        {"note": "F#5", "gate": True, "accent": False},
                        {"note": "E5", "gate": True, "accent": True},
                    ],
                    "1": [
                        {"note": "C4", "gate": True, "accent": False},
                        {"note": "G4", "gate": True, "accent": False},
                        {"note": "E4", "gate": True, "accent": False},
                        {"note": "G4", "gate": True, "accent": False},
                        {"note": "D4", "gate": True, "accent": False},
                        {"note": "A4", "gate": True, "accent": False},
                        {"note": "B4", "gate": True, "accent": False},
                        {"note": "E4", "gate": True, "accent": False},
                    ],
                    "2": [
                        {"note": "C2", "gate": True, "accent": True},
                        {"note": "C3", "gate": True, "accent": False},
                        {"note": "C2", "gate": True, "accent": False},
                        {"note": "D2", "gate": True, "accent": False},
                        {"note": "D2", "gate": True, "accent": True},
                        {"note": "D3", "gate": True, "accent": False},
                        {"note": "B1", "gate": True, "accent": False},
                        {"note": "E2", "gate": True, "accent": True},
                    ],
                    "3": [
                        {"note": "C5", "gate": True, "accent": True},
                        {"note": "C6", "gate": True, "accent": False},
                        {"note": "C5", "gate": True, "accent": False},
                        {"note": "REST", "gate": False, "accent": False},
                        {"note": "C5", "gate": True, "accent": True},
                        {"note": "C6", "gate": True, "accent": False},
                        {"note": "C5", "gate": True, "accent": True},
                        {"note": "C6", "gate": True, "accent": False},
                    ],
                },
            },
        },
        "order": ["A", "B"],
    },
    "nine_sisters_symphony": {
        "title": "Nine Sisters Polyphony",
        "num_tracks": 9,
        "bpm": 128.0,
        "filter": {"mode": "LP", "cutoff": 2600.0, "resonance": 0.35},
        "tracks": [dict(SISTER_TRACK_DEFAULTS[s], seat=s) for s in CANONICAL_SISTER_VOICES],
        "patterns": {
            "MAIN": {
                "num_steps": 8,
                "step_ticks": 4,
                "tracks": {
                    "0": ["C5", "E5", "G5", "B5", "A5", "G5", "E5", "D5"],
                    "1": ["C4", "G4", "E4", "G4", "F4", "C4", "G4", "B3"],
                    "2": ["C2", "C2", "G2", "G2", "F2", "F2", "G2", "G2"],
                    "3": ["E4", "REST", "G4", "REST", "A4", "REST", "B4", "REST"],
                    "4": ["C3", "G3", "C4", "G3", "F3", "C4", "G3", "D4"],
                    "5": ["C4", "C4", "E4", "E4", "F4", "F4", "G4", "G4"],
                    "6": ["G4", "E4", "C4", "E4", "A4", "F4", "D4", "B3"],
                    "7": ["C6", "REST", "G5", "REST", "A5", "REST", "G5", "REST"],
                    "8": ["C5", "REST", "C6", "REST", "C5", "C6", "C5", "REST"],
                },
            }
        },
        "order": ["MAIN"],
    },
    "hubbard_arpeggio_lead": {
        "title": "Hubbard Sync Arpeggio",
        "num_tracks": 3,
        "bpm": 144.0,
        "filter": {"mode": "BP", "cutoff": 1800.0, "resonance": 0.58},
        "tracks": [
            {"seat": "zoe", "waveform": "pulse", "pw": 0.30, "sync": True, "volume": 0.90},
            {"seat": "gemma", "waveform": "sawtooth", "pw": 0.50, "ring_mod": True, "volume": 0.80},
            {"seat": "tosi", "waveform": "triangle", "pw": 0.50, "volume": 0.92},
        ],
        "patterns": {
            "P0": {
                "num_steps": 12,
                "step_ticks": 2,
                "tracks": {
                    "0": ["A4", "C5", "E5", "A5", "E5", "C5", "G4", "B4", "D5", "G5", "D5", "B4"],
                    "1": ["A3", "E4", "A4", "E4", "A3", "E4", "G3", "D4", "G4", "D4", "G3", "D4"],
                    "2": ["A2", "A2", "A3", "A2", "E2", "A2", "G2", "G2", "G3", "G2", "D2", "G2"],
                },
            }
        },
        "order": ["P0"],
    },
}

SID_MULTITRACK_PRESETS: dict[str, dict[str, Any]] = MULTITRACK_PRESETS


class MultiTrackSIDComposer:
    """3-to-9 track sister-assigned MOS 6581 SID pattern composer and exporter."""

    def __init__(
        self,
        num_tracks: int = 3,
        bpm: float = 120.0,
        sample_rate: int = 22050,
        clock_hz: float = SID_CLOCK_PAL,
        title: str = "Zoe SID Song",
        registry: SeatRegistry | None = None,
    ) -> None:
        nt = SIDEngine._req_int(num_tracks, "num_tracks")
        if not (3 <= nt <= 9):
            raise ValueError(f"num_tracks must be between 3 and 9, got {nt}")
        sr = SIDEngine._req_int(sample_rate, "sample_rate")
        if sr < 8000:
            raise ValueError(f"sample_rate must be >= 8000, got {sr}")
        bpm_f = SIDEngine._validate_bpm(bpm)
        clk_f = SIDEngine._req_finite_float(clock_hz, "clock_hz")
        if clk_f <= 0.0:
            raise ValueError("clock_hz must be > 0")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("title must be a non-empty string")

        self.title: str = title.strip()
        self.bpm: float = bpm_f
        self.sample_rate: int = sr
        self.clock_hz: float = clk_f
        self.filter: SIDFilter = SIDFilter(mode="LP", cutoff=1800.0, resonance=0.45)

        reg = registry if registry is not None else SeatRegistry()
        self.tracks: list[SIDTrack] = []
        for idx in range(nt):
            seat = CANONICAL_SISTER_VOICES[idx]
            reg.get_seat(seat)
            d = SISTER_TRACK_DEFAULTS[seat]
            self.tracks.append(
                SIDTrack(
                    index=idx,
                    seat=seat,
                    name=d["name"],
                    waveform=d["waveform"],
                    pw=d["pw"],
                    adsr=tuple(d["adsr"]),
                    volume=d["volume"],
                )
            )

        self.patterns: dict[str, dict[str, Any]] = {}
        self.order: list[str] = []
        self._last_samples: list[int] = []
        self.add_pattern("P0", num_steps=16, step_ticks=4)
        self.order = ["P0"]

    @property
    def num_tracks(self) -> int:
        return len(self.tracks)

    def _validate_track_idx(self, track_idx: int) -> int:
        idx = SIDEngine._req_int(track_idx, "track_idx")
        if not (0 <= idx < len(self.tracks)):
            raise IndexError(f"track_idx {idx} out of range 0..{len(self.tracks) - 1}")
        return idx

    def assign_sister_voices(
        self,
        seats: Sequence[str] | None = None,
        registry: SeatRegistry | None = None,
    ) -> dict[int, str]:
        reg = registry if registry is not None else SeatRegistry()
        chosen = list(CANONICAL_SISTER_VOICES[: len(self.tracks)]) if seats is None else [str(s) for s in seats]
        if len(chosen) != len(self.tracks):
            raise ValueError(f"Expected {len(self.tracks)} seat names, got {len(chosen)}")
        mapping: dict[int, str] = {}
        for idx, sname in enumerate(chosen):
            reg.get_seat(sname)
            self.tracks[idx].seat = sname
            mapping[idx] = sname
        return mapping

    def set_bpm(self, bpm: float) -> float:
        self.bpm = SIDEngine._validate_bpm(bpm)
        return self.bpm

    def set_filter(
        self,
        mode: str = "LP",
        cutoff: float = 1800.0,
        resonance: float = 0.45,
    ) -> dict[str, Any]:
        if not isinstance(mode, str):
            raise ValueError(f"Invalid filter mode: {mode!r}")
        m = mode.strip().upper()
        if m not in VALID_FILTER_MODES:
            raise ValueError(f"Unknown filter mode {mode!r}; expected one of {VALID_FILTER_MODES}")
        fc = SIDEngine._req_finite_float(cutoff, "cutoff")
        res = SIDEngine._req_finite_float(resonance, "resonance")
        self.filter = SIDFilter(
            mode=m,
            cutoff=max(20.0, min(self.sample_rate * 0.45, fc)),
            resonance=max(0.0, min(0.99, res)),
        )
        return self.filter.to_dict()

    def set_track(
        self,
        track_idx: int,
        *,
        waveform: str | None = None,
        pw: float | None = None,
        adsr: Sequence[float] | None = None,
        sync: bool | None = None,
        ring_mod: bool | None = None,
        volume: float | None = None,
        mute: bool | None = None,
        solo: bool | None = None,
        filter_enabled: bool | None = None,
        seat: str | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        idx = self._validate_track_idx(track_idx)
        t = self.tracks[idx]
        if waveform is not None:
            if not isinstance(waveform, str) or waveform.strip().lower() not in VALID_WAVEFORMS:
                raise ValueError(f"Unknown waveform {waveform!r}")
            t.waveform = waveform.strip().lower()
        if pw is not None:
            t.pw = max(0.0, min(1.0, SIDEngine._req_finite_float(pw, "pw")))
        if adsr is not None:
            if isinstance(adsr, (str, bytes)) or not hasattr(adsr, "__len__") or len(adsr) != 4:
                raise ValueError("adsr must be a 4-element sequence")
            vals = tuple(max(0.0, SIDEngine._req_finite_float(x, "adsr")) for x in adsr)
            t.adsr = (vals[0], vals[1], min(1.0, vals[2]), vals[3])
        if sync is not None:
            if not isinstance(sync, bool):
                raise ValueError("sync must be a bool")
            t.sync = sync
        if ring_mod is not None:
            if not isinstance(ring_mod, bool):
                raise ValueError("ring_mod must be a bool")
            t.ring_mod = ring_mod
        if volume is not None:
            vol = SIDEngine._req_finite_float(volume, "volume")
            if vol < 0.0:
                raise ValueError("volume must be >= 0.0")
            t.volume = max(0.0, min(1.0, vol))
        if mute is not None:
            if not isinstance(mute, bool):
                raise ValueError("mute must be a bool")
            t.mute = mute
        if solo is not None:
            if not isinstance(solo, bool):
                raise ValueError("solo must be a bool")
            t.solo = solo
        if filter_enabled is not None:
            if not isinstance(filter_enabled, bool):
                raise ValueError("filter_enabled must be a bool")
            t.filter_enabled = filter_enabled
        if seat is not None:
            if not isinstance(seat, str) or not seat.strip():
                raise ValueError("seat must be a non-empty string")
            t.seat = seat.strip()
        if name is not None:
            if not isinstance(name, str) or not name.strip():
                raise ValueError("name must be a non-empty string")
            t.name = name.strip()
        return t.to_dict()

    def add_pattern(
        self,
        name: str,
        num_steps: int = 16,
        step_ticks: int = 4,
    ) -> dict[str, Any]:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Pattern name must be a non-empty string")
        ns = SIDEngine._req_int(num_steps, "num_steps")
        st = SIDEngine._req_int(step_ticks, "step_ticks")
        if not (8 <= ns <= 32):
            raise ValueError(f"num_steps must be between 8 and 32, got {ns}")
        if not (1 <= st <= 16):
            raise ValueError(f"step_ticks must be between 1 and 16, got {st}")
        pname = name.strip()
        tracks_grid: dict[int, list[dict[str, Any]]] = {
            t.index: [{"note": "REST", "gate": False, "accent": False} for _ in range(ns)]
            for t in self.tracks
        }
        self.patterns[pname] = {
            "name": pname,
            "num_steps": ns,
            "step_ticks": st,
            "tracks": tracks_grid,
        }
        return {"name": pname, "num_steps": ns, "step_ticks": st}

    def set_step(
        self,
        pattern_name: str,
        track_idx: int,
        step_idx: int,
        note: str | int | float = "C4",
        gate: bool = True,
        accent: bool = False,
    ) -> dict[str, Any]:
        if pattern_name not in self.patterns:
            raise KeyError(f"Unknown pattern {pattern_name!r}")
        tidx = self._validate_track_idx(track_idx)
        pat = self.patterns[pattern_name]
        sidx = SIDEngine._req_int(step_idx, "step_idx")
        if not (0 <= sidx < pat["num_steps"]):
            raise IndexError(f"step_idx {sidx} out of range 0..{pat['num_steps'] - 1}")
        if not isinstance(gate, bool) or not isinstance(accent, bool):
            raise ValueError("gate and accent must be booleans")
        hz = note_to_freq(note)
        clean_note = note.strip() if isinstance(note, str) else hz
        effective_gate = bool(gate) and (hz > 0.0)
        entry = {"note": clean_note, "gate": effective_gate, "accent": bool(accent)}
        pat["tracks"][tidx][sidx] = entry
        return dict(entry)

    def set_track_steps(
        self,
        pattern_name: str,
        track_idx: int,
        steps: Sequence[dict[str, Any] | str | int | float],
    ) -> list[dict[str, Any]]:
        if pattern_name not in self.patterns:
            raise KeyError(f"Unknown pattern {pattern_name!r}")
        tidx = self._validate_track_idx(track_idx)
        pat = self.patterns[pattern_name]
        ns = pat["num_steps"]
        if len(steps) > ns:
            raise ValueError(f"Received {len(steps)} steps for pattern of length {ns}")
        for sidx, raw in enumerate(steps):
            if isinstance(raw, dict):
                note_v = raw.get("note", "REST")
                gate_v = bool(raw.get("gate", note_to_freq(note_v) > 0.0))
                acc_v = bool(raw.get("accent", False))
                self.set_step(pattern_name, tidx, sidx, note=note_v, gate=gate_v, accent=acc_v)
            else:
                hz = note_to_freq(raw)
                self.set_step(pattern_name, tidx, sidx, note=raw, gate=(hz > 0.0), accent=False)
        return [dict(x) for x in pat["tracks"][tidx]]

    def set_order(self, order: Sequence[str]) -> list[str]:
        if isinstance(order, (str, bytes)) or not hasattr(order, "__len__") or len(order) == 0:
            raise ValueError("order must be a non-empty list of pattern names")
        clean: list[str] = []
        for pname in order:
            if not isinstance(pname, str) or pname not in self.patterns:
                raise KeyError(f"Unknown pattern {pname!r} in order")
            clean.append(pname)
        self.order = clean
        return list(self.order)

    def total_duration_sec(self) -> float:
        bpm_f = SIDEngine._validate_bpm(self.bpm)
        total = 0.0
        sec_per_tick = (60.0 / bpm_f) / 16.0
        for pname in self.order:
            pat = self.patterns[pname]
            total += pat["num_steps"] * pat["step_ticks"] * sec_per_tick
        if not math.isfinite(total):
            raise ValueError(f"Total duration must be finite, got {total!r}")
        return max(0.05, total)

    def _audible_track_indices(self) -> set[int]:
        any_solo = any(t.solo for t in self.tracks)
        return {
            t.index
            for t in self.tracks
            if (not t.mute) and (not any_solo or t.solo)
        }

    def _build_engine(self) -> SIDEngine:
        eng = SIDEngine(
            sample_rate=self.sample_rate,
            voices=len(self.tracks),
            bpm=self.bpm,
            clock_hz=self.clock_hz,
        )
        audible = self._audible_track_indices()
        for t in self.tracks:
            is_on = t.index in audible
            eng.set_voice(
                t.index,
                waveform=t.waveform if is_on else "off",
                freq=0.0,
                pw=t.pw,
                adsr=t.adsr,
                sync=t.sync,
                ring_mod=t.ring_mod,
                gate=False,
                filter_enabled=t.filter_enabled,
                seat=t.seat,
                volume=t.volume if is_on else 0.0,
            )
        eng.set_filter(self.filter.mode, self.filter.cutoff, self.filter.resonance)

        compiled_steps: list[dict[str, Any]] = []
        tick_cursor = 0
        for pname in self.order:
            pat = self.patterns[pname]
            ns = pat["num_steps"]
            pticks = pat["step_ticks"]
            for tidx in range(len(self.tracks)):
                if tidx not in audible:
                    continue
                tr = self.tracks[tidx]
                row = pat["tracks"][tidx]
                for sidx in range(ns):
                    cell = row[sidx]
                    step_tick = tick_cursor + sidx * pticks
                    compiled_steps.append(
                        {
                            "step": step_tick,
                            "voice": tidx,
                            "note": cell["note"] if cell["gate"] else "REST",
                            "waveform": tr.waveform,
                            "pw": tr.pw,
                            "adsr": tr.adsr,
                            "sync": tr.sync,
                            "ring_mod": tr.ring_mod,
                            "gate": bool(cell["gate"]),
                            "accent": bool(cell["accent"]),
                            "volume": tr.volume,
                            "seat": tr.seat,
                        }
                    )
            tick_cursor += ns * pticks

        if compiled_steps:
            eng.add_pattern("song_timeline", compiled_steps, bpm=self.bpm, step_ticks=1, loop=False)
        return eng

    def render_samples(self, duration_sec: float | None = None) -> list[int]:
        SIDEngine._validate_bpm(self.bpm)
        dur = (
            self.total_duration_sec()
            if duration_sec is None
            else SIDEngine._req_finite_float(duration_sec, "duration_sec")
        )
        if dur <= 0.0:
            raise ValueError(f"duration_sec must be > 0, got {dur!r}")
        eng = self._build_engine()
        samples = eng.render_samples(dur)
        self._last_samples = samples
        return list(samples)

    def render_wav_bytes(self, duration_sec: float | None = None) -> bytes:
        samples = self.render_samples(duration_sec)
        pcm = struct.pack(f"<{len(samples)}h", *samples) if samples else b""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm)
        return buf.getvalue()

    def render_waveform_to_vdi(
        self,
        ws: VDIWorkstation,
        duration_sec: float | None = None,
    ) -> VDIWorkstation:
        samples = self._last_samples if self._last_samples else self.render_samples(duration_sec)
        eng = SIDEngine(sample_rate=self.sample_rate, voices=len(self.tracks), bpm=self.bpm, clock_hz=self.clock_hz)
        eng.set_filter(self.filter.mode, self.filter.cutoff, self.filter.resonance)
        eng._last_samples = list(samples)
        return eng.render_waveform_to_vdi(ws)

    def render_waveform_vdi(
        self,
        width: int = 560,
        height: int = 170,
        duration_sec: float | None = None,
    ) -> VDIWorkstation:
        ws = VDIWorkstation(
            SIDEngine._req_int(width, "width"),
            SIDEngine._req_int(height, "height"),
        )
        return self.render_waveform_to_vdi(ws, duration_sec=duration_sec)

    def render_spectrum_to_vdi(
        self,
        ws: VDIWorkstation,
        bins: int = 24,
        duration_sec: float | None = None,
    ) -> VDIWorkstation:
        samples = self._last_samples if self._last_samples else self.render_samples(duration_sec)
        eng = SIDEngine(sample_rate=self.sample_rate, voices=len(self.tracks), bpm=self.bpm, clock_hz=self.clock_hz)
        eng.set_filter(self.filter.mode, self.filter.cutoff, self.filter.resonance)
        eng._last_samples = list(samples)
        return eng.render_spectrum_to_vdi(ws, bins=bins)

    def render_spectrum_vdi(
        self,
        width: int = 560,
        height: int = 170,
        bins: int = 24,
        duration_sec: float | None = None,
    ) -> VDIWorkstation:
        ws = VDIWorkstation(
            SIDEngine._req_int(width, "width"),
            SIDEngine._req_int(height, "height"),
        )
        return self.render_spectrum_to_vdi(ws, bins=bins, duration_sec=duration_sec)

    def to_project(self) -> SIDSongProject:
        return SIDSongProject(
            title=self.title,
            bpm=self.bpm,
            sample_rate=self.sample_rate,
            clock_hz=self.clock_hz,
            tracks=[SIDTrack(**vars(t)) for t in self.tracks],
            filter=SIDFilter(mode=self.filter.mode, cutoff=self.filter.cutoff, resonance=self.filter.resonance),
            patterns={
                pname: {
                    "name": pname,
                    "num_steps": pdata["num_steps"],
                    "step_ticks": pdata["step_ticks"],
                    "tracks": {tidx: [dict(st) for st in row] for tidx, row in pdata["tracks"].items()},
                }
                for pname, pdata in self.patterns.items()
            },
            order=list(self.order),
        )

    def to_dict(self) -> dict[str, Any]:
        return self.to_project().to_dict()

    def load_dict(self, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict) or data.get("schema") != "ZSIDM1":
            raise ValueError("Invalid multi-track SID payload (missing ZSIDM1 schema)")
        try:
            title_raw = data["title"]
            bpm_raw = data["bpm"]
            sr_raw = data["sample_rate"]
            tracks_raw = data["tracks"]
            filter_raw = data["filter"]
            patterns_raw = data["patterns"]
            order_raw = data["order"]
        except KeyError as exc:
            raise ValueError(f"Missing required ZSIDM1 field: {exc}") from exc

        if not isinstance(title_raw, str) or not title_raw.strip():
            raise ValueError("title must be a non-empty string")
        bpm = SIDEngine._validate_bpm(bpm_raw)
        sr = SIDEngine._req_int(sr_raw, "sample_rate")
        clk = SIDEngine._req_finite_float(data.get("clock_hz", SID_CLOCK_PAL), "clock_hz")
        if sr < 8000 or clk <= 0.0:
            raise ValueError("Invalid sample_rate or clock_hz")
        if not isinstance(tracks_raw, list) or not (3 <= len(tracks_raw) <= 9):
            raise ValueError("tracks must be a list of 3..9 tracks")

        new_tracks: list[SIDTrack] = []
        for idx, td in enumerate(tracks_raw):
            if not isinstance(td, dict):
                raise ValueError(f"tracks[{idx}] must be a dict")
            wf_raw = td.get("waveform", "pulse")
            if not isinstance(wf_raw, str) or wf_raw.strip().lower() not in VALID_WAVEFORMS:
                raise ValueError(f"Invalid waveform in tracks[{idx}]")
            pw = max(0.0, min(1.0, SIDEngine._req_finite_float(td.get("pw", 0.5), f"tracks[{idx}].pw")))
            adsr_raw = td.get("adsr", (0.008, 0.08, 0.65, 0.12))
            if not isinstance(adsr_raw, (list, tuple)) or len(adsr_raw) != 4:
                raise ValueError(f"tracks[{idx}].adsr must have 4 elements")
            adsr_f = tuple(max(0.0, SIDEngine._req_finite_float(x, f"tracks[{idx}].adsr")) for x in adsr_raw)
            vol = SIDEngine._req_finite_float(td.get("volume", 0.85), f"tracks[{idx}].volume")
            if vol < 0.0:
                raise ValueError(f"tracks[{idx}].volume must be >= 0")
            seat = str(td.get("seat", CANONICAL_SISTER_VOICES[idx]))
            tname = str(td.get("name", f"Track {idx + 1}"))
            new_tracks.append(
                SIDTrack(
                    index=idx,
                    seat=seat,
                    name=tname,
                    waveform=wf_raw.strip().lower(),
                    pw=pw,
                    adsr=(adsr_f[0], adsr_f[1], min(1.0, adsr_f[2]), adsr_f[3]),
                    sync=bool(td.get("sync", False)),
                    ring_mod=bool(td.get("ring_mod", False)),
                    volume=min(1.0, vol),
                    mute=bool(td.get("mute", False)),
                    solo=bool(td.get("solo", False)),
                    filter_enabled=bool(td.get("filter_enabled", True)),
                )
            )

        if not isinstance(filter_raw, dict):
            raise ValueError("filter must be a dict")
        f_mode_raw = filter_raw.get("mode", "OFF")
        if not isinstance(f_mode_raw, str) or f_mode_raw.strip().upper() not in VALID_FILTER_MODES:
            raise ValueError(f"Invalid filter mode {f_mode_raw!r}")
        f_cut = max(20.0, min(sr * 0.45, SIDEngine._req_finite_float(filter_raw.get("cutoff", 1800.0), "filter.cutoff")))
        f_res = max(0.0, min(0.99, SIDEngine._req_finite_float(filter_raw.get("resonance", 0.45), "filter.resonance")))
        new_filter = SIDFilter(mode=f_mode_raw.strip().upper(), cutoff=f_cut, resonance=f_res)

        if not isinstance(patterns_raw, dict) or not patterns_raw:
            raise ValueError("patterns must be a non-empty dict")
        new_patterns: dict[str, dict[str, Any]] = {}
        for pname, pdata in patterns_raw.items():
            if not isinstance(pname, str) or not pname.strip():
                raise ValueError("Pattern name must be a non-empty string")
            if not isinstance(pdata, dict):
                raise ValueError(f"Pattern {pname!r} must be a dict")
            ns = SIDEngine._req_int(pdata.get("num_steps", 16), f"patterns[{pname}].num_steps")
            st = SIDEngine._req_int(pdata.get("step_ticks", 4), f"patterns[{pname}].step_ticks")
            if not (8 <= ns <= 32) or not (1 <= st <= 16):
                raise ValueError(f"Invalid num_steps/step_ticks in pattern {pname!r}")
            tr_map_raw = pdata.get("tracks", {})
            if not isinstance(tr_map_raw, dict):
                raise ValueError(f"patterns[{pname}].tracks must be a dict")
            clean_tracks: dict[int, list[dict[str, Any]]] = {}
            for tidx in range(len(new_tracks)):
                raw_row = tr_map_raw.get(str(tidx), tr_map_raw.get(tidx, []))
                if not isinstance(raw_row, list):
                    raise ValueError(f"Pattern {pname!r} track {tidx} must be a list")
                row: list[dict[str, Any]] = []
                for sidx in range(ns):
                    if sidx < len(raw_row):
                        cell = raw_row[sidx]
                        if isinstance(cell, dict):
                            nv = cell.get("note", "REST")
                            hz = note_to_freq(nv)
                            gv = bool(cell.get("gate", hz > 0.0)) and (hz > 0.0)
                            av = bool(cell.get("accent", False))
                            row.append({"note": nv.strip() if isinstance(nv, str) else hz, "gate": gv, "accent": av})
                        else:
                            hz = note_to_freq(cell)
                            row.append({"note": cell.strip() if isinstance(cell, str) else hz, "gate": hz > 0.0, "accent": False})
                    else:
                        row.append({"note": "REST", "gate": False, "accent": False})
                clean_tracks[tidx] = row
            new_patterns[str(pname)] = {
                "name": str(pname),
                "num_steps": ns,
                "step_ticks": st,
                "tracks": clean_tracks,
            }

        if not isinstance(order_raw, list) or not order_raw:
            raise ValueError("order must be a non-empty list")
        new_order: list[str] = []
        for pname in order_raw:
            if not isinstance(pname, str) or pname not in new_patterns:
                raise ValueError(f"Unknown pattern {pname!r} in order")
            new_order.append(pname)

        self.title = title_raw.strip()
        self.bpm = bpm
        self.sample_rate = sr
        self.clock_hz = clk
        self.tracks = new_tracks
        self.filter = new_filter
        self.patterns = new_patterns
        self.order = new_order
        self._last_samples = []
        return self.to_dict()

    def export_sidz(self) -> bytes:
        SIDEngine._validate_bpm(self.bpm)
        raw_json = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return b"SIDZ1\n" + zlib.compress(raw_json, level=6)

    def export_iff(self) -> bytes:
        bpm_f = SIDEngine._validate_bpm(self.bpm)
        payload = self.to_dict()
        raw_json = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        try:
            vhdr = struct.pack(">IHf", self.sample_rate, len(self.tracks), bpm_f)
        except OverflowError as exc:
            raise ValueError(f"Invalid bpm for IFF header: {exc}") from exc
        synt = json.dumps({"tracks": payload["tracks"], "filter": payload["filter"]}, sort_keys=True).encode("utf-8")
        patn = json.dumps(payload["patterns"], sort_keys=True).encode("utf-8")
        ordr = json.dumps(payload["order"]).encode("utf-8")
        return iff_encode(
            "ZSID",
            [
                ("VHDR", vhdr),
                ("SYNT", synt),
                ("PATN", patn),
                ("ORDR", ordr),
                ("BODY", raw_json),
                ("ANNO", b"Zoe Creative Intelligence Multi-Track SID Studio"),
            ],
        )

    def save_score(self, path: str | pathlib.Path) -> str:
        SIDEngine._validate_bpm(self.bpm)
        target = pathlib.Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        suf = target.suffix.lower()
        if suf == ".iff":
            target.write_bytes(self.export_iff())
        elif suf == ".json":
            target.write_bytes(json.dumps(self.to_dict(), indent=2, sort_keys=True).encode("utf-8"))
        else:
            target.write_bytes(self.export_sidz())
        return str(target)

    def load_score(self, path: str | pathlib.Path) -> dict[str, Any]:
        target = pathlib.Path(path)
        try:
            raw = target.read_bytes()
        except OSError as exc:
            raise ValueError(f"Cannot read multi-track SID score {path!r}: {exc}") from exc

        if raw.startswith(b"FORM"):
            try:
                form_type, chunks = iff_decode(raw)
            except DRIError as exc:
                raise ValueError(f"Invalid IFF score: {exc}") from exc
            if form_type != "ZSID":
                raise ValueError(f"Expected IFF FORM type 'ZSID', got {form_type!r}")
            chunk_map = {cid: cdata for cid, cdata in chunks}
            if "BODY" not in chunk_map:
                raise ValueError("Missing BODY chunk in ZSID IFF score")
            try:
                data = json.loads(chunk_map["BODY"].decode("utf-8"))
            except Exception as exc:
                raise ValueError(f"Corrupt ZSID BODY chunk: {exc}") from exc
            return self.load_dict(data)

        if raw.startswith(b"SIDZ1\n"):
            try:
                data = json.loads(zlib.decompress(raw[6:]).decode("utf-8"))
            except Exception as exc:
                raise ValueError(f"Corrupt .sidz score: {exc}") from exc
            return self.load_dict(data)

        if raw.lstrip().startswith(b"{"):
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                raise ValueError(f"Corrupt JSON score: {exc}") from exc
            return self.load_dict(data)

        raise ValueError(f"Unrecognized multi-track SID score file: {path!r}")

    @staticmethod
    def list_presets() -> list[dict[str, Any]]:
        return [
            {
                "id": pid,
                "title": spec["title"],
                "num_tracks": spec["num_tracks"],
                "bpm": spec["bpm"],
                "order": list(spec["order"]),
            }
            for pid, spec in MULTITRACK_PRESETS.items()
        ]

    def load_preset(self, preset_id: str) -> dict[str, Any]:
        if not isinstance(preset_id, str) or preset_id.strip() not in MULTITRACK_PRESETS:
            raise ValueError(
                f"Unknown multi-track preset {preset_id!r}; expected one of {tuple(MULTITRACK_PRESETS)}"
            )
        spec = MULTITRACK_PRESETS[preset_id.strip()]
        payload = {
            "schema": "ZSIDM1",
            "title": spec["title"],
            "bpm": spec["bpm"],
            "sample_rate": self.sample_rate,
            "clock_hz": self.clock_hz,
            "tracks": spec["tracks"],
            "filter": spec["filter"],
            "patterns": spec["patterns"],
            "order": spec["order"],
        }
        return self.load_dict(payload)

    @classmethod
    def from_preset(
        cls,
        preset_id: str,
        sample_rate: int = 22050,
    ) -> "MultiTrackSIDComposer":
        if not isinstance(preset_id, str) or preset_id.strip() not in MULTITRACK_PRESETS:
            raise ValueError(
                f"Unknown multi-track preset {preset_id!r}; expected one of {tuple(MULTITRACK_PRESETS)}"
            )
        spec = MULTITRACK_PRESETS[preset_id.strip()]
        comp = cls(
            num_tracks=spec["num_tracks"],
            bpm=spec["bpm"],
            sample_rate=sample_rate,
            title=spec["title"],
        )
        comp.load_preset(preset_id)
        return comp
