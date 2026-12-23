/**
 * Live Queue Management & WebSocket Real-Time Updates.
 */
const QueueModule = {
  ws: null,

  connectWebSocket(hospitalId, doctorId, onUpdate) {
    if (this.ws) {
      try { this.ws.close(); } catch {}
    }
    const url = ApiClient.wsUrl(`/ws/queue/${hospitalId}/${doctorId}`);
    try {
      this.ws = new WebSocket(url);
      this.ws.onmessage = (evt) => {
        try {
          const data = JSON.parse(evt.data);
          if (onUpdate) onUpdate(data);
        } catch {}
      };
    } catch (err) {
      console.warn("WebSocket unavailable, falling back to manual refresh:", err);
    }
  },

  async checkIn(appointmentId, onSuccess) {
    try {
      const token = await ApiClient.post("/api/queue/check-in", { appointment_id: appointmentId });
      showToast(`Checked in! Token: ${token.token_number}`, "success");
      if (onSuccess) onSuccess(token);
    } catch (err) {
      showToast(err.message, "error");
    }
  },

  async loadMyQueueTokens(containerEl) {
    if (!containerEl) return;
    renderLoading(containerEl, "Loading live queue status...");
    try {
      const tokens = await ApiClient.get("/api/queue/my-tokens");
      if (!tokens.length) {
        renderEmpty(containerEl, "No active queue tokens", "Check in on the day of your confirmed appointment to receive a live token.");
        return;
      }
      containerEl.innerHTML = `<div class="grid-2">${tokens.map((t) => `
        <div class="card">
          <div class="card-body">
            <div class="flex-between mb-2">
              <span class="fw-700" style="font-size:1.2rem;color:var(--primary);">${escapeHtml(t.token_number)}</span>
              ${statusBadge(t.status)}
            </div>
            <div class="text-sm fw-600">${escapeHtml(t.doctor_name)} &bull; ${escapeHtml(t.hospital_name)}</div>
            <div class="text-xs text-muted mb-3">Appointment: ${escapeHtml(t.appointment_code)} &bull; Date: ${escapeHtml(t.queue_date)}</div>
            <div style="background:#f8fbff;border-radius:8px;padding:10px;display:grid;gap:4px;" class="text-sm">
              <div class="flex-between"><span>Currently Serving:</span><strong>${escapeHtml(t.currently_serving_token || "Waiting to start")}</strong></div>
              <div class="flex-between"><span>Queue Position:</span><strong>${t.status === "waiting" ? "#" + t.position : "-"}</strong></div>
              <div class="flex-between"><span>Estimated Waiting Time:</span><strong>${t.status === "waiting" ? "~" + t.estimated_wait_minutes + " mins (estimate)" : "0 mins"}</strong></div>
            </div>
          </div>
        </div>
      `).join("")}</div>`;

      const active = tokens.find((t) => ["waiting", "called", "in_consultation"].includes(t.status));
      if (active) {
        this.connectWebSocket(active.hospital_id, active.doctor_id, () => {
          this.loadMyQueueTokens(containerEl);
        });
      }
    } catch (err) {
      renderError(containerEl, err.message);
    }
  },
};
