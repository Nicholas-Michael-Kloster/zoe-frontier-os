// Zoe Native Browser Pilot -- Manifest V3 Brave Service Worker
// Loopback-only relay to http://127.0.0.1:8781 with hard Anti-CAPTCHA & password refusal.

const KEEPALIVE_ALARM = "zoe_pilot_keepalive";
let configCache = null;
let pollingActive = false;

async function loadConfig() {
  if (configCache) return configCache;
  try {
    const url = chrome.runtime.getURL("local_config.json");
    const resp = await fetch(url);
    configCache = await resp.json();
    return configCache;
  } catch (err) {
    return null;
  }
}

async function setBadge(state) {
  if (state === "live") {
    await chrome.action.setBadgeText({ text: "ZOE" });
    await chrome.action.setBadgeBackgroundColor({ color: "#9B1136" }); // Deep Crimson Ruby
  } else if (state === "paused") {
    await chrome.action.setBadgeText({ text: "OFF" });
    await chrome.action.setBadgeBackgroundColor({ color: "#0B5D6B" }); // Deep Ocean Teal
  } else {
    await chrome.action.setBadgeText({ text: "..." });
    await chrome.action.setBadgeBackgroundColor({ color: "#4B5563" });
  }
}

async function getActiveTab() {
  const tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (tabs && tabs.length > 0) return tabs[0];
  const anyTabs = await chrome.tabs.query({ active: true });
  return anyTabs[0] || null;
}

// Injected page function: read-only DOM snapshot + Kloster element indexing + Anti-CAPTCHA scan
function injectedSnapshot() {
  const captchaRe = /recaptcha|hcaptcha|cf-turnstile|turnstile|altcha|verify you are human|i'm not a robot|checking your browser/i;
  const iframeSrcs = Array.from(document.querySelectorAll("iframe")).map((f) => f.src || f.title || "");
  const bodyText = (document.body ? document.body.innerText : "").replace(/\s+/g, " ").trim();
  const hasPassword = Boolean(document.querySelector('input[type="password"], input[autocomplete*="password"], input[autocomplete="one-time-code"]'));
  const captchaDetected =
    Boolean(document.querySelector(".g-recaptcha, .h-captcha, .cf-turnstile, [data-sitekey]")) ||
    iframeSrcs.some((s) => captchaRe.test(s)) ||
    captchaRe.test(bodyText.slice(0, 4000));

  for (const old of document.querySelectorAll("[data-zoe-ref]")) {
    old.removeAttribute("data-zoe-ref");
  }
  const selector = 'a, button, input, textarea, select, [role="button"], [role="link"], [role="textbox"], [role="combobox"], [role="tab"], [role="menuitem"], [role="option"]';
  const nodes = Array.from(document.querySelectorAll(selector));
  const elements = [];
  let idx = 0;
  for (const el of nodes) {
    const rect = el.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) continue;
    const style = window.getComputedStyle(el);
    if (style.visibility === "hidden" || style.display === "none" || parseFloat(style.opacity || "1") < 0.05) continue;
    const tag = el.tagName.toLowerCase();
    const inputType = (el.getAttribute("type") || "").toLowerCase();
    const ac = (el.getAttribute("autocomplete") || "").toLowerCase();
    const isSecret = inputType === "password" || ac.includes("password") || ac.includes("one-time-code");
    const ref = `z${++idx}`;
    el.setAttribute("data-zoe-ref", ref);
    let labelText = el.getAttribute("aria-label") || el.getAttribute("placeholder") || "";
    if (!labelText && el.id) {
      const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (lbl) labelText = (lbl.innerText || "").trim();
    }
    const text = (el.innerText || el.value || "").replace(/\s+/g, " ").trim().slice(0, 120);
    const selectedFiles = (tag === "input" && inputType === "file" && el.files)
      ? Array.from(el.files).map((f) => `${f.name} (${f.size}B)`)
      : undefined;
    const item = {
      zoe_ref: ref,
      tag,
      role: el.getAttribute("role") || "",
      input_type: inputType,
      name: el.getAttribute("name") || "",
      label: labelText.slice(0, 120),
      text: isSecret ? "[REDACTED_SECRET_FIELD]" : text,
      sensitive_auth: isSecret,
      x: Math.round(rect.left + rect.width / 2),
      y: Math.round(rect.top + rect.height / 2),
    };
    if (selectedFiles && selectedFiles.length > 0) item.selected_files = selectedFiles;
    elements.push(item);
    if (elements.length >= 320) break;
  }

  const dialogs = Array.from(document.querySelectorAll('[role="dialog"], [aria-modal="true"]')).filter((d) => {
    const r = d.getBoundingClientRect ? d.getBoundingClientRect() : { width: 0, height: 0 };
    return r.width > 40 && r.height > 40;
  });
  const dialogText = dialogs.map((d) => (d.innerText || "").replace(/\s+/g, " ").trim()).filter(Boolean).join(" ").slice(0, 12000);
  const previewText = dialogText ? `[DIALOG] ${dialogText}\n[PAGE] ${bodyText.slice(0, 4000)}` : bodyText.slice(0, 12000);

  let selectionText = "";
  try {
    if (typeof window !== "undefined" && typeof window.getSelection === "function") {
      selectionText = String(window.getSelection() || "").trim().slice(0, 4000);
    }
  } catch (_selErr) {}

  const hiddenParts = [];
  let hiddenNodeCount = 0;
  try {
    const allNodes = Array.from(document.querySelectorAll("*"));
    const limit = Math.min(allNodes.length, 2500);
    for (let i = 0; i < limit; i++) {
      const el = allNodes[i];
      const tag = (el.tagName || "").toLowerCase();
      if (tag === "script" || tag === "style" || tag === "noscript" || tag === "template") continue;
      const st = typeof window !== "undefined" && typeof window.getComputedStyle === "function" ? window.getComputedStyle(el) : {};
      const isHidden =
        st.display === "none" ||
        st.visibility === "hidden" ||
        parseFloat(st.opacity || "1") < 0.05 ||
        parseFloat(st.fontSize || "12") < 1.5 ||
        (typeof el.getAttribute === "function" && el.getAttribute("aria-hidden") === "true");
      if (isHidden) {
        const txt = String(el.textContent || el.innerText || "").replace(/\s+/g, " ").trim();
        if (txt.length >= 12 && txt.length <= 2000) {
          hiddenNodeCount++;
          hiddenParts.push(txt);
        }
      }
    }
    if (typeof document.createTreeWalker === "function" && typeof NodeFilter !== "undefined" && document.body) {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_COMMENT);
      let cnode;
      let commentBudget = 200;
      while ((cnode = walker.nextNode()) && commentBudget-- > 0) {
        const ctxt = String(cnode.nodeValue || "").replace(/\s+/g, " ").trim();
        if (ctxt.length >= 12 && ctxt.length <= 2000) {
          hiddenNodeCount++;
          hiddenParts.push(ctxt);
        }
      }
    }
  } catch (_hidErr) {}

  return {
    ok: true,
    url: location.href,
    title: document.title,
    captcha_detected: captchaDetected,
    password_field_detected: hasPassword,
    iframe_srcs: iframeSrcs.slice(0, 20),
    dialog_text: dialogText,
    selection: selectionText,
    hidden_text: hiddenParts.join("\n").slice(0, 8000),
    hidden_node_count: hiddenNodeCount,
    text_preview: previewText,
    elements,
  };
}

// Injected page action: click / fill / select / scroll with client-side anti-CAPTCHA + password wall + Kloster A_tau(p)
function injectedDomAction(action, params, tau) {
  const captchaRe = /recaptcha|hcaptcha|cf-turnstile|turnstile|altcha|verify you are human|i'm not a robot/i;
  const authRe = /\b(password|passcode|passphrase|otp|totp|hotp|2fa|mfa|one[-_\s]?time[-_\s]?code|authenticator|secret\s*key|security\s*code|verification\s*code)\b/i;

  function isForbiddenEl(el) {
    if (!el) return true;
    const inputType = (el.getAttribute("type") || "").toLowerCase();
    const ac = (el.getAttribute("autocomplete") || "").toLowerCase();
    const meta = [
      el.getAttribute("name"),
      el.getAttribute("id"),
      el.getAttribute("aria-label"),
      el.getAttribute("placeholder"),
      el.className,
      el.innerText,
    ].join(" ");
    return (
      inputType === "password" ||
      ac.includes("password") ||
      ac.includes("one-time-code") ||
      captchaRe.test(meta) ||
      authRe.test(meta)
    );
  }

  if (action === "scroll") {
    const dy = Number(params.delta_y || 500);
    window.scrollBy({ top: dy, behavior: "smooth" });
    return { ok: true, url: location.href, scroll_y: window.scrollY };
  }

  if (action === "press_key") {
    const key = String(params.key || "Enter");
    const active = document.activeElement || document.body;
    if (isForbiddenEl(active)) {
      return { ok: false, verdict: "ABSTAIN_HUMAN_REQUIRED", error: "Active element is a protected auth/CAPTCHA control." };
    }
    const keyCodes = { Enter: 13, Escape: 27, " ": 32, ArrowUp: 38, ArrowDown: 40, Tab: 9 };
    const domCodes = { Enter: "Enter", Escape: "Escape", " ": "Space", ArrowUp: "ArrowUp", ArrowDown: "ArrowDown", Tab: "Tab" };
    const codeNum = keyCodes[key] || 0;
    const kInit = { key, code: domCodes[key] || key, keyCode: codeNum, which: codeNum, bubbles: true, cancelable: true };
    active.dispatchEvent(new KeyboardEvent("keydown", kInit));
    active.dispatchEvent(new KeyboardEvent("keypress", kInit));
    active.dispatchEvent(new KeyboardEvent("keyup", kInit));
    return { ok: true, url: location.href, key };
  }

  // Resolve target candidates
  let matches = [];
  if (params.zoe_ref) {
    const direct = document.querySelector(`[data-zoe-ref="${CSS.escape(String(params.zoe_ref))}"]`);
    if (direct) matches = [{ el: direct, score: 1.0 }];
  } else if (params.selector) {
    const found = Array.from(document.querySelectorAll(String(params.selector)));
    matches = found.map((el) => ({ el, score: 0.9 }));
  } else if (action === "upload_file") {
    const fileInputs = Array.from(document.querySelectorAll('input[type="file"]'));
    matches = fileInputs.map((el) => ({ el, score: 0.9 }));
  } else {
    const query = String(params.text || params.label || "").trim().toLowerCase();
    if (!query) {
      return {
        ok: false,
        verdict: "ABSTAIN_NO_MATCH",
        a_tau: 0,
        error: "Non-empty zoe_ref, selector, text, or label is required.",
        url: location.href,
      };
    }
    const pool = Array.from(document.querySelectorAll('a, button, input, textarea, select, [role="button"], [role="link"], [role="textbox"], [role="combobox"], [role="tab"], [role="menuitem"], [role="option"]'));
    for (const el of pool) {
      const rect = el.getBoundingClientRect();
      if (rect.width < 2 || rect.height < 2) continue;
      let lbl = (el.getAttribute("aria-label") || el.getAttribute("placeholder") || el.getAttribute("name") || "").toLowerCase();
      if (!lbl && el.id) {
        const lnode = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lnode) lbl = (lnode.innerText || "").toLowerCase();
      }
      const txt = (el.innerText || "").trim().toLowerCase();
      let score = 0.0;
      if (txt === query || lbl === query) score = 1.0;
      else if (txt.includes(query) || lbl.includes(query)) score = 0.72;
      if (score > 0) matches.push({ el, score });
    }
  }

  if (matches.length === 0) {
    return { ok: false, verdict: "ABSTAIN_NO_MATCH", error: "No matching visible element found.", url: location.href };
  }

  // Kloster A_tau(p) ambiguity gate on multiple candidates
  if (matches.length > 1) {
    const top = Math.max(...matches.map((m) => m.score));
    const exps = matches.map((m) => Math.exp((m.score - top) * 4.0));
    const sum = exps.reduce((a, b) => a + b, 0);
    const ranked = matches
      .map((m, i) => ({
        el: m.el,
        zoe_ref: m.el.getAttribute("data-zoe-ref") || "",
        text: (m.el.innerText || m.el.getAttribute("aria-label") || m.el.getAttribute("placeholder") || "").trim().slice(0, 80),
        probability: Number((exps[i] / sum).toFixed(4)),
      }))
      .sort((a, b) => b.probability - a.probability);
    const aTau = ranked.filter((r) => r.probability > tau).length;
    if (aTau !== 1) {
      return {
        ok: false,
        verdict: aTau === 0 ? "ABSTAIN_NO_MATCH" : "ABSTAIN_AMBIGUOUS",
        a_tau: aTau,
        error:
          aTau === 0
            ? `No candidate exceeded Kloster tau=${tau} (A_tau=0); pass exact zoe_ref from snapshot.`
            : `Ambiguous target (Kloster A_tau=${aTau}); pass exact zoe_ref from snapshot.`,
        candidates: ranked.slice(0, 5).map(({ zoe_ref, text, probability }) => ({ zoe_ref, text, probability })),
        url: location.href,
      };
    }
    matches = [{ el: ranked[0].el, score: 1.0 }];
  }

  const target = matches[0].el;
  if (isForbiddenEl(target)) {
    return {
      ok: false,
      verdict: "ABSTAIN_HUMAN_REQUIRED",
      error: "Refused interaction with password, OTP/2FA, or CAPTCHA element; human action required.",
      url: location.href,
    };
  }

  target.scrollIntoView({ block: "center", inline: "center" });
  if (action === "click") {
    const rect = target.getBoundingClientRect();
    const cx = Math.round(rect.left + rect.width / 2);
    const cy = Math.round(rect.top + rect.height / 2);
    const roleStr = (target.getAttribute("role") || "").toLowerCase();
    const wantTrusted = params.trusted === true || (params.trusted !== false && roleStr === "menuitem");
    if (wantTrusted && rect.width >= 2 && rect.height >= 2) {
      return {
        ok: true,
        verdict: "PROCEED",
        needs_trusted_click: true,
        x: cx,
        y: cy,
        url: location.href,
        clicked_text: (target.innerText || target.getAttribute("aria-label") || "").trim().slice(0, 80),
      };
    }
    const hoverInit = { bubbles: true, cancelable: true, view: window, clientX: cx, clientY: cy };
    const evInit = { bubbles: true, cancelable: true, view: window, button: 0, buttons: 1, which: 1, detail: 1, clientX: cx, clientY: cy };
    if (typeof PointerEvent === "function") {
      target.dispatchEvent(new PointerEvent("pointerover", { ...hoverInit, pointerType: "mouse", isPrimary: true }));
      target.dispatchEvent(new PointerEvent("pointerenter", { ...hoverInit, bubbles: false, pointerType: "mouse", isPrimary: true }));
    }
    target.dispatchEvent(new MouseEvent("mouseover", hoverInit));
    target.dispatchEvent(new MouseEvent("mouseenter", { ...hoverInit, bubbles: false }));
    target.focus();
    if (typeof PointerEvent === "function") {
      target.dispatchEvent(new PointerEvent("pointerdown", { ...evInit, pointerType: "mouse", isPrimary: true }));
    }
    target.dispatchEvent(new MouseEvent("mousedown", evInit));
    if (typeof PointerEvent === "function") {
      target.dispatchEvent(new PointerEvent("pointerup", { ...evInit, buttons: 0, pointerType: "mouse", isPrimary: true }));
    }
    target.dispatchEvent(new MouseEvent("mouseup", { ...evInit, buttons: 0 }));
    target.click();
    return {
      ok: true,
      verdict: "PROCEED",
      x: cx,
      y: cy,
      url: location.href,
      clicked_text: (target.innerText || target.getAttribute("aria-label") || "").trim().slice(0, 80),
    };
  }

  if (action === "fill" || action === "select") {
    const val = String(params.value ?? "");
    target.focus();
    if (target.tagName === "SELECT") {
      const opts = Array.from(target.options || []);
      let idx = opts.findIndex((o) => o.value === val);
      if (idx < 0) {
        const lower = val.trim().toLowerCase();
        idx = opts.findIndex((o) => (o.textContent || "").trim().toLowerCase() === lower);
      }
      if (idx < 0) {
        const lower = val.trim().toLowerCase();
        idx = opts.findIndex((o) => (o.textContent || "").trim().toLowerCase().includes(lower));
      }
      if (idx >= 0) {
        target.selectedIndex = idx;
      } else {
        target.value = val;
      }
      target.dispatchEvent(new Event("input", { bubbles: true }));
      target.dispatchEvent(new Event("change", { bubbles: true }));
      return {
        ok: true,
        verdict: "PROCEED",
        url: location.href,
        tag: "select",
        selected_value: target.value,
        selected_text: target.options && target.selectedIndex >= 0 ? target.options[target.selectedIndex].textContent.trim() : "",
      };
    }
    if (target.isContentEditable && action === "fill") {
      const rect = target.getBoundingClientRect();
      const cx = Math.round(rect.left + Math.min(rect.width * 0.5, 48));
      const cy = Math.round(rect.top + Math.min(rect.height * 0.5, 24));
      return {
        ok: true,
        verdict: "PROCEED",
        needs_trusted_insert_text: true,
        x: cx,
        y: cy,
        url: location.href,
        tag: target.tagName.toLowerCase(),
        contenteditable: true,
        filled_length: val.length,
      };
    }
    const proto = target.tagName === "TEXTAREA"
      ? window.HTMLTextAreaElement.prototype
      : target.tagName === "SELECT"
      ? window.HTMLSelectElement.prototype
      : window.HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (setter) setter.call(target, val);
    else target.value = val;
    target.dispatchEvent(new Event("input", { bubbles: true }));
    target.dispatchEvent(new Event("change", { bubbles: true }));
    return {
      ok: true,
      verdict: "PROCEED",
      url: location.href,
      tag: target.tagName.toLowerCase(),
      filled_length: val.length,
    };
  }

  if (action === "upload_file") {
    const b64 = String(params.file_base64 || "");
    const fname = String(params.filename || "upload.bin");
    const mime = String(params.mime_type || "application/octet-stream");
    if (!b64) {
      return { ok: false, error: "Missing file_base64 for upload_file", url: location.href };
    }
    const binStr = atob(b64);
    const bytes = new Uint8Array(binStr.length);
    for (let i = 0; i < binStr.length; i++) {
      bytes[i] = binStr.charCodeAt(i);
    }
    const fileObj = new File([bytes], fname, { type: mime, lastModified: Date.now() });
    const dt = new DataTransfer();
    dt.items.add(fileObj);
    if (target.tagName === "INPUT" && (target.getAttribute("type") || "").toLowerCase() === "file") {
      target.files = dt.files;
      target.dispatchEvent(new Event("input", { bubbles: true }));
      target.dispatchEvent(new Event("change", { bubbles: true }));
      return {
        ok: true,
        verdict: "PROCEED",
        url: location.href,
        tag: "input[file]",
        filename: fname,
        size_bytes: bytes.length,
        attached_files: target.files ? target.files.length : 0,
      };
    }
    for (const evName of ["dragenter", "dragover", "drop"]) {
      const ev = new DragEvent(evName, { bubbles: true, cancelable: true, dataTransfer: dt });
      target.dispatchEvent(ev);
    }
    return {
      ok: true,
      verdict: "PROCEED",
      url: location.href,
      tag: target.tagName.toLowerCase(),
      filename: fname,
      size_bytes: bytes.length,
      drop_dispatched: true,
    };
  }

  return { ok: false, error: `Unsupported injected action: ${action}` };
}

async function captureTabPngWithFallback(tab) {
  let timerId = null;
  try {
    const dataUrl = await Promise.race([
      chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" }),
      new Promise((_, reject) => {
        timerId = setTimeout(() => reject(new Error("captureVisibleTab_wayland_timeout")), 2500);
      }),
    ]);
    if (timerId) clearTimeout(timerId);
    if (typeof dataUrl === "string" && dataUrl.startsWith("data:image/png;base64,")) {
      return {
        capture_mode: "visible_tab",
        png_data_url_prefix: dataUrl.slice(0, 64),
        png_base64: dataUrl.split(",")[1] || "",
      };
    }
  } catch (_visErr) {
    if (timerId) clearTimeout(timerId);
  }

  // Wayland unfocused-surface fallback via chrome.debugger Page.captureScreenshot
  const target = { tabId: tab.id };
  let attached = false;
  try {
    await chrome.debugger.attach(target, "1.3");
    attached = true;
  } catch (err) {
    const msg = String(err && err.message ? err.message : err);
    if (!msg.includes("Already attached")) {
      throw err;
    }
  }
  try {
    const res = await chrome.debugger.sendCommand(target, "Page.captureScreenshot", {
      format: "png",
    });
    const b64 = String((res && res.data) || "");
    const prefix = `data:image/png;base64,${b64.slice(0, 42)}`;
    return {
      capture_mode: "debugger_fallback",
      png_data_url_prefix: prefix,
      png_base64: b64,
    };
  } finally {
    if (attached) {
      try {
        await chrome.debugger.detach(target);
      } catch (_detachErr) {}
    }
  }
}

async function trustedClickViaDebugger(tabId, x, y) {
  const target = { tabId };
  let attached = false;
  try {
    await chrome.debugger.attach(target, "1.3");
    attached = true;
  } catch (err) {
    const msg = String(err && err.message ? err.message : err);
    if (!msg.includes("Already attached")) {
      throw err;
    }
  }
  try {
    await chrome.debugger.sendCommand(target, "Input.dispatchMouseEvent", {
      type: "mouseMoved",
      x,
      y,
      button: "none",
      buttons: 0,
    });
    await new Promise((r) => setTimeout(r, 45));
    await chrome.debugger.sendCommand(target, "Input.dispatchMouseEvent", {
      type: "mousePressed",
      x,
      y,
      button: "left",
      buttons: 1,
      clickCount: 1,
    });
    await new Promise((r) => setTimeout(r, 45));
    await chrome.debugger.sendCommand(target, "Input.dispatchMouseEvent", {
      type: "mouseReleased",
      x,
      y,
      button: "left",
      buttons: 0,
      clickCount: 1,
    });
  } finally {
    if (attached) {
      try {
        await chrome.debugger.detach(target);
      } catch (_detachErr) {}
    }
  }
}

async function trustedInsertTextViaDebugger(tabId, x, y, text) {
  const target = { tabId };
  let attached = false;
  try {
    await chrome.debugger.attach(target, "1.3");
    attached = true;
  } catch (err) {
    const msg = String(err && err.message ? err.message : err);
    if (!msg.includes("Already attached")) {
      throw err;
    }
  }
  try {
    await chrome.debugger.sendCommand(target, "Input.dispatchMouseEvent", {
      type: "mouseMoved",
      x,
      y,
      button: "none",
      buttons: 0,
    });
    await new Promise((r) => setTimeout(r, 40));
    await chrome.debugger.sendCommand(target, "Input.dispatchMouseEvent", {
      type: "mousePressed",
      x,
      y,
      button: "left",
      buttons: 1,
      clickCount: 1,
    });
    await new Promise((r) => setTimeout(r, 40));
    await chrome.debugger.sendCommand(target, "Input.dispatchMouseEvent", {
      type: "mouseReleased",
      x,
      y,
      button: "left",
      buttons: 0,
      clickCount: 1,
    });
    await new Promise((r) => setTimeout(r, 140));

    const lines = String(text ?? "").replace(/\r\n/g, "\n").split("\n");
    for (let i = 0; i < lines.length; i++) {
      if (lines[i].length > 0) {
        await chrome.debugger.sendCommand(target, "Input.insertText", {
          text: lines[i],
        });
      }
      if (i < lines.length - 1) {
        await chrome.debugger.sendCommand(target, "Input.dispatchKeyEvent", {
          type: "rawKeyDown",
          key: "Enter",
          code: "Enter",
          windowsVirtualKeyCode: 13,
          nativeVirtualKeyCode: 13,
        });
        await chrome.debugger.sendCommand(target, "Input.dispatchKeyEvent", {
          type: "char",
          text: "\r",
          unmodifiedText: "\r",
          key: "Enter",
          code: "Enter",
          windowsVirtualKeyCode: 13,
          nativeVirtualKeyCode: 13,
        });
        await chrome.debugger.sendCommand(target, "Input.dispatchKeyEvent", {
          type: "keyUp",
          key: "Enter",
          code: "Enter",
          windowsVirtualKeyCode: 13,
          nativeVirtualKeyCode: 13,
        });
      }
      await new Promise((r) => setTimeout(r, 25));
    }
  } finally {
    if (attached) {
      try {
        await chrome.debugger.detach(target);
      } catch (_detachErr) {}
    }
  }
}

async function executeCommand(cmd, cfg) {
  const { action, params = {} } = cmd;
  try {
    if (action === "reload_extension") {
      setTimeout(() => chrome.runtime.reload(), 120);
      return { ok: true, verdict: "RELOADING", version: chrome.runtime.getManifest().version };
    }
    if (action === "accept_dialog") {
      const tab = params.tab_id ? await chrome.tabs.get(Number(params.tab_id)) : await getActiveTab();
      if (!tab || !tab.id) return { ok: false, error: "No target tab for accept_dialog" };
      const target = { tabId: tab.id };
      let attached = false;
      try {
        await chrome.debugger.attach(target, "1.3");
        attached = true;
      } catch (err) {
        if (!String(err && err.message ? err.message : err).includes("Already attached")) throw err;
      }
      try {
        await chrome.debugger.sendCommand(target, "Page.handleJavaScriptDialog", {
          accept: params.accept !== false,
        });
        return { ok: true, verdict: "PROCEED", tab_id: tab.id };
      } finally {
        if (attached) {
          try { await chrome.debugger.detach(target); } catch (_e) {}
        }
      }
    }
    if (action === "tabs") {
      const tabs = await chrome.tabs.query({});
      return {
        ok: true,
        tabs: tabs.map((t) => ({ id: t.id, title: t.title, url: t.url, active: t.active, windowId: t.windowId })),
      };
    }
    if (action === "open_tab") {
      const targetUrl = String((params && params.url) ?? cmd.url ?? "").trim();
      if (!/^https?:\/\//i.test(targetUrl)) {
        return {
          ok: false,
          verdict: "REJECT_BLOCKED_URL",
          error: "Blocked URL scheme; only http and https are allowed.",
        };
      }
      const tab = await chrome.tabs.create({ url: targetUrl, active: true });
      return { ok: true, tab_id: tab.id, url: targetUrl };
    }
    if (action === "activate_tab") {
      const tab = await chrome.tabs.update(Number(params.tab_id), { active: true });
      if (tab && tab.windowId) await chrome.windows.update(tab.windowId, { focused: true });
      return { ok: true, tab_id: tab.id, title: tab.title, url: tab.url };
    }
    if (action === "navigate") {
      const targetUrl = String((params && params.url) ?? cmd.url ?? "").trim();
      if (!/^https?:\/\//i.test(targetUrl)) {
        return {
          ok: false,
          verdict: "REJECT_BLOCKED_URL",
          error: "Blocked URL scheme; only http and https are allowed.",
        };
      }
      const tab = await getActiveTab();
      if (!tab) return { ok: false, error: "No active Brave tab found" };
      await chrome.tabs.update(tab.id, { url: targetUrl });
      return { ok: true, tab_id: tab.id, url: targetUrl };
    }
    if (action === "screenshot") {
      const tab = params.tab_id ? await chrome.tabs.get(Number(params.tab_id)) : await getActiveTab();
      if (!tab || !tab.id) return { ok: false, error: "No active Brave tab found" };
      const shot = await captureTabPngWithFallback(tab);
      return {
        ok: true,
        tab_id: tab.id,
        url: tab.url,
        title: tab.title,
        capture_mode: shot.capture_mode,
        png_data_url_prefix: shot.png_data_url_prefix,
        png_base64: shot.png_base64,
      };
    }

    const tab = params.tab_id ? await chrome.tabs.get(Number(params.tab_id)) : await getActiveTab();
    if (!tab || !tab.id) return { ok: false, error: "No target Brave tab available" };
    if (!/^https?:\/\//i.test(tab.url || "")) {
      return { ok: false, verdict: "REJECT_BLOCKED_URL", error: `Cannot script internal browser URL: ${tab.url}` };
    }

    if (action === "snapshot") {
      const [{ result }] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: injectedSnapshot,
      });
      return result || { ok: false, error: "Snapshot returned empty" };
    }

    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: injectedDomAction,
      args: [action, params, Number(cfg.kloster_tau || 0.08)],
    });
    if (result && result.ok && result.needs_trusted_click && typeof result.x === "number" && typeof result.y === "number") {
      try {
        await trustedClickViaDebugger(tab.id, result.x, result.y);
        result.trusted_click = true;
      } catch (dbgErr) {
        result.ok = false;
        result.trusted_click = false;
        result.error = `chrome.debugger trusted click failed: ${dbgErr && dbgErr.message ? dbgErr.message : dbgErr}`;
      }
    }
    if (result && result.ok && result.needs_trusted_insert_text && typeof result.x === "number" && typeof result.y === "number") {
      try {
        await trustedInsertTextViaDebugger(tab.id, result.x, result.y, String(params.value ?? ""));
        result.trusted_insert_text = true;
      } catch (dbgErr) {
        result.ok = false;
        result.trusted_insert_text = false;
        result.error = `chrome.debugger trusted insertText failed: ${dbgErr && dbgErr.message ? dbgErr.message : dbgErr}`;
      }
    }
    return result || { ok: false, error: "DOM action returned empty" };
  } catch (err) {
    return { ok: false, error: String(err && err.message ? err.message : err) };
  }
}

async function pollLoop() {
  if (pollingActive) return;
  pollingActive = true;
  try {
    while (pollingActive) {
      const cfg = await loadConfig();
      if (!cfg || !cfg.relay_url || !cfg.token) {
        await setBadge("disconnected");
        await new Promise((r) => setTimeout(r, 3000));
        continue;
      }
      try {
        const mf = chrome.runtime.getManifest();
        await fetch(`${cfg.relay_url}/api/pilot/heartbeat`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Zoe-Pilot-Token": cfg.token,
          },
          body: JSON.stringify({ version: mf.version, name: mf.name }),
        }).catch(() => {});
        const resp = await fetch(`${cfg.relay_url}/api/pilot/poll`, {
          method: "GET",
          headers: { "X-Zoe-Pilot-Token": cfg.token },
        });
        if (!resp.ok) {
          await setBadge("disconnected");
          await new Promise((r) => setTimeout(r, 2000));
          continue;
        }
        const data = await resp.json();
        await setBadge(data.paused ? "paused" : "live");
        if (data.command && data.command.command_id) {
          const result = await Promise.race([
            executeCommand(data.command, cfg),
            new Promise((resolve) =>
              setTimeout(
                () => resolve({ ok: false, error: `Command ${data.command.action || "unknown"} timed out in Brave worker` }),
                14000
              )
            ),
          ]);
          await fetch(`${cfg.relay_url}/api/pilot/result`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-Zoe-Pilot-Token": cfg.token,
            },
            body: JSON.stringify({ command_id: data.command.command_id, result }),
          });
        }
      } catch (_err) {
        await setBadge("disconnected");
        await new Promise((r) => setTimeout(r, 2500));
      }
    }
  } finally {
    pollingActive = false;
  }
}

async function pushActiveTabToGem(mode) {
  const cfg = await loadConfig();
  if (!cfg || !cfg.relay_url || !cfg.token) {
    return { ok: false, error: "Pilot relay config unavailable" };
  }
  const tab = await getActiveTab();
  if (!tab || !tab.id) {
    return { ok: false, error: "No active Brave tab found" };
  }
  if (!/^https?:\/\//i.test(tab.url || "")) {
    return { ok: false, verdict: "REJECT_BLOCKED_URL", error: `Cannot inspect internal URL: ${tab.url || ""}` };
  }
  const [{ result }] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: injectedSnapshot,
  });
  if (!result || !result.ok) {
    return { ok: false, error: "Snapshot returned empty" };
  }
  const payload = {
    mode: String(mode || "capture"),
    tab_id: tab.id,
    url: result.url || tab.url || "",
    title: result.title || tab.title || "",
    selection: result.selection || "",
    text_preview: result.text_preview || "",
    hidden_text: result.hidden_text || "",
    hidden_node_count: Number(result.hidden_node_count || 0),
    captcha_detected: Boolean(result.captcha_detected),
    password_field_detected: Boolean(result.password_field_detected),
    iframe_srcs: Array.isArray(result.iframe_srcs) ? result.iframe_srcs : [],
  };
  const resp = await fetch(`${cfg.relay_url}/api/pilot/gem-push`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Zoe-Pilot-Token": cfg.token,
    },
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  return data;
}

if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.onMessage && chrome.runtime.onMessage.addListener) {
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg && msg.type === "gem_push_active_tab") {
      pushActiveTabToGem(msg.mode || "capture")
        .then((res) => sendResponse(res))
        .catch((err) => sendResponse({ ok: false, error: String(err && err.message ? err.message : err) }));
      return true;
    }
    return false;
  });
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create(KEEPALIVE_ALARM, { periodInMinutes: 0.4 });
  pollLoop();
});

chrome.runtime.onStartup.addListener(() => {
  chrome.alarms.create(KEEPALIVE_ALARM, { periodInMinutes: 0.4 });
  pollLoop();
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === KEEPALIVE_ALARM) pollLoop();
});

pollLoop();
