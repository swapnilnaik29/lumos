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
  const visionBackendEl = document.getElementById("visionBackend");
  const visionModelsEl = document.getElementById("visionModels");
  const queueStatusEl = document.getElementById("queueStatus");
  const queueDetailEl = document.getElementById("queueDetail");
  const visionPresenceEl = document.getElementById("visionPresence");
  const visionModeEl = document.getElementById("visionMode");
  const visionPostureEl = document.getElementById("visionPosture");
  const visionPostureDetailEl = document.getElementById("visionPostureDetail");
  const visionAttentionEl = document.getElementById("visionAttention");
  const visionAttentionDetailEl = document.getElementById("visionAttentionDetail");
  const visionGestureEl = document.getElementById("visionGesture");
  const visionGestureDetailEl = document.getElementById("visionGestureDetail");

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

  function formatLabel(raw) {
    if (!raw) return "--";
    return String(raw).replace(/_/g, " ");
  }

  function renderCameraTelemetry(health, stats) {
    const src = stats || {};
    const backendName = src.vision_backend ?? (health && health.vision_backend) ?? null;
    const detectorsActive = src.detectors_active ?? (health && health.detectors_active);

    if (visionBackendEl) {
      if (backendName) {
        visionBackendEl.textContent = detectorsActive
          ? `${backendName} (Active)`
          : `${backendName} (Inactive)`;
        visionBackendEl.className = `badge ${detectorsActive ? "badge-ok" : "badge-danger"}`;
      } else {
        visionBackendEl.textContent = "Unknown";
        visionBackendEl.className = "badge badge-muted";
      }
    }
    if (visionModelsEl) {
      const poseOk = src.pose_model_loaded;
      const handOk = src.hand_model_loaded;
      const poseTxt = poseOk === undefined ? "--" : (poseOk ? "Loaded" : "Off");
      const handTxt = handOk === undefined ? "--" : (handOk ? "Loaded" : "Off");
      visionModelsEl.textContent = `Pose: ${poseTxt} | Hands: ${handTxt}`;
    }

    const qDepth = src.queue_depth ?? (health && health.camera_queue_depth) ?? 0;
    const qCap = src.queue_capacity ?? (health && health.camera_queue_capacity) ?? "--";
    const dropsOverload = src.frames_dropped_overload ?? (health && health.camera_frames_dropped_overload) ?? 0;
    const peakDepth = src.peak_queue_depth ?? 0;
    const overloadActive = Boolean(src.overload_active);

    if (queueStatusEl) {
      queueStatusEl.textContent = overloadActive
        ? `${qDepth} / ${qCap} (Backpressure)`
        : `${qDepth} / ${qCap}`;
      queueStatusEl.className = `badge ${
        overloadActive ? "badge-warn" : (dropsOverload > 0 ? "badge-warn" : "badge-ok")
      }`;
    }
    if (queueDetailEl) {
      const syncDrops = src.vision_sync_dropped ?? 0;
      const queuedTotal = src.frames_queued ?? 0;
      queueDetailEl.textContent = `Overload drops: ${dropsOverload} | Peak: ${peakDepth} | Queued: ${queuedTotal}`
        + (syncDrops > 0 ? ` | Sync coalesced: ${syncDrops}` : "");
    }
  }

  function renderVisionSnapshot(snap) {
    if (!snap) return;
    const vision = snap.vision || {};
    const mode = snap.mode || "normal";

    if (visionPresenceEl) {
      const present = Boolean(vision.presence);
      visionPresenceEl.textContent = present ? "Present" : "Absent";
      visionPresenceEl.className = `badge ${present ? "badge-ok" : "badge-muted"}`;
    }
    if (visionModeEl) {
      const effPos = snap.effective_posture_enabled ? "ON" : "OFF";
      const effAtt = snap.attention_enabled ? "ON" : "OFF";
      visionModeEl.textContent = `Mode: ${mode} | Pos: ${effPos} | Att: ${effAtt}`;
    }

    if (visionPostureEl) {
      const pState = String(vision.posture_state || "unknown").toLowerCase();
      visionPostureEl.textContent = pState.toUpperCase();
      visionPostureEl.className = `badge ${
        pState === "correct" ? "badge-ok" : (pState === "incorrect" ? "badge-danger" : "badge-muted")
      }`;
    }
    if (visionPostureDetailEl) {
      const quality = vision.posture_quality != null ? `${Math.round(Number(vision.posture_quality) * 100)}%` : "--";
      const reason = vision.posture_reason ? formatLabel(vision.posture_reason) : "OK";
      visionPostureDetailEl.textContent = `Quality: ${quality} | ${reason}`;
    }

    if (visionAttentionEl) {
      const aState = String(vision.attention_state || "unknown").toLowerCase();
      visionAttentionEl.textContent = aState.toUpperCase();
      visionAttentionEl.className = `badge ${
        aState === "attentive" ? "badge-ok" : (aState === "inattentive" ? "badge-warn" : "badge-muted")
      }`;
    }
    if (visionAttentionDetailEl) {
      visionAttentionDetailEl.textContent = vision.attention_reason
        ? formatLabel(vision.attention_reason)
        : (snap.attention_enabled ? "Focused on desk" : "Active in study mode");
    }

    if (visionGestureEl) {
      const g = vision.last_gesture;
      visionGestureEl.textContent = g ? formatLabel(g) : "None";
      visionGestureEl.className = `badge ${g ? "badge-ok" : "badge-muted"}`;
    }
    if (visionGestureDetailEl) {
      const st = vision.last_gesture_status ? formatLabel(vision.last_gesture_status) : "Waiting for gesture";
      const lat = vision.inference_latency_ms != null
        ? ` | ${Number(vision.inference_latency_ms).toFixed(1)} ms`
        : "";
      visionGestureDetailEl.textContent = `${st}${lat}`;
    }
  }

  function resetTelemetryOffline() {
    if (visionBackendEl) {
      visionBackendEl.textContent = "Offline";
      visionBackendEl.className = "badge badge-danger";
    }
    if (visionModelsEl) visionModelsEl.textContent = "Pose: -- | Hands: --";
    if (queueStatusEl) {
      queueStatusEl.textContent = "-- / --";
      queueStatusEl.className = "badge badge-muted";
    }
    if (queueDetailEl) queueDetailEl.textContent = "Backend unreachable";
  }

  async function fetchHealthAndDevices(forceRestartFeed = false) {
    try {
      const [hResp, dResp, sResp, stResp] = await Promise.all([
        fetch(`${baseUrl}/api/health`),
        fetch(`${baseUrl}/api/devices`),
        fetch(`${baseUrl}/api/v1/camera/stats`).catch(() => null),
        fetch(`${baseUrl}/api/display/state`).catch(() => null),
      ]);
      let healthData = null;
      let statsData = null;
      if (sResp && sResp.ok) {
        statsData = await sResp.json();
      }
      if (hResp.ok) {
        healthData = await hResp.json();
        const fpsVal = Number(healthData.camera_fps || 0).toFixed(1);
        const procFps = statsData && statsData.processed_fps != null
          ? Number(statsData.processed_fps).toFixed(1)
          : (healthData.camera_processed_fps != null ? Number(healthData.camera_processed_fps).toFixed(1) : null);
        camStatusEl.textContent = healthData.camera_connected
          ? (procFps !== null ? `Connected (${fpsVal} in / ${procFps} proc FPS)` : `Connected (${fpsVal} FPS)`)
          : "Disconnected";
        camStatusEl.className = `badge ${healthData.camera_connected ? "badge-ok" : "badge-danger"}`;

        const devLabel = String(healthData.inference_device || "unknown").toUpperCase();
        const benchMs = healthData.inference_device === "cuda" && healthData.cuda_benchmark_ms != null
          ? Number(healthData.cuda_benchmark_ms).toFixed(1)
          : Number(healthData.cpu_benchmark_ms || 0).toFixed(1);
        infDeviceEl.textContent = `${devLabel} (${benchMs} ms)`;

        renderCameraTelemetry(healthData, statsData);

        if (healthData.camera_connected) {
          startVideoFeed(forceRestartFeed);
        } else {
          stopVideoFeed("Waiting for camera frames...");
        }
      } else {
        camStatusEl.textContent = `Backend Error (${hResp.status})`;
        camStatusEl.className = "badge badge-danger";
        infDeviceEl.textContent = "--";
        resetTelemetryOffline();
        stopVideoFeed("Backend health check failed");
      }
      if (stResp && stResp.ok) {
        const snap = await stResp.json();
        renderVisionSnapshot(snap);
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
      resetTelemetryOffline();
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
  setInterval(() => fetchHealthAndDevices(false), 3000);
})();
