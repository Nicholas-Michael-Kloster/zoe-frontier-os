ZOE NATIVE BROWSER PILOT -- BRAVE MANIFEST V3 EXTENSION
=======================================================

Zero Playwright. Zero Node.js. Zero cloud tokens. Loopback-only (127.0.0.1:8781).

INSTALL ONCE IN BRAVE BROWSER (NO RESTART NEEDED)
-------------------------------------------------
1. Run:  zoe-browser install-extension
   (Copies this extension to ~/.local/share/zoe-browser-pilot/extension and writes a
    per-install 0600 loopback bearer token outside git.)
2. Open: brave://extensions  ->  toggle "Developer mode" ON (top right).
3. Click "Load unpacked"  ->  select: ~/.local/share/zoe-browser-pilot/extension

CONSTITUTIONAL & SAFETY GUARDRAILS
----------------------------------
- Loopback-only HTTP relay (127.0.0.1:8781) with 256-bit per-install bearer token.
- Hard Anti-CAPTCHA & Password/OTP Abstention: Zoe never clicks, solves, waits out,
  or bypasses CAPTCHAs or fills password/2FA fields; she abstains for human action.
- Kloster A_tau(p) Disambiguation (tau = 0.08): abstains when >1 target element matches.
- v1.2.0 Trusted Clicks: uses chrome.debugger Input.dispatchMouseEvent for role="menuitem"
  or trusted=true actions and filters opacity:0 ghost elements from DOM snapshots.
- One-click Emergency-Stop / Pause toggle in the Brave toolbar popup (Ruby=Live, Teal=Paused).
