async function loadCfg() {
  const resp = await fetch(chrome.runtime.getURL("local_config.json"));
  return resp.json();
}

async function refresh() {
  const box = document.getElementById("statusBox");
  const btn = document.getElementById("toggleBtn");
  try {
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

refresh();
