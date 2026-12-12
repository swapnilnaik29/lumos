(() => {
  const urlInput = document.getElementById("backendUrl");
  const saveUrlBtn = document.getElementById("saveUrlBtn");
  const refreshBtn = document.getElementById("refreshBtn");
  const wsStatusEl = document.getElementById("wsStatus");
  const camStatusEl = document.getElementById("cameraStatus");
  const infDeviceEl = document.getElementById("inferenceDevice");
  const devicesListEl = document.getElementById("devicesList");
  const liveFeedEl = document.getElementById("liveFeed");
  const feedOfflineEl = document.getElementById("feedOffline");
  const feedHintEl = document.getElementById("feedHint");

  const STORAGE_KEY = "lumos_admin_backend_url";
  const defaultHost = window.location.hostname || "127.0.0.1";

  function normalizeBaseUrl(raw) {
    let cleaned = String(raw || "").trim().replace(/\/+$/, "");
    if (!cleaned) {
      cleaned = `http://${defaultHost}:8000`;
    }
    if (!/^https?:\/\//i.test(cleaned)) {
      cleaned = `http://${cleaned}`;
    }
    return cleaned;
  }

  let baseUrl = normalizeBaseUrl(localStorage.getItem(STORAGE_KEY) || `http://${defaultHost}:8000`);
  urlInput.value = baseUrl;

  let ws = null;
  let wsReconnectTimer = null;
  let devicesMap = new Map();
  let snapshotTimer = null;
  let usingSnapshotFallback = false;
  let feedGeneration = 0;

  function getWsUrl() {
    if (baseUrl.startsWith("https://")) {
      return baseUrl.replace(/^https:\/\//i, "wss://") + "/ws/admin";
    }
    return baseUrl.replace(/^http:\/\//i, "ws://") + "/ws/admin";
  }

  function formatUtcToLocal(iso) {
    if (!iso) return "Never";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString();
  }

  function renderDevices() {
    const list = Array.from(devicesMap.values());
    if (list.length === 0) {
      devicesListEl.innerHTML = `<p class="muted">No devices registered yet.</p>`;
      return;
    }

    devicesListEl.innerHTML = list.map((d) => {
      const regBadge = d.registered
        ? `<span class="badge badge-ok">Registered</span>`
        : `<span class="badge badge-warn">Unregistered</span>`;

      const adminBadge = d.admin_enabled
        ? `<span class="badge badge-ok">Admin Enabled</span>`
        : `<span class="badge badge-danger">Admin Disabled</span>`;

      const connBadge = d.connected
        ? `<span class="badge badge-ok">Connected</span>`
        : `<span class="badge badge-danger">Disconnected</span>`;

      const ageText = d.heartbeat_age_seconds !== null && d.heartbeat_age_seconds !== undefined
        ? `${Number(d.heartbeat_age_seconds).toFixed(1)}s ago`
        : "N/A";

      return `
        <div class="device-card">
          <div class="device-title">
            <div>
              <strong>${escapeHtml(d.name)}</strong>
              <div class="device-id">${escapeHtml(d.device_id)} (${escapeHtml(d.device_type)})</div>
            </div>
            ${connBadge}
          </div>

          <div class="kv-list">
            <span class="kv-label">Registration</span>
            <span>${regBadge}</span>

            <span class="kv-label">Admin State</span>
            <span>${adminBadge}</span>

            <span class="kv-label">Observed Connectivity</span>
            <span>${d.connected ? "Online (fresh heartbeat)" : "Offline / stale heartbeat"}</span>

            <span class="kv-label">Last Heartbeat</span>
            <span>${formatUtcToLocal(d.last_heartbeat_at)} (${ageText})</span>

            <span class="kv-label">Version</span>
            <span>${escapeHtml(d.firmware_or_app_version || "--")}</span>

            <span class="kv-label">Hardware</span>
            <span>${escapeHtml(d.hardware_info || "--")}</span>
          </div>

          <div class="actions-row">
            <button class="btn ${d.admin_enabled ? "btn-danger" : "btn-primary"}"
                    onclick="window.lumosAdmin.toggleAdmin('${escapeAttr(d.device_id)}', ${!d.admin_enabled})">
              ${d.admin_enabled ? "Disable Device" : "Enable Device"}
            </button>
            <button class="btn btn-secondary"
                    onclick="window.lumosAdmin.resetPairing('${escapeAttr(d.device_id)}')">
              Reset QR Pairing
            </button>
          </div>
        </div>
      `;
    }).join("");
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function escapeAttr(str) {
    return String(str)
      .replace(/\\/g, "\\\\")
      .replace(/'/g, "\\'")
      .replace(/"/g, "&quot;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  async function fetchHealthAndDevices(forceRestartFeed = false) {
    try {
      const [hResp, dResp] = await Promise.all([
        fetch(`${baseUrl}/api/health`),
        fetch(`${baseUrl}/api/devices`),
      ]);
      if (hResp.ok) {
        const h = await hResp.json();
        const fpsVal = Number(h.camera_fps || 0).toFixed(1);
        camStatusEl.textContent = h.camera_connected
          ? `Connected (${fpsVal} FPS)`
          : "Disconnected";
        camStatusEl.className = `badge ${h.camera_connected ? "badge-ok" : "badge-danger"}`;

        const devLabel = String(h.inference_device || "unknown").toUpperCase();
        const benchMs = h.inference_device === "cuda" && h.cuda_benchmark_ms != null
          ? Number(h.cuda_benchmark_ms).toFixed(1)
          : Number(h.cpu_benchmark_ms || 0).toFixed(1);
        infDeviceEl.textContent = `${devLabel} (${benchMs} ms)`;

        if (h.camera_connected) {
          startVideoFeed(forceRestartFeed);
        } else {
          stopVideoFeed("Waiting for camera frames...");
        }
      } else {
        camStatusEl.textContent = `Backend Error (${hResp.status})`;
        camStatusEl.className = "badge badge-danger";
        infDeviceEl.textContent = "--";
        stopVideoFeed("Backend health check failed");
      }
      if (dResp.ok) {
        const devices = await dResp.json();
        devicesMap.clear();
        for (const d of devices) {
          devicesMap.set(d.device_id, d);
        }
        renderDevices();
      }
    } catch (err) {
      console.error("Failed to fetch status:", err);
      camStatusEl.textContent = "Backend Offline";
      camStatusEl.className = "badge badge-danger";
      infDeviceEl.textContent = "--";
      stopVideoFeed("Backend unreachable — retrying...");
    }
  }

  function clearSnapshotTimer() {
    if (snapshotTimer) {
      clearTimeout(snapshotTimer);
      snapshotTimer = null;
    }
  }

  function startVideoFeed(forceRestart = false) {
    const streamUrl = `${baseUrl}/api/v1/camera/stream`;
    if (!forceRestart && liveFeedEl.dataset.activeSrc === streamUrl) {
      return;
    }
    clearSnapshotTimer();
    usingSnapshotFallback = false;
    feedGeneration += 1;
    const gen = feedGeneration;

    liveFeedEl.dataset.activeSrc = streamUrl;
    if (feedHintEl) {
      feedHintEl.textContent = "Streaming live MJPEG from active camera source";
    }
    liveFeedEl.onerror = () => {
      if (gen !== feedGeneration) return;
      // Fallback to sequential JPEG snapshot polling if MJPEG stream fails/stalls
      if (!usingSnapshotFallback) {
        usingSnapshotFallback = true;
        startSnapshotPolling(gen);
      }
    };
    liveFeedEl.onload = () => {
      if (gen !== feedGeneration) return;
      liveFeedEl.style.display = "block";
      feedOfflineEl.style.display = "none";
    };
    liveFeedEl.src = `${streamUrl}?t=${Date.now()}`;
    liveFeedEl.style.display = "block";
    feedOfflineEl.style.display = "none";
  }

  function startSnapshotPolling(gen) {
    clearSnapshotTimer();
    if (gen !== feedGeneration) return;
    if (feedHintEl) {
      feedHintEl.textContent = "Snapshot fallback active (sequential JPEG polling)";
    }

    const scheduleNext = (delayMs) => {
      clearSnapshotTimer();
      if (gen !== feedGeneration || !usingSnapshotFallback) return;
      snapshotTimer = setTimeout(() => {
        if (gen !== feedGeneration || !usingSnapshotFallback) return;
        loadNextSnapshot();
      }, delayMs);
    };

    const loadNextSnapshot = () => {
      if (gen !== feedGeneration || !usingSnapshotFallback) return;
      liveFeedEl.onload = () => {
        if (gen !== feedGeneration) return;
        liveFeedEl.style.display = "block";
        feedOfflineEl.style.display = "none";
        scheduleNext(66); // ~15 FPS max without piling up overlapping requests
      };
      liveFeedEl.onerror = () => {
        if (gen !== feedGeneration) return;
        scheduleNext(500); // Back off briefly on transient error/404
      };
      liveFeedEl.src = `${baseUrl}/api/v1/camera/latest.jpg?t=${Date.now()}`;
    };

    loadNextSnapshot();
  }

  function stopVideoFeed(message = "Waiting for camera frames...") {
    feedGeneration += 1;
    clearSnapshotTimer();
    usingSnapshotFallback = false;
    liveFeedEl.onload = null;
    liveFeedEl.onerror = null;
    liveFeedEl.style.display = "none";
    feedOfflineEl.textContent = message;
    feedOfflineEl.style.display = "block";
    if (feedHintEl) {
      feedHintEl.textContent = "Streaming from active camera source";
    }
    liveFeedEl.removeAttribute("src");
    delete liveFeedEl.dataset.activeSrc;
  }

  function connectWs() {
    if (wsReconnectTimer) {
      clearTimeout(wsReconnectTimer);
      wsReconnectTimer = null;
    }
    if (ws) {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onerror = null;
      ws.onclose = null;
      ws.close();
      ws = null;
    }
    wsStatusEl.textContent = "Connecting...";
    wsStatusEl.className = "badge badge-warn";

    try {
      const sock = new WebSocket(getWsUrl());
      ws = sock;
      sock.onopen = () => {
        if (ws !== sock) return;
        wsStatusEl.textContent = "Live";
        wsStatusEl.className = "badge badge-ok";
      };
      sock.onmessage = (event) => {
        if (ws !== sock) return;
        let msg;
        try {
          msg = JSON.parse(event.data);
        } catch (err) {
          console.warn("Ignoring malformed WS message:", err);
          return;
        }
        if (msg.event_type === "devices_snapshot") {
          devicesMap.clear();
          for (const d of (msg.payload && msg.payload.devices) || []) {
            devicesMap.set(d.device_id, d);
          }
          renderDevices();
        } else if (msg.event_type === "device_status") {
          const d = msg.payload;
          if (d && d.device_id) {
            devicesMap.set(d.device_id, d);
            renderDevices();
          }
        } else if (msg.event_type === "pairing_completed" || msg.event_type === "pairing_reset") {
          fetchHealthAndDevices();
        }
      };
      sock.onerror = () => {
        if (ws !== sock) return;
        wsStatusEl.textContent = "Error";
        wsStatusEl.className = "badge badge-danger";
      };
      sock.onclose = () => {
        if (ws !== sock) return;
        ws = null;
        wsStatusEl.textContent = "Reconnecting...";
        wsStatusEl.className = "badge badge-danger";
        wsReconnectTimer = setTimeout(connectWs, 3000);
      };
    } catch (_) {
      wsStatusEl.textContent = "Offline";
      wsStatusEl.className = "badge badge-danger";
      wsReconnectTimer = setTimeout(connectWs, 3000);
    }
  }

  window.lumosAdmin = {
    async toggleAdmin(deviceId, enabled) {
      try {
        const resp = await fetch(`${baseUrl}/api/device/${encodeURIComponent(deviceId)}/admin`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ admin_enabled: enabled }),
        });
        if (!resp.ok) {
          console.error("Failed to toggle admin state:", resp.status);
        }
      } catch (err) {
        console.error("Failed to toggle admin state:", err);
      }
      await fetchHealthAndDevices();
    },
    async resetPairing(deviceId) {
      try {
        const resp = await fetch(`${baseUrl}/api/device/reset?device_id=${encodeURIComponent(deviceId)}`, {
          method: "POST",
        });
        if (!resp.ok) {
          console.error("Failed to reset pairing:", resp.status);
        }
      } catch (err) {
        console.error("Failed to reset pairing:", err);
      }
      await fetchHealthAndDevices();
    },
  };

  function applyBackendUrl() {
    baseUrl = normalizeBaseUrl(urlInput.value);
    urlInput.value = baseUrl;
    localStorage.setItem(STORAGE_KEY, baseUrl);
    stopVideoFeed("Connecting to new backend...");
    fetchHealthAndDevices(true);
    connectWs();
  }

  saveUrlBtn.addEventListener("click", applyBackendUrl);
  urlInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      applyBackendUrl();
    }
  });

  refreshBtn.addEventListener("click", () => fetchHealthAndDevices(true));

  fetchHealthAndDevices();
  connectWs();
  setInterval(() => fetchHealthAndDevices(false), 5000);
})();
