"""Unit, adversarial safety, and loopback relay tests for Zoe Native Browser Pilot (M16)."""

from __future__ import annotations

import json
from pathlib import Path
import threading
import time
from typing import Any, Dict
from urllib import error as urlerror, request as urlrequest

import pytest

from zoe_frontier_os.desktop.browser_pilot import (
    PILOT_CONTRACT,
    PurePythonCDPClient,
    check_action_safety,
    create_pilot_server,
    detect_captcha_signals,
    ensure_pilot_token,
    install_brave_extension,
    is_sensitive_auth_target,
    kloster_disambiguate_candidates,
    pilot_client_request,
    screen_page_snapshot,
    validate_navigation_url,
)


def test_url_scheme_firewall_blocks_dangerous_schemes() -> None:
    assert validate_navigation_url("https://account.squarespace.com/domains")[0] is True
    assert validate_navigation_url("http://127.0.0.1:8780/")[0] is True
    for bad in (
        "",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "chrome://settings",
        "brave://extensions",
        "data:text/html,<h1>x</h1>",
        "https://",
    ):
        ok, _ = validate_navigation_url(bad)
        assert ok is False, f"Should have blocked URL: {bad!r}"


def test_anti_captcha_and_auth_field_abstention_firewall() -> None:
    for sample in (
        "Please complete the reCAPTCHA challenge",
        "https://challenges.cloudflare.com/turnstile/v0/api.js",
        "h-captcha widget verify you are human",
        "Checking your browser before accessing",
        "altcha proof of work",
    ):
        assert detect_captcha_signals(sample), f"Missed CAPTCHA signal: {sample!r}"

    assert is_sensitive_auth_target({"input_type": "password"}) is True
    assert is_sensitive_auth_target({"autocomplete": "one-time-code"}) is True
    assert is_sensitive_auth_target({"label": "Enter 2FA verification code"}) is True
    assert is_sensitive_auth_target({"label": "TXT Hostname", "input_type": "text"}) is False

    res_pw = check_action_safety("fill", {"label": "Password", "value": "x"})
    assert res_pw["allowed"] is False
    assert res_pw["verdict"] == "ABSTAIN_HUMAN_REQUIRED"

    res_cap = check_action_safety("click", {"text": "I'm not a robot reCAPTCHA"})
    assert res_cap["allowed"] is False
    assert res_cap["verdict"] == "ABSTAIN_HUMAN_REQUIRED"

    res_ok = check_action_safety("fill", {"label": "Host", "value": "_github-pages-challenge-test"})
    assert res_ok["allowed"] is True
    assert res_ok["verdict"] == "PROCEED"


def test_kloster_a_tau_action_disambiguation() -> None:
    # Single clear match -> A_tau == 1 -> PROCEED
    single = kloster_disambiguate_candidates([{"zoe_ref": "z1", "score": 1.0}], tau=0.08)
    assert single["verdict"] == "PROCEED"
    assert single["a_tau"] == 1
    assert single["selected"]["zoe_ref"] == "z1"

    # Two competing Save buttons -> A_tau == 2 -> ABSTAIN_AMBIGUOUS
    ambig = kloster_disambiguate_candidates(
        [
            {"zoe_ref": "z4", "text": "Save", "score": 1.0},
            {"zoe_ref": "z9", "text": "Save", "score": 0.95},
        ],
        tau=0.08,
    )
    assert ambig["verdict"] == "ABSTAIN_AMBIGUOUS"
    assert ambig["a_tau"] == 2
    assert ambig["selected"] is None

    # Empty candidates -> ABSTAIN_NO_MATCH
    empty = kloster_disambiguate_candidates([], tau=0.08)
    assert empty["verdict"] == "ABSTAIN_NO_MATCH"
    assert empty["a_tau"] == 0


def test_screen_page_snapshot_flags_captcha_human_required() -> None:
    clean = screen_page_snapshot(
        {"title": "DNS Settings", "url": "https://account.squarespace.com/domains", "text_preview": "Custom Records"}
    )
    assert clean["verdict"] == "CLEAR"
    assert clean["human_required"] is False

    gated = screen_page_snapshot(
        {
            "title": "Just a moment...",
            "url": "https://example.com",
            "iframe_srcs": ["https://challenges.cloudflare.com/turnstile/v0/"],
            "text_preview": "Verify you are human",
        }
    )
    assert gated["verdict"] == "ABSTAIN_HUMAN_REQUIRED"
    assert gated["human_required"] is True
    assert gated["captcha_detected"] is True


def test_pure_python_cdp_rfc6455_frame_roundtrip() -> None:
    payload = b'{"id":1,"method":"Runtime.evaluate"}'
    frame = PurePythonCDPClient.encode_ws_client_frame(payload, mask_key=b"\x12\x34\x56\x78")
    opcode, decoded, consumed = PurePythonCDPClient.decode_ws_server_frame(frame)
    assert opcode == 0x1
    assert decoded == payload
    assert consumed == len(frame)


def test_install_brave_extension_isolates_token_outside_repo(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "cfg"
    ext_dir = tmp_path / "ext"
    res = install_brave_extension(dest_dir=ext_dir, config_dir=cfg_dir, port=8781)
    assert res["ok"] is True
    assert (ext_dir / "manifest.json").is_file()
    assert (ext_dir / "background.js").is_file()
    assert (ext_dir / "local_config.json").is_file()
    local_cfg = json.loads((ext_dir / "local_config.json").read_text(encoding="utf-8"))
    assert local_cfg["relay_url"] == "http://127.0.0.1:8781"
    assert len(local_cfg["token"]) == 64

    # Source tree inside git repo must NEVER contain local_config.json or any .md files
    repo_ext = Path(__file__).resolve().parents[1] / "browser_extension"
    assert not (repo_ext / "local_config.json").exists()
    assert list(repo_ext.glob("*.md")) == []


def test_live_loopback_relay_security_killswitch_and_extension_roundtrip(tmp_path: Path) -> None:
    token = ensure_pilot_token(config_dir=tmp_path / "cfg")
    audit_path = tmp_path / "audit.jsonl"
    srv, _state = create_pilot_server(host="127.0.0.1", port=0, token=token, audit_path=audit_path)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    try:
        # 1. Missing/bad bearer token must return HTTP 401
        with pytest.raises(urlerror.HTTPError) as exc_info:
            urlrequest.urlopen(f"http://127.0.0.1:{port}/api/pilot/status", timeout=3)
        assert exc_info.value.code == 401

        # 2. Valid bearer token returns live status with constitutional flags
        st = pilot_client_request("/api/pilot/status", port=port, token=token)
        assert st["ok"] is True
        assert st["contract"] == PILOT_CONTRACT
        assert st["constitutional"]["anti_captcha_enforced"] is True
        assert st["constitutional"]["cloud_tokens_used"] == 0

        # 3. Simulated Brave MV3 worker long-polls and fulfills a snapshot command
        worker_done = threading.Event()

        def mock_brave_extension() -> None:
            polled = pilot_client_request("/api/pilot/poll", port=port, token=token, timeout=5)
            cmd = polled.get("command")
            if cmd:
                pilot_client_request(
                    "/api/pilot/result",
                    method="POST",
                    payload={
                        "command_id": cmd["command_id"],
                        "result": {
                            "ok": True,
                            "url": "https://account.squarespace.com/domains",
                            "title": "Domains - Squarespace",
                            "text_preview": "nuclide-research.com DNS Settings",
                            "captcha_detected": False,
                            "password_field_detected": False,
                            "elements": [{"zoe_ref": "z1", "tag": "button", "text": "Add record"}],
                        },
                    },
                    port=port,
                    token=token,
                )
            worker_done.set()

        wt = threading.Thread(target=mock_brave_extension, daemon=True)
        wt.start()
        time.sleep(0.1)

        snap = pilot_client_request(
            "/api/pilot/command",
            method="POST",
            payload={"action": "snapshot", "params": {}},
            port=port,
            token=token,
            timeout=6,
        )
        worker_done.wait(timeout=4)
        assert snap["ok"] is True
        assert snap["safety"]["verdict"] == "CLEAR"
        assert snap["elements"][0]["zoe_ref"] == "z1"

        # 4. Emergency-stop Pause blocks commands cleanly
        p_res = pilot_client_request("/api/pilot/pause", method="POST", payload={}, port=port, token=token)
        assert p_res["paused"] is True
        blocked = pilot_client_request(
            "/api/pilot/command",
            method="POST",
            payload={"action": "tabs", "params": {}},
            port=port,
            token=token,
        )
        assert blocked["ok"] is False
        assert blocked["verdict"] == "ABSTAIN_PAUSED"

        # 5. Resume restores normal pre-flight screening (and still blocks password fills)
        r_res = pilot_client_request("/api/pilot/resume", method="POST", payload={}, port=port, token=token)
        assert r_res["paused"] is False
        pw_blocked = pilot_client_request(
            "/api/pilot/command",
            method="POST",
            payload={"action": "fill", "params": {"label": "Password", "value": "never-logged"}},
            port=port,
            token=token,
        )
        assert pw_blocked["ok"] is False
        assert pw_blocked["verdict"] == "ABSTAIN_HUMAN_REQUIRED"

        # Verify audit log exists and NEVER contains the filled value
        audit_text = audit_path.read_text(encoding="utf-8")
        assert "ABSTAIN_HUMAN_REQUIRED" in audit_text
        assert "never-logged" not in audit_text
    finally:
        srv.shutdown()
        srv.server_close()
