/**
 * Notifications & Preferences Module.
 */
const NotificationModule = {
  async loadNotifications(containerEl) {
    if (!containerEl) return;
    renderLoading(containerEl, "Loading notifications...");
    try {
      const items = await ApiClient.get("/api/notifications");
      if (!items.length) {
        renderEmpty(containerEl, "You're all caught up", "No notifications yet.");
        return;
      }
      containerEl.innerHTML = `
        <div class="flex-between mb-3">
          <span class="text-sm text-muted">${items.filter((i) => !i.read_at).length} unread</span>
          <button class="btn btn-sm btn-outline" id="mc-mark-all-read">Mark All as Read</button>
        </div>
        <div style="display:grid;gap:10px;">
          ${items.map((n) => `
            <div class="card" style="${!n.read_at ? "border-left:4px solid var(--primary);" : ""}">
              <div class="card-body flex-between" style="padding:14px 18px;">
                <div>
                  <div class="fw-700 text-sm">${escapeHtml(n.title)} ${!n.read_at ? '<span class="badge badge-blue">New</span>' : ""}</div>
                  <div class="text-sm text-muted mt-1">${escapeHtml(n.message)}</div>
                  <div class="text-xs text-muted mt-1">${new Date(n.created_at).toLocaleString()}</div>
                </div>
                ${!n.read_at ? `<button class="btn btn-sm btn-secondary mark-read-btn" data-id="${n.id}">Mark Read</button>` : ""}
              </div>
            </div>
          `).join("")}
        </div>
      `;
      containerEl.querySelector("#mc-mark-all-read")?.addEventListener("click", async () => {
        await ApiClient.post("/api/notifications/read-all", {});
        this.loadNotifications(containerEl);
      });
      containerEl.querySelectorAll(".mark-read-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.post(`/api/notifications/${b.getAttribute("data-id")}/read`, {});
          this.loadNotifications(containerEl);
        });
      });
    } catch (err) {
      renderError(containerEl, err.message);
    }
  },

  async loadPreferences(formEl) {
    if (!formEl) return;
    try {
      const pref = await ApiClient.get("/api/notifications/preferences");
      formEl.querySelector('[name="email_enabled"]').checked = pref.email_enabled;
      formEl.querySelector('[name="in_app_enabled"]').checked = pref.in_app_enabled;
      formEl.querySelector('[name="reminder_24h"]').checked = pref.reminder_24h;
      formEl.querySelector('[name="reminder_1h"]').checked = pref.reminder_1h;
      formEl.querySelector('[name="queue_updates"]').checked = pref.queue_updates;
      formEl.querySelector('[name="prescription_alerts"]').checked = pref.prescription_alerts;
    } catch (err) {
      console.warn(err);
    }

    formEl.onsubmit = async (e) => {
      e.preventDefault();
      try {
        await ApiClient.put("/api/notifications/preferences", {
          email_enabled: formEl.querySelector('[name="email_enabled"]').checked,
          in_app_enabled: formEl.querySelector('[name="in_app_enabled"]').checked,
          reminder_24h: formEl.querySelector('[name="reminder_24h"]').checked,
          reminder_1h: formEl.querySelector('[name="reminder_1h"]').checked,
          queue_updates: formEl.querySelector('[name="queue_updates"]').checked,
          prescription_alerts: formEl.querySelector('[name="prescription_alerts"]').checked,
        });
        showToast("Notification preferences saved.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    };
  },
};
