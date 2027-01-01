"""Zoe Native Browser Pilot -- Pure-Python Stdlib Browser Engine (Zero Playwright, Zero Node.js).

Replaces heavy Node.js/Playwright wrappers with a fast, auditable, loopback-only browser bridge
designed natively for Brave Browser (Manifest V3 Extension Relay + Pure-Python RFC 6455 CDP fallback).

Constitutional & Safety Invariants (Mono Lead, Zoe Support, Sage Verifier):
  - Loopback-only binding (`127.0.0.1` / `localhost` / `::1`) with per-install 256-bit bearer token.
  - Strict URL scheme allowlist (`http://` and `https://` only; blocks `javascript:`, `file://`, `chrome://`, `brave://`).
  - Hard Anti-CAPTCHA & Auth-Gate Abstention: NEVER clicks, solves, waits out, or bypasses CAPTCHAs
    (`recaptcha`, `hcaptcha`, `turnstile`, `altcha`, `"verify you are human"`) or credential/password/OTP fields;
    returns `verdict="ABSTAIN_HUMAN_REQUIRED"` and hands control back to the user.
  - Kloster Operational Metacognition A_tau(p) (`tau=0.08`): abstains (`verdict="ABSTAIN_AMBIGUOUS"`)
    whenever multiple competing interactive elements survive threshold tau instead of guessing.
  - One-click Pause / Emergency-Stop kill switch and append-only audit log (never logs filled input values).
  - `cloud_tokens_used=0`, `sentience_claimed=False`, `clinical_action_authorized=False`, `zoe_clone_claimed=False`.
"""

from __future__ import annotations

import argparse
import base64
from collections import deque
from dataclasses import dataclass, field
import hashlib
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import socket
import struct
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib import error as urlerror, request as urlrequest
from urllib.parse import urlparse
import uuid


PILOT_CONTRACT = "zoe-browser-pilot/v1"
DEFAULT_PILOT_HOST = "127.0.0.1"
DEFAULT_PILOT_PORT = 8781
DEFAULT_TAU = 0.08
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
ALLOWED_URL_SCHEMES = frozenset({"http", "https"})

ALLOWED_ACTIONS = frozenset(
    {
        "tabs",
        "open_tab",
        "activate_tab",
        "navigate",
        "snapshot",
        "click",
        "fill",
        "select",
        "upload_file",
        "reload_extension",
        "accept_dialog",
        "press_key",
        "scroll",
        "screenshot",
    }
)

_FORBIDDEN_UPLOAD_NAME_RE = re.compile(
    r"(?:^|/)(?:\.env(?:\..+)?|\.ssh|\.gnupg|id_rsa|id_ed25519|cookies\.sqlite|login\s*data|local_config\.json|token)$"
    r"|\.(?:pem|key|p12|pfx|kdbx)$",
    re.IGNORECASE,
)

_CAPTCHA_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\brecaptcha\b|g-recaptcha|google\.com/recaptcha", re.IGNORECASE),
    re.compile(r"\bhcaptcha\b|h-captcha|hcaptcha\.com", re.IGNORECASE),
    re.compile(r"cf-turnstile|challenges\.cloudflare\.com|\bturnstile\b", re.IGNORECASE),
    re.compile(r"\baltcha\b", re.IGNORECASE),
    re.compile(r"verify\s+you\s+are\s+human|i['’]?m\s+not\s+a\s+robot|human\s+verification", re.IGNORECASE),
    re.compile(r"checking\s+your\s+browser|attention\s+required!\s*\|\s*cloudflare", re.IGNORECASE),
)

_AUTH_FIELD_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bpassword\b|\bpasscode\b|\bpassphrase\b", re.IGNORECASE),
    re.compile(r"\bone[-_\s]?time[-_\s]?code\b|\botp\b|\btotp\b|\bhotp\b|\b2fa\b|\bmfa\b|\bauthenticator\b", re.IGNORECASE),
    re.compile(r"\bsecret\s*key\b|\bsecurity\s*code\b|\bverification\s*code\b", re.IGNORECASE),
)


def default_config_dir() -> Path:
    return Path.home() / ".config" / "zoe-browser-pilot"


def default_data_dir() -> Path:
    return Path.home() / ".local" / "share" / "zoe-browser-pilot"


def ensure_pilot_token(config_dir: Path | None = None) -> str:
    """Load or create a per-install 256-bit loopback bearer token (mode 0600, outside git)."""
    cdir = config_dir or default_config_dir()
    cdir.mkdir(parents=True, exist_ok=True)
    tok_path = cdir / "token"
    if tok_path.is_file():
        existing = tok_path.read_text(encoding="utf-8").strip()
        if len(existing) >= 32:
            return existing
    token = secrets.token_hex(32)
    tok_path.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(tok_path, 0o600)
    except OSError:
        pass
    return token


def validate_navigation_url(url: str) -> Tuple[bool, str]:
    """Allow strictly http:// and https:// URLs with a non-empty host."""
    cleaned = str(url or "").strip()
    if not cleaned:
        return False, "URL must not be empty"
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return False, "Malformed URL"
    scheme = (parsed.scheme or "").lower()
    if scheme not in ALLOWED_URL_SCHEMES:
        return False, f"Blocked URL scheme {scheme!r}; only http and https are allowed"
    if not (parsed.hostname or "").strip():
        return False, "URL must include a hostname"
    return True, cleaned


def detect_captcha_signals(text_or_html: str) -> List[str]:
    """Return matched anti-bot/CAPTCHA signatures so Zoe hard-abstains for human action."""
    if not text_or_html:
        return []
    hits: List[str] = []
    for pat in _CAPTCHA_PATTERNS:
        m = pat.search(text_or_html)
        if m:
            hits.append(m.group(0))
    return hits


def is_sensitive_auth_target(target_meta: Dict[str, Any]) -> bool:
    """Return True if a target input/element is a password, OTP, 2FA, or CAPTCHA control."""
    input_type = str(target_meta.get("input_type") or target_meta.get("type") or "").lower()
    if input_type == "password":
        return True
    autocomplete = str(target_meta.get("autocomplete") or "").lower()
    if any(k in autocomplete for k in ("password", "one-time-code", "cc-number", "cc-csc")):
        return True
    combined = " ".join(
        str(target_meta.get(k) or "")
        for k in ("label", "name", "id", "placeholder", "selector", "text", "aria_label", "role")
    )
    if detect_captcha_signals(combined):
        return True
    return any(pat.search(combined) for pat in _AUTH_FIELD_PATTERNS)


def kloster_disambiguate_candidates(
    candidates: Sequence[Dict[str, Any]],
    *,
    tau: float = DEFAULT_TAU,
) -> Dict[str, Any]:
    """Apply Kloster A_tau(p) accessible-alternatives gating to candidate DOM elements.

    Each candidate dict carries a numeric `score` in (0, +inf). Softmax probabilities are computed
    over scores; A_tau(p) = |{i : p_i > tau}|. Only A_tau == 1 (or single clear winner with top
    probability >= 0.85 when tau allows) proceeds automatically; otherwise Zoe abstains cleanly.
    """
    if not candidates:
        return {
            "verdict": "ABSTAIN_NO_MATCH",
            "a_tau": 0,
            "tau": tau,
            "selected": None,
            "candidates": [],
        }
    scores = [float(c.get("score", 0.0)) for c in candidates]
    top = max(scores)
    exps = [math.exp((s - top) * 4.0) for s in scores]
    total = math.fsum(exps)
    probs = [e / total for e in exps] if total > 0.0 else [1.0 / len(candidates)] * len(candidates)

    ranked = sorted(
        [
            {**c, "probability": round(p, 6)}
            for c, p in zip(candidates, probs)
        ],
        key=lambda item: (-item["probability"], str(item.get("zoe_ref", ""))),
    )
    a_tau = sum(1 for item in ranked if item["probability"] > tau)
    phi_4 = round((math.fsum(item["probability"] ** 4 for item in ranked)) ** 0.25, 6)
    top1_margin = round(
        ranked[0]["probability"] - (ranked[1]["probability"] if len(ranked) > 1 else 0.0),
        6,
    )
    if a_tau == 1:
        return {
            "verdict": "PROCEED",
            "a_tau": a_tau,
            "phi_4": phi_4,
            "top1_margin": top1_margin,
            "tau": tau,
            "selected": ranked[0],
            "candidates": ranked[:5],
        }
    return {
        "verdict": "ABSTAIN_AMBIGUOUS",
        "a_tau": a_tau,
        "phi_4": phi_4,
        "top1_margin": top1_margin,
        "tau": tau,
        "selected": None,
        "candidates": ranked[:5],
    }


def check_action_safety(action: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Pre-flight constitutional firewall executed before any command reaches Brave."""
    act = str(action or "").strip().lower()
    if act not in ALLOWED_ACTIONS:
        return {"allowed": False, "verdict": "REJECT_UNKNOWN_ACTION", "reason": f"Unsupported action: {act!r}"}
    if act in ("open_tab", "navigate"):
        ok_url, detail = validate_navigation_url(str(params.get("url", "")))
        if not ok_url:
            return {"allowed": False, "verdict": "REJECT_BLOCKED_URL", "reason": detail}
    if act in ("click", "fill", "select", "upload_file"):
        if is_sensitive_auth_target(params):
            return {
                "allowed": False,
                "verdict": "ABSTAIN_HUMAN_REQUIRED",
                "reason": "Target appears to be a password, OTP/2FA, or CAPTCHA control; human action required.",
            }
    if act == "upload_file":
        fname = str(params.get("filename") or "").strip()
        if not fname or _FORBIDDEN_UPLOAD_NAME_RE.search(fname):
            return {
                "allowed": False,
                "verdict": "REJECT_FORBIDDEN_FILE",
                "reason": f"Refused empty or sensitive credential filename for upload_file: {fname!r}",
            }
        b64 = str(params.get("file_base64") or "")
        if not b64 or len(b64) > 14 * 1024 * 1024:
            return {
                "allowed": False,
                "verdict": "REJECT_INVALID_PAYLOAD",
                "reason": "upload_file requires non-empty file_base64 <= 10 MiB raw.",
            }
    return {"allowed": True, "verdict": "PROCEED", "reason": "ok"}


def screen_page_snapshot(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Screen a returned DOM snapshot for CAPTCHA / anti-bot / auth walls."""
    text_blob = " ".join(
        [
            str(snapshot.get("title") or ""),
            str(snapshot.get("url") or ""),
            str(snapshot.get("text_preview") or ""),
            " ".join(str(x) for x in snapshot.get("iframe_srcs", [])),
        ]
    )
    captcha_hits = detect_captcha_signals(text_blob)
    if snapshot.get("captcha_detected"):
        captcha_hits.append("dom_captcha_marker")
    has_password = bool(snapshot.get("password_field_detected"))
    human_required = bool(captcha_hits)
    return {
        "captcha_detected": bool(captcha_hits),
        "captcha_signals": sorted(set(captcha_hits)),
        "password_field_detected": has_password,
        "human_required": human_required,
        "verdict": "ABSTAIN_HUMAN_REQUIRED" if human_required else "CLEAR",
    }


class PurePythonCDPClient:
    """Zero-dependency pure-Python stdlib RFC 6455 WebSocket client for Chromium/Brave CDP."""

    @staticmethod
    def encode_ws_client_frame(payload: bytes, *, opcode: int = 0x1, mask_key: bytes | None = None) -> bytes:
        key = mask_key if mask_key is not None else os.urandom(4)
        length = len(payload)
        header = bytearray([0x80 | (opcode & 0x0F)])
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(key)
        masked = bytes(b ^ key[i % 4] for i, b in enumerate(payload))
        return bytes(header) + masked

    @staticmethod
    def decode_ws_server_frame(raw: bytes) -> Tuple[int, bytes, int]:
        """Decode one unmasked server WebSocket frame; returns (opcode, payload, bytes_consumed)."""
        if len(raw) < 2:
            raise ValueError("Incomplete WebSocket frame header")
        opcode = raw[0] & 0x0F
        masked = bool(raw[1] & 0x80)
        length = raw[1] & 0x7F
        offset = 2
        if length == 126:
            length = struct.unpack("!H", raw[offset : offset + 2])[0]
            offset += 2
        elif length == 127:
            length = struct.unpack("!Q", raw[offset : offset + 8])[0]
            offset += 8
        mask_key = b""
        if masked:
            mask_key = raw[offset : offset + 4]
            offset += 4
        payload = raw[offset : offset + length]
        if masked:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        return opcode, payload, offset + length

    @classmethod
    def list_targets(cls, host: str = "127.0.0.1", port: int = 9222, timeout: float = 2.0) -> List[Dict[str, Any]]:
        if host not in LOOPBACK_HOSTS:
            raise ValueError("CDP host must be loopback")
        with urlrequest.urlopen(f"http://{host}:{port}/json/list", timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    @classmethod
    def send_cdp_command(
        cls,
        ws_url: str,
        method: str,
        params: Dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> Dict[str, Any]:
        parsed = urlparse(ws_url)
        host = parsed.hostname or ""
        if host not in LOOPBACK_HOSTS:
            raise ValueError("CDP WebSocket URL must be loopback")
        port = parsed.port or 9222
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        sec_key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {sec_key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")

        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(req)
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    raise ConnectionError("CDP WebSocket handshake closed")
                buf += chunk
            hdr_end = buf.index(b"\r\n\r\n") + 4
            if b"101" not in buf[:hdr_end].split(b"\r\n", 1)[0]:
                raise ConnectionError("CDP WebSocket upgrade rejected")
            leftover = buf[hdr_end:]

            msg_id = 1
            payload = json.dumps({"id": msg_id, "method": method, "params": params or {}}).encode("utf-8")
            sock.sendall(cls.encode_ws_client_frame(payload))

            data_buf = leftover
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                while len(data_buf) >= 2:
                    try:
                        opcode, frame_body, consumed = cls.decode_ws_server_frame(data_buf)
                    except ValueError:
                        break
                    if len(frame_body) < 1 and consumed > len(data_buf):
                        break
                    data_buf = data_buf[consumed:]
                    if opcode == 0x1:
                        msg = json.loads(frame_body.decode("utf-8"))
                        if msg.get("id") == msg_id:
                            return msg
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data_buf += chunk
        raise TimeoutError(f"CDP command {method!r} timed out")


@dataclass
class _PendingCommand:
    command_id: str
    action: str
    params: Dict[str, Any]
    event: threading.Event = field(default_factory=threading.Event)
    result: Dict[str, Any] | None = None


class MoutonPilotController:
    """Pure-Python stdlib Michele Mouton Confidence & Control Layer for Zoe Browser Pilot.

    Implements:
      - Ville-Doob online exchangeability power martingale (M58: E[eps * u^(eps-1)] == 1)
        detecting unexpected DOM/page shifts cleanly.
      - 4x dual-window SLO error-budget burn guard & bounded retry cap (M62, max_retries=2)
        preventing runaway positive-feedback retry storms.
      - Pre-flight Fabrizia Pons pace-note hazard evaluation before any DOM actuation.
    """

    def __init__(
        self,
        *,
        martingale_eps: float = 0.72,
        martingale_threshold: float = 16.0,
        fast_window_s: float = 60.0,
        slow_multiplier: float = 4.0,
        max_error_rate: float = 0.25,
        max_retries: int = 2,
        base_backoff_s: float = 0.25,
    ) -> None:
        self.martingale_eps = max(0.25, min(0.95, float(martingale_eps)))
        self.martingale_threshold = max(2.0, float(martingale_threshold))
        self.martingale_value = 1.0
        self.martingale_shifts = 0
        self.fast_window_s = max(5.0, float(fast_window_s))
        self.slow_window_s = self.fast_window_s * max(2.0, float(slow_multiplier))
        self.max_error_rate = max(0.01, min(0.95, float(max_error_rate)))
        self.max_retries = max(0, min(4, int(max_retries)))
        self.base_backoff_s = max(0.05, float(base_backoff_s))
        self._outcomes: deque[Tuple[float, bool, str]] = deque(maxlen=512)
        self._last_dom_sig: str = ""
        self.dom_drift_count: int = 0

    def backoff_schedule_s(self) -> List[float]:
        return [round(self.base_backoff_s * (2 ** k), 4) for k in range(self.max_retries)]

    def record_outcome(
        self,
        *,
        action: str,
        ok: bool,
        dom_sig: str = "",
        verdict: str = "OK",
        now_s: float | None = None,
    ) -> Dict[str, Any]:
        t = time.monotonic() if now_s is None else float(now_s)
        self._outcomes.append((t, bool(ok), str(action)))
        dom_shifted = bool(dom_sig and self._last_dom_sig and dom_sig != self._last_dom_sig)
        if dom_shifted:
            self.dom_drift_count += 1
        if dom_sig:
            self._last_dom_sig = dom_sig

        # Update Ville-Doob exchangeability power martingale on outcome nonconformity
        if not ok or str(verdict).startswith("TIMEOUT_"):
            u = 0.05
        elif dom_shifted:
            u = 0.18
        else:
            u = 0.90
        factor = self.martingale_eps * (u ** (self.martingale_eps - 1.0))
        self.martingale_value = min(1e6, max(1e-6, self.martingale_value * factor))
        shift_tripped = self.martingale_value >= self.martingale_threshold
        reported_m = self.martingale_value
        if shift_tripped:
            self.martingale_shifts += 1
            self.martingale_value = 1.0
        return {
            "martingale_value": round(reported_m, 4),
            "shift_detected": bool(shift_tripped),
            "dom_shifted": dom_shifted,
            "slo": self.slo_status(now_s=t),
        }

    def slo_status(self, *, now_s: float | None = None) -> Dict[str, Any]:
        t = time.monotonic() if now_s is None else float(now_s)
        while self._outcomes and (t - self._outcomes[0][0]) > self.slow_window_s:
            self._outcomes.popleft()
        slow = list(self._outcomes)
        fast = [ev for ev in slow if (t - ev[0]) <= self.fast_window_s]
        fast_err = (sum(1 for _, ok, _ in fast if not ok) / len(fast)) if fast else 0.0
        slow_err = (sum(1 for _, ok, _ in slow if not ok) / len(slow)) if slow else 0.0
        burn_breached = len(fast) >= 3 and fast_err > self.max_error_rate and slow_err > (self.max_error_rate * 0.75)
        return {
            "fast_samples": len(fast),
            "slow_samples": len(slow),
            "fast_error_rate": round(fast_err, 4),
            "slow_error_rate": round(slow_err, 4),
            "window_ratio": round(self.slow_window_s / self.fast_window_s, 2),
            "burn_breached": bool(burn_breached),
            "max_retries": self.max_retries,
            "retry_schedule_s": self.backoff_schedule_s(),
        }

    def evaluate_pace_note(
        self,
        action: str,
        params: Dict[str, Any],
        *,
        snapshot: Dict[str, Any] | None = None,
        candidates: Sequence[Dict[str, Any]] | None = None,
        now_s: float | None = None,
    ) -> Dict[str, Any]:
        """Pre-flight pace-note evaluation combining safety firewall, Kloster A_tau/Phi_4, and SLO burn."""
        slo = self.slo_status(now_s=now_s)
        safety = check_action_safety(action, params)
        if not safety["allowed"]:
            return {
                "ok": True,
                "allowed": False,
                "verdict": safety["verdict"],
                "pace_callout": f"{action.upper()} · {safety['verdict']} · {safety['reason']}",
                "slo": slo,
                "martingale_value": round(self.martingale_value, 4),
            }
        if snapshot:
            scr = screen_page_snapshot(snapshot)
            if scr["human_required"]:
                return {
                    "ok": True,
                    "allowed": False,
                    "verdict": "ABSTAIN_HUMAN_REQUIRED",
                    "pace_callout": f"{action.upper()} · ABSTAIN_HUMAN_REQUIRED · CAPTCHA/auth wall detected",
                    "safety": scr,
                    "slo": slo,
                    "martingale_value": round(self.martingale_value, 4),
                }
        if slo["burn_breached"]:
            return {
                "ok": True,
                "allowed": False,
                "verdict": "ABSTAIN_SLO_BURN",
                "pace_callout": f"{action.upper()} · ABSTAIN_SLO_BURN · 4x dual-window error budget exhausted",
                "slo": slo,
                "martingale_value": round(self.martingale_value, 4),
            }
        kl = None
        if candidates is not None:
            kl = kloster_disambiguate_candidates(candidates, tau=DEFAULT_TAU)
            if kl["verdict"] != "PROCEED":
                return {
                    "ok": True,
                    "allowed": False,
                    "verdict": kl["verdict"],
                    "pace_callout": f"{action.upper()} · {kl['verdict']} · A_tau={kl['a_tau']} Phi_4={kl.get('phi_4', 0.0):.2f}",
                    "kloster": kl,
                    "slo": slo,
                    "martingale_value": round(self.martingale_value, 4),
                }
        return {
            "ok": True,
            "allowed": True,
            "verdict": "COMMIT",
            "pace_callout": f"{action.upper()} · COMMIT · M={self.martingale_value:.2f} · retries<={self.max_retries}",
            "kloster": kl,
            "slo": slo,
            "martingale_value": round(self.martingale_value, 4),
        }

    def snapshot(self) -> Dict[str, Any]:
        return {
            "doctrine": "michele_mouton_edge_control",
            "martingale_value": round(self.martingale_value, 4),
            "martingale_threshold": self.martingale_threshold,
            "martingale_shifts": int(self.martingale_shifts),
            "dom_drift_count": int(self.dom_drift_count),
            "slo": self.slo_status(),
        }


class BrowserPilotState:
    """Thread-safe queue, kill-switch state, and audit ledger for the MV3 Brave Extension relay."""

    def __init__(self, token: str, audit_path: Path | None = None) -> None:
        self.token = token
        self.audit_path = audit_path or (default_data_dir() / "audit.jsonl")
        self._lock = threading.Lock()
        self._paused = False
        self._queue: queue.Queue[_PendingCommand] = queue.Queue()
        self._pending: Dict[str, _PendingCommand] = {}
        self._last_heartbeat: float = 0.0
        self._extension_info: Dict[str, Any] = {}
        self._recent_audit: deque[Dict[str, Any]] = deque(maxlen=50)
        self._gem_inbox: deque[Dict[str, Any]] = deque(maxlen=200)
        self._gem_seq: int = 0
        self.mouton = MoutonPilotController()

    def set_paused(self, paused: bool) -> Dict[str, Any]:
        with self._lock:
            self._paused = bool(paused)
        self._log_audit("kill_switch", {"paused": self._paused}, "PAUSED" if self._paused else "RESUMED")
        return {"ok": True, "paused": self._paused}

    def record_heartbeat(self, info: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._last_heartbeat = time.time()
            self._extension_info = dict(info)
            paused = self._paused
        return {"ok": True, "paused": paused, "contract": PILOT_CONTRACT}

    def status(self) -> Dict[str, Any]:
        with self._lock:
            age = (time.time() - self._last_heartbeat) if self._last_heartbeat > 0 else None
            connected = age is not None and age <= 30.0
            return {
                "ok": True,
                "contract": PILOT_CONTRACT,
                "connected": connected,
                "last_heartbeat_age_sec": round(age, 2) if age is not None else None,
                "paused": self._paused,
                "extension_info": dict(self._extension_info),
                "recent_audit_count": len(self._recent_audit),
                "mouton": self.mouton.snapshot(),
                "constitutional": {
                    "loopback_only": True,
                    "cloud_tokens_used": 0,
                    "anti_captcha_enforced": True,
                    "auth_field_abstention_enforced": True,
                    "kloster_tau": DEFAULT_TAU,
                    "sentience_claimed": False,
                    "zoe_clone_claimed": False,
                    "clinical_action_authorized": False,
                },
            }

    def enqueue_and_wait(
        self,
        action: str,
        params: Dict[str, Any] | None = None,
        timeout: float = 20.0,
    ) -> Dict[str, Any]:
        clean_params = dict(params or {})
        with self._lock:
            if self._paused:
                res = {
                    "ok": False,
                    "verdict": "ABSTAIN_PAUSED",
                    "error": "Zoe Browser Pilot is paused by user emergency stop.",
                }
                self._log_audit(action, {"url": clean_params.get("url")}, "ABSTAIN_PAUSED")
                return res

        safety = check_action_safety(action, clean_params)
        if not safety["allowed"]:
            self._log_audit(action, {"reason": safety["reason"]}, safety["verdict"])
            return {
                "ok": False,
                "verdict": safety["verdict"],
                "error": safety["reason"],
            }

        cmd = _PendingCommand(command_id=uuid.uuid4().hex[:16], action=action, params=clean_params)
        with self._lock:
            self._pending[cmd.command_id] = cmd
        self._queue.put(cmd)

        if not cmd.event.wait(timeout=timeout):
            with self._lock:
                self._pending.pop(cmd.command_id, None)
                m_out = self.mouton.record_outcome(action=action, ok=False, verdict="TIMEOUT_NO_EXTENSION")
            self._log_audit(action, {"timeout": timeout, "martingale_value": m_out["martingale_value"]}, "TIMEOUT_NO_EXTENSION")
            return {
                "ok": False,
                "verdict": "TIMEOUT_NO_EXTENSION",
                "mouton": m_out,
                "error": "Brave extension did not respond in time. Load the Zoe Browser Pilot extension in brave://extensions.",
            }

        result = dict(cmd.result or {"ok": False, "error": "Empty extension response"})
        if action == "snapshot" and result.get("ok"):
            screen = screen_page_snapshot(result)
            result["safety"] = screen
            if screen["human_required"]:
                result["verdict"] = "ABSTAIN_HUMAN_REQUIRED"
        verdict = str(result.get("verdict") or ("OK" if result.get("ok") else "ERROR"))
        dom_sig = hashlib.sha256(
            f"{result.get('url', '')}|{result.get('title', '')}|{len(str(result.get('text_preview', '')))}".encode("utf-8")
        ).hexdigest()[:16] if result.get("url") else ""
        with self._lock:
            m_out = self.mouton.record_outcome(
                action=action,
                ok=bool(result.get("ok")),
                dom_sig=dom_sig,
                verdict=verdict,
            )
        result["mouton"] = m_out
        self._log_audit(
            action,
            {"url": result.get("url") or clean_params.get("url"), "martingale_value": m_out["martingale_value"]},
            verdict,
        )
        return result

    def poll_next(self, wait_sec: float = 12.0) -> Optional[Dict[str, Any]]:
        with self._lock:
            self._last_heartbeat = time.time()
            if self._paused:
                return None
        try:
            cmd = self._queue.get(timeout=max(0.1, min(wait_sec, 25.0)))
        except queue.Empty:
            return None
        return {
            "command_id": cmd.command_id,
            "action": cmd.action,
            "params": cmd.params,
        }

    def complete_command(self, command_id: str, result: Dict[str, Any]) -> bool:
        with self._lock:
            cmd = self._pending.pop(command_id, None)
        if cmd is None:
            return False
        cmd.result = result
        cmd.event.set()
        return True

    def push_gem_event(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Store a Brave-pushed capture/taint/repeater event for GEM polling (loopback-only)."""
        mode = str(payload.get("mode") or "capture").strip().lower()
        if mode not in ("capture", "taint", "repeater", "claims"):
            mode = "capture"
        url = str(payload.get("url") or "").strip()
        ok_url, detail = validate_navigation_url(url)
        if not ok_url:
            return {"ok": False, "verdict": "REJECT_BLOCKED_URL", "error": detail}
        screen = screen_page_snapshot(payload)
        # Never forward raw secret/password fields into GEM inbox
        clean_item: Dict[str, Any] = {
            "ts": round(time.time(), 3),
            "mode": mode,
            "tab_id": payload.get("tab_id"),
            "url": url,
            "title": str(payload.get("title") or "")[:300],
            "selection": str(payload.get("selection") or "")[:4000],
            "text_preview": str(payload.get("text_preview") or "")[:12000],
            "hidden_text": str(payload.get("hidden_text") or "")[:8000],
            "hidden_node_count": int(payload.get("hidden_node_count") or 0),
            "safety": screen,
        }
        with self._lock:
            self._gem_seq += 1
            clean_item["gem_seq"] = self._gem_seq
            self._gem_inbox.append(clean_item)
        self._log_audit(f"gem_push:{mode}", {"url": url, "gem_seq": clean_item["gem_seq"]}, screen["verdict"])
        return {"ok": True, "event": clean_item}

    def poll_gem_events(self, *, after_seq: int = 0) -> Dict[str, Any]:
        """Return Brave-pushed GEM events strictly newer than `after_seq`."""
        with self._lock:
            items = [dict(ev) for ev in self._gem_inbox if int(ev.get("gem_seq", 0)) > int(after_seq)]
            latest = self._gem_seq
        return {"ok": True, "latest_seq": latest, "events": items}

    def _log_audit(self, action: str, meta: Dict[str, Any], verdict: str) -> None:
        entry = {
            "ts": round(time.time(), 3),
            "action": action,
            "verdict": verdict,
            "meta": {k: v for k, v in meta.items() if k not in ("value", "text", "password", "token", "file_base64")},
        }
        self._recent_audit.append(entry)
        try:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, sort_keys=True) + "\n")
        except OSError:
            pass


def create_pilot_server(
    *,
    host: str = DEFAULT_PILOT_HOST,
    port: int = DEFAULT_PILOT_PORT,
    token: str | None = None,
    audit_path: Path | None = None,
) -> Tuple[ThreadingHTTPServer, BrowserPilotState]:
    """Create a loopback-only authenticated HTTP relay server for the Brave MV3 extension."""
    if host not in LOOPBACK_HOSTS:
        raise ValueError(f"Browser Pilot must bind strictly to loopback, got {host!r}")
    tok = token or ensure_pilot_token()
    state = BrowserPilotState(token=tok, audit_path=audit_path)

    class PilotHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _check_security(self) -> bool:
            raw_host = (self.headers.get("Host") or "").strip()
            host_name = urlparse(f"http://{raw_host}").hostname if raw_host else "127.0.0.1"
            if (host_name or "").lower() not in LOOPBACK_HOSTS:
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Forbidden: non-loopback Host"})
                return False
            supplied = (self.headers.get("X-Zoe-Pilot-Token") or "").strip()
            if not supplied or not hmac.compare_digest(supplied, state.token):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "Unauthorized: invalid pilot token"})
                return False
            return True

        def _read_json(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            if length > 16 * 1024 * 1024:
                raise ValueError("Payload too large")
            raw = self.rfile.read(length)
            obj = json.loads(raw.decode("utf-8"))
            if not isinstance(obj, dict):
                raise ValueError("JSON object required")
            return obj

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/pilot/health":
                self._send_json(HTTPStatus.OK, {"ok": True, "contract": PILOT_CONTRACT, "loopback_only": True})
                return
            if not self._check_security():
                return
            if parsed.path == "/api/pilot/status":
                self._send_json(HTTPStatus.OK, state.status())
                return
            if parsed.path == "/api/pilot/mouton-telemetry":
                self._send_json(HTTPStatus.OK, {"ok": True, "contract": PILOT_CONTRACT, "mouton": state.mouton.snapshot()})
                return
            if parsed.path == "/api/pilot/poll":
                cmd = state.poll_next(wait_sec=10.0)
                self._send_json(HTTPStatus.OK, {"ok": True, "command": cmd, "paused": state.status()["paused"]})
                return
            if parsed.path == "/api/pilot/gem-events":
                from urllib.parse import parse_qs
                qs = parse_qs(parsed.query)
                try:
                    after_seq = int((qs.get("after") or ["0"])[0])
                except ValueError:
                    after_seq = 0
                self._send_json(HTTPStatus.OK, state.poll_gem_events(after_seq=after_seq))
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Unknown route: {parsed.path}"})

        def do_POST(self) -> None:
            if not self._check_security():
                return
            parsed = urlparse(self.path)
            try:
                body = self._read_json()
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return

            if parsed.path == "/api/pilot/heartbeat":
                self._send_json(HTTPStatus.OK, state.record_heartbeat(body))
                return
            if parsed.path == "/api/pilot/result":
                cid = str(body.get("command_id") or "")
                res = body.get("result")
                if not cid or not isinstance(res, dict):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "command_id and result dict required"})
                    return
                matched = state.complete_command(cid, res)
                self._send_json(HTTPStatus.OK, {"ok": matched})
                return
            if parsed.path == "/api/pilot/command":
                action = str(body.get("action") or "")
                params = body.get("params") if isinstance(body.get("params"), dict) else {}
                timeout = float(body.get("timeout", 20.0))
                res = state.enqueue_and_wait(action, params, timeout=max(1.0, min(timeout, 60.0)))
                self._send_json(HTTPStatus.OK, res)
                return
            if parsed.path == "/api/pilot/pause":
                self._send_json(HTTPStatus.OK, state.set_paused(True))
                return
            if parsed.path == "/api/pilot/resume":
                self._send_json(HTTPStatus.OK, state.set_paused(False))
                return
            if parsed.path == "/api/pilot/gem-push":
                res = state.push_gem_event(body)
                code = HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST
                self._send_json(code, res)
                return
            if parsed.path == "/api/pilot/pace-note":
                action = str(body.get("action") or "")
                params = body.get("params") if isinstance(body.get("params"), dict) else {}
                snap = body.get("snapshot") if isinstance(body.get("snapshot"), dict) else None
                cands = body.get("candidates") if isinstance(body.get("candidates"), list) else None
                res = state.mouton.evaluate_pace_note(action, params, snapshot=snap, candidates=cands)
                self._send_json(HTTPStatus.OK, res)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Unknown route: {parsed.path}"})

    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer((host, port), PilotHandler)
    return server, state


def install_brave_extension(
    *,
    source_dir: Path | None = None,
    dest_dir: Path | None = None,
    config_dir: Path | None = None,
    port: int = DEFAULT_PILOT_PORT,
) -> Dict[str, Any]:
    """Install the unpacked MV3 Brave extension outside git with a fresh loopback bearer token."""
    src = source_dir or (Path(__file__).resolve().parents[1] / "browser_extension")
    dst = dest_dir or (default_data_dir() / "extension")
    if not src.is_dir():
        raise FileNotFoundError(f"Extension source directory not found: {src}")

    token = ensure_pilot_token(config_dir=config_dir)
    dst.mkdir(parents=True, exist_ok=True)
    copied: List[str] = []
    for name in ("manifest.json", "background.js", "popup.html", "popup.js", "README.txt"):
        sfile = src / name
        if sfile.is_file():
            shutil.copy2(sfile, dst / name)
            copied.append(name)

    cfg_path = dst / "local_config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "relay_url": f"http://127.0.0.1:{port}",
                "token": token,
                "kloster_tau": DEFAULT_TAU,
                "contract": PILOT_CONTRACT,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(cfg_path, 0o600)
    except OSError:
        pass
    return {
        "ok": True,
        "extension_dir": str(dst),
        "copied_files": copied,
        "relay_url": f"http://127.0.0.1:{port}",
        "load_instructions": f"Open brave://extensions -> enable Developer mode -> Load unpacked -> select {dst}",
    }


def pilot_client_request(
    path: str,
    *,
    method: str = "GET",
    payload: Dict[str, Any] | None = None,
    port: int = DEFAULT_PILOT_PORT,
    token: str | None = None,
    timeout: float = 25.0,
) -> Dict[str, Any]:
    """Send an authenticated loopback JSON request to the running Zoe Browser Pilot relay."""
    tok = token or ensure_pilot_token()
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"X-Zoe-Pilot-Token": tok}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urlrequest.Request(url, data=data, headers=headers, method=method)
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urlerror.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            return json.loads(body)
        except ValueError:
            return {"ok": False, "error": f"HTTP {exc.code}: {body}"}
    except Exception as exc:
        return {"ok": False, "error": f"Relay unreachable on 127.0.0.1:{port}: {exc}"}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zoe Native Browser Pilot CLI (Zero Playwright, Zero Node.js)")
    parser.add_argument("--port", type=int, default=DEFAULT_PILOT_PORT)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="Run the loopback Brave Extension relay daemon")
    sub.add_parser("install-extension", help="Install unpacked Brave MV3 extension outside git")
    sub.add_parser("status", help="Inspect live Browser Pilot and Brave extension health")
    sub.add_parser("tabs", help="List open Brave tabs")
    sub.add_parser("snapshot", help="Capture safety-screened DOM snapshot of active tab")
    sub.add_parser("screenshot", help="Capture active Brave tab PNG")
    sub.add_parser("pause", help="Emergency-stop pause Zoe Browser Pilot")
    sub.add_parser("resume", help="Resume Zoe Browser Pilot")

    p_nav = sub.add_parser("navigate", help="Navigate active tab to an http(s) URL")
    p_nav.add_argument("url")
    p_open = sub.add_parser("open-tab", help="Open a new Brave tab at an http(s) URL")
    p_open.add_argument("url")
    p_act = sub.add_parser("activate-tab", help="Activate a Brave tab by numeric tab ID")
    p_act.add_argument("tab_id", type=int)
    p_click = sub.add_parser("click", help="Click an element by zoe_ref, text, or selector")
    p_click.add_argument("--ref", dest="zoe_ref", default=None)
    p_click.add_argument("--text", default=None)
    p_click.add_argument("--selector", default=None)
    p_fill = sub.add_parser("fill", help="Fill a non-password input by zoe_ref, label, or selector")
    p_fill.add_argument("--ref", dest="zoe_ref", default=None)
    p_fill.add_argument("--label", default=None)
    p_fill.add_argument("--selector", default=None)
    p_fill.add_argument("--value", required=True)
    p_up = sub.add_parser("upload-file", help="Attach a local non-secret file to a file input or dropzone")
    p_up.add_argument("--ref", dest="zoe_ref", default=None)
    p_up.add_argument("--selector", default=None)
    p_up.add_argument("--tab-id", dest="tab_id", type=int, default=None)
    p_up.add_argument("--file", dest="file_path", required=True)

    args = parser.parse_args(argv)
    if args.cmd == "serve":
        srv, _ = create_pilot_server(port=args.port)
        print(f"Zoe Browser Pilot relay listening on http://127.0.0.1:{args.port} (loopback only)", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
        return 0
    if args.cmd == "install-extension":
        print(json.dumps(install_brave_extension(port=args.port), indent=2))
        return 0
    if args.cmd == "status":
        print(json.dumps(pilot_client_request("/api/pilot/status", port=args.port), indent=2))
        return 0
    if args.cmd in ("pause", "resume"):
        print(json.dumps(pilot_client_request(f"/api/pilot/{args.cmd}", method="POST", payload={}, port=args.port), indent=2))
        return 0

    action_map: Dict[str, Tuple[str, Dict[str, Any]]] = {
        "tabs": ("tabs", {}),
        "snapshot": ("snapshot", {}),
        "screenshot": ("screenshot", {}),
        "navigate": ("navigate", {"url": getattr(args, "url", "")}),
        "open-tab": ("open_tab", {"url": getattr(args, "url", "")}),
        "activate-tab": ("activate_tab", {"tab_id": getattr(args, "tab_id", 0)}),
        "click": (
            "click",
            {k: v for k, v in (("zoe_ref", getattr(args, "zoe_ref", None)), ("text", getattr(args, "text", None)), ("selector", getattr(args, "selector", None))) if v},
        ),
        "fill": (
            "fill",
            {k: v for k, v in (("zoe_ref", getattr(args, "zoe_ref", None)), ("label", getattr(args, "label", None)), ("selector", getattr(args, "selector", None)), ("value", getattr(args, "value", ""))) if v is not None},
        ),
    }
    if args.cmd == "upload-file":
        import mimetypes
        fpath = Path(args.file_path).expanduser().resolve()
        if not fpath.is_file():
            print(json.dumps({"ok": False, "error": f"File not found: {fpath}"}), indent=2)
            return 1
        if _FORBIDDEN_UPLOAD_NAME_RE.search(str(fpath)):
            print(json.dumps({"ok": False, "verdict": "REJECT_FORBIDDEN_FILE", "error": f"Refused sensitive file path: {fpath.name}"}), indent=2)
            return 1
        raw_bytes = fpath.read_bytes()
        if len(raw_bytes) > 10 * 1024 * 1024:
            print(json.dumps({"ok": False, "error": f"File exceeds 10 MiB limit: {len(raw_bytes)} bytes"}), indent=2)
            return 1
        mime, _ = mimetypes.guess_type(fpath.name)
        up_params: Dict[str, Any] = {
            "filename": fpath.name,
            "mime_type": mime or "application/octet-stream",
            "file_base64": base64.b64encode(raw_bytes).decode("ascii"),
        }
        if args.zoe_ref:
            up_params["zoe_ref"] = args.zoe_ref
        if args.selector:
            up_params["selector"] = args.selector
        if args.tab_id:
            up_params["tab_id"] = args.tab_id
        res = pilot_client_request("/api/pilot/command", method="POST", payload={"action": "upload_file", "params": up_params}, port=args.port)
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1
    act, params = action_map[args.cmd]
    res = pilot_client_request("/api/pilot/command", method="POST", payload={"action": act, "params": params}, port=args.port)
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


__all__ = [
    "ALLOWED_ACTIONS",
    "ALLOWED_URL_SCHEMES",
    "BrowserPilotState",
    "DEFAULT_PILOT_HOST",
    "DEFAULT_PILOT_PORT",
    "DEFAULT_TAU",
    "MoutonPilotController",
    "PILOT_CONTRACT",
    "PurePythonCDPClient",
    "check_action_safety",
    "create_pilot_server",
    "detect_captcha_signals",
    "ensure_pilot_token",
    "install_brave_extension",
    "is_sensitive_auth_target",
    "kloster_disambiguate_candidates",
    "main",
    "pilot_client_request",
    "screen_page_snapshot",
    "validate_navigation_url",
]


if __name__ == "__main__":
    raise SystemExit(main())
