async function loadCfg() {
  const resp = await fetch(chrome.runtime.getURL("local_config.json"));
  return resp.json();
}

async function refresh() {
  const box = document.getElementById("statusBox");
  const btn = document.getElementById("toggleBtn");
  try {
    const diskMfResp = await fetch(chrome.runtime.getURL("manifest.json"), { cache: "no-store" });
    const diskMf = await diskMfResp.json();
    const memVer = chrome.runtime.getManifest().version;
    if (diskMf && diskMf.version && memVer !== diskMf.version) {
      box.textContent = `Upgrading Zoe Pilot (${memVer} -> ${diskMf.version})...`;
      setTimeout(() => chrome.runtime.reload(), 60);
      return;
    }
    const cfg = await loadCfg();
    const resp = await fetch(`${cfg.relay_url}/api/pilot/status`, {
      headers: { "X-Zoe-Pilot-Token": cfg.token },
    });
    const data = await resp.json();
    if (data.paused) {
      box.textContent = "PAUSED (Emergency Stop Active)";
      box.className = "status paused";
      btn.textContent = "Resume Zoe Browser Pilot";
      btn.className = "resume";
      btn.dataset.action = "resume";
    } else {
      box.textContent = data.connected
        ? "LIVE in Brave (Kloster A_tau Gate ON)"
        : "Relay Ready (Connecting...)";
      box.className = "status";
      btn.textContent = "Pause Zoe (Emergency Stop)";
      btn.className = "";
      btn.dataset.action = "pause";
    }
  } catch (err) {
    box.textContent = "Relay offline (start zoe-browser serve)";
    box.className = "status paused";
  }
}

document.getElementById("toggleBtn").addEventListener("click", async (ev) => {
  const action = ev.currentTarget.dataset.action || "pause";
  const cfg = await loadCfg();
  await fetch(`${cfg.relay_url}/api/pilot/${action}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Zoe-Pilot-Token": cfg.token,
    },
    body: "{}",
  });
  await refresh();
});

const openXrayBtn = document.getElementById("openXrayBtn");
if (openXrayBtn) {
  openXrayBtn.addEventListener("click", () => {
    const url = "http://127.0.0.1:8080/xray";
    if (typeof chrome !== "undefined" && chrome.tabs && chrome.tabs.create) {
      chrome.tabs.create({ url });
    } else {
      window.open(url, "_blank", "noopener");
    }
  });
}

refresh();
