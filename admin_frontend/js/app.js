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

  const STORAGE_KEY = "lumos_admin_backend_url";
  const defaultHost = window.location.hostname || "127.0.0.1";
  let baseUrl = localStorage.getItem(STORAGE_KEY) || `http://${defaultHost}:8000`;
  urlInput.value = baseUrl;

  let ws = null;
  let devicesMap = new Map();
  let snapshotTimer = null;
  let usingSnapshotFallback = false;

  function getWsUrl() {
    if (baseUrl.startsWith("https://")) {
      return baseUrl.replace("https://", "wss://") + "/ws/admin";
    }
    return baseUrl.replace("http://", "ws://") + "/ws/admin";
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
        ? `${d.heartbeat_age_seconds}s ago`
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
    return String(str).replace(/'/g, "\\'");
  }

  async function fetchHealthAndDevices() {
    try {
      const [hResp, dResp] = await Promise.all([
        fetch(`${baseUrl}/api/health`),
        fetch(`${baseUrl}/api/devices`),
      ]);
      if (hResp.ok) {
        const h = await hResp.json();
        camStatusEl.textContent = h.camera_connected
          ? `Connected (${h.camera_fps} FPS)`
          : "Disconnected";
        camStatusEl.className = `badge ${h.camera_connected ? "badge-ok" : "badge-danger"}`;
        infDeviceEl.textContent = `${h.inference_device.toUpperCase()} (${h.cpu_benchmark_ms} ms)`;

        if (h.camera_connected) {
          startVideoFeed();
        } else {
          stopVideoFeed();
        }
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
    }
  }

  function startVideoFeed() {
    const streamUrl = `${baseUrl}/api/v1/camera/stream`;
    if (liveFeedEl.dataset.activeSrc === streamUrl && !usingSnapshotFallback) {
      return;
    }
    usingSnapshotFallback = false;
    liveFeedEl.dataset.activeSrc = streamUrl;
    liveFeedEl.onerror = () => {
      // Fallback to rapid JPEG snapshot polling if MJPEG stream fails/stalls
      if (!usingSnapshotFallback) {
        usingSnapshotFallback = true;
        startSnapshotPolling();
      }
    };
    liveFeedEl.onload = () => {
      liveFeedEl.style.display = "block";
      feedOfflineEl.style.display = "none";
    };
    liveFeedEl.src = streamUrl;
    liveFeedEl.style.display = "block";
    feedOfflineEl.style.display = "none";
  }

  function startSnapshotPolling() {
    if (snapshotTimer) clearInterval(snapshotTimer);
    snapshotTimer = setInterval(() => {
      liveFeedEl.src = `${baseUrl}/api/v1/camera/latest.jpg?t=${Date.now()}`;
    }, 120);
  }

  function stopVideoFeed() {
    if (snapshotTimer) {
      clearInterval(snapshotTimer);
      snapshotTimer = null;
    }
    usingSnapshotFallback = false;
    liveFeedEl.style.display = "none";
    feedOfflineEl.style.display = "block";
    liveFeedEl.removeAttribute("src");
    delete liveFeedEl.dataset.activeSrc;
  }

  function connectWs() {
    if (ws) {
      ws.close();
      ws = null;
    }
    wsStatusEl.textContent = "Connecting...";
    wsStatusEl.className = "badge badge-warn";

    try {
      ws = new WebSocket(getWsUrl());
      ws.onopen = () => {
        wsStatusEl.textContent = "Live";
        wsStatusEl.className = "badge badge-ok";
      };
      ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        if (msg.event_type === "devices_snapshot") {
          devicesMap.clear();
          for (const d of msg.payload.devices || []) {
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
      ws.onclose = () => {
        wsStatusEl.textContent = "Reconnecting...";
        wsStatusEl.className = "badge badge-danger";
        setTimeout(connectWs, 3000);
      };
    } catch (_) {
      wsStatusEl.textContent = "Offline";
      wsStatusEl.className = "badge badge-danger";
    }
  }

  window.lumosAdmin = {
    async toggleAdmin(deviceId, enabled) {
      await fetch(`${baseUrl}/api/device/${encodeURIComponent(deviceId)}/admin`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ admin_enabled: enabled }),
      });
      await fetchHealthAndDevices();
    },
    async resetPairing(deviceId) {
      await fetch(`${baseUrl}/api/device/reset?device_id=${encodeURIComponent(deviceId)}`, {
        method: "POST",
      });
      await fetchHealthAndDevices();
    },
  };

  saveUrlBtn.addEventListener("click", () => {
    baseUrl = urlInput.value.trim().replace(/\/+$/, "");
    localStorage.setItem(STORAGE_KEY, baseUrl);
    fetchHealthAndDevices();
    connectWs();
  });

  refreshBtn.addEventListener("click", fetchHealthAndDevices);

  fetchHealthAndDevices();
  connectWs();
  setInterval(fetchHealthAndDevices, 5000);
})();
