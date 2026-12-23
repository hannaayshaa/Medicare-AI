/**
 * Patient Dashboard Controller.
 */
const PatientDashboard = {
  user: null,
  appointments: [],

  async init() {
    this.user = AuthService.requireAuth(["patient"]);
    if (!this.user) return;
    document.getElementById("topbar-user-name").textContent = this.user.full_name;
    this.setupNavigation();
    this.bindForms();
    await this.loadOverview();
    initFloatingChatbot();
  },

  setupNavigation() {
    const items = document.querySelectorAll(".sidebar-item[data-panel]");
    const panels = document.querySelectorAll(".dash-panel");
    const sidebar = document.getElementById("dash-sidebar");

    const activate = async (panelKey) => {
      items.forEach((b) => b.classList.toggle("active", b.getAttribute("data-panel") === panelKey));
      panels.forEach((p) => p.classList.toggle("active", p.id === `panel-${panelKey}`));
      if (sidebar) sidebar.classList.remove("open");

      if (panelKey === "overview") await this.loadOverview();
      else if (panelKey === "hospitals") await this.loadHospitalsPanel();
      else if (panelKey === "doctors") await this.loadDoctorsPanel();
      else if (panelKey === "appointments") await this.loadAppointmentsPanel(false);
      else if (panelKey === "history") await this.loadAppointmentsPanel(true);
      else if (panelKey === "records") await this.loadRecordsPanel();
      else if (panelKey === "prescriptions") await this.loadPrescriptionsPanel();
      else if (panelKey === "queue") await QueueModule.loadMyQueueTokens(document.getElementById("pat-queue-box"));
      else if (panelKey === "chatbot") mountChatbotWidget("pat-chatbot-mount");
      else if (panelKey === "notifications") await NotificationModule.loadNotifications(document.getElementById("pat-notifications-box"));
      else if (panelKey === "profile") await this.loadProfilePanel();
      else if (panelKey === "settings") await NotificationModule.loadPreferences(document.getElementById("pat-notif-prefs-form"));
    };

    items.forEach((btn) => {
      btn.addEventListener("click", () => activate(btn.getAttribute("data-panel")));
    });
    document.getElementById("sidebar-toggle-btn")?.addEventListener("click", () => {
      sidebar?.classList.toggle("open");
    });
    document.getElementById("sidebar-logout-btn")?.addEventListener("click", () => AuthService.logout());
  },

  async loadOverview() {
    try {
      const [summary, appts, docs, notifs] = await Promise.all([
        ApiClient.get("/api/patients/me/dashboard-summary"),
        ApiClient.get("/api/appointments"),
        ApiClient.get("/api/doctors"),
        ApiClient.get("/api/notifications?unread_only=true"),
      ]);
      this.appointments = appts;

      document.getElementById("kpi-total").textContent = summary.total_appointments;
      document.getElementById("kpi-upcoming").textContent = summary.upcoming_appointments;
      document.getElementById("kpi-completed").textContent = summary.completed_consultations;
      document.getElementById("kpi-cancelled").textContent = summary.cancelled_appointments;

      const today = new Date().toISOString().slice(0, 10);
      const upcoming = appts.filter((a) => ["pending", "confirmed"].includes(a.status) && a.appointment_date >= today);
      const recentDone = appts.filter((a) => a.status === "completed").slice(0, 3);

      const upEl = document.getElementById("ov-upcoming-list");
      upEl.innerHTML = upcoming.length
        ? upcoming.slice(0, 3).map((a) => `
          <div style="padding:12px;border:1px solid ${a.status === "confirmed" ? "#86efac" : "var(--border)"};background:${a.status === "confirmed" ? "#f0fdf4" : "#ffffff"};border-radius:10px;margin-bottom:10px;">
            <div class="flex-between">
              <strong>${escapeHtml(a.doctor_name)}</strong>
              ${statusBadge(a.status)}
            </div>
            <div class="text-xs text-muted">${escapeHtml(a.hospital_name)} &bull; ${escapeHtml(a.department_name || "General")}</div>
            <div class="text-sm mt-1">${escapeHtml(a.appointment_date)} at ${escapeHtml(a.start_time.slice(0, 5))} (${escapeHtml(a.appointment_code)})</div>
            <div class="text-xs mt-1 fw-600" style="color:${a.status === "confirmed" ? "#059669" : "#d97706"};">
              ${a.status === "confirmed" ? `${escapeHtml(a.hospital_name)} approved your appointment!` : `Waiting for ${escapeHtml(a.hospital_name)} approval.`}
            </div>
          </div>
        `).join("")
        : `<div class="state-box">No upcoming appointments. <a href="/pages/book-appointment.html" style="color:var(--primary);font-weight:600;">Book one now</a></div>`;

      const histEl = document.getElementById("ov-history-list");
      histEl.innerHTML = recentDone.length
        ? recentDone.map((a) => `
          <div style="padding:10px 0;border-bottom:1px solid #eef2f7;">
            <div class="flex-between">
              <strong class="text-sm">${escapeHtml(a.doctor_name)}</strong>
              <span class="text-xs text-muted">${escapeHtml(a.appointment_date)}</span>
            </div>
            <div class="text-xs text-muted">${escapeHtml(a.hospital_name)}</div>
          </div>
        `).join("")
        : `<div class="text-sm text-muted">No completed consultations yet.</div>`;

      const recDocsEl = document.getElementById("ov-rec-doctors");
      recDocsEl.innerHTML = docs.slice(0, 3).map((d) => renderDoctorCard(d)).join("");

      const notifPreview = document.getElementById("ov-notif-list");
      notifPreview.innerHTML = notifs.length
        ? notifs.slice(0, 3).map((n) => `<div class="text-sm" style="padding:8px 0;border-bottom:1px solid #eef2f7;"><strong>${escapeHtml(n.title)}:</strong> <span class="text-muted">${escapeHtml(n.message)}</span></div>`).join("")
        : `<div class="text-sm text-muted">No unread notifications.</div>`;

      new MediCalendar("#ov-calendar", {
        eventDates: appts.map((a) => a.appointment_date),
      });

      QueueModule.loadMyQueueTokens(document.getElementById("ov-queue-mini"));
    } catch (err) {
      showToast(err.message, "error");
    }
  },

  async loadHospitalsPanel() {
    await loadHospitalFilters();
    await fetchAndRenderHospitals();
    document.getElementById("pat-hosp-filter-btn")?.addEventListener("click", fetchAndRenderHospitals);
  },

  async loadDoctorsPanel() {
    await loadDoctorFilters();
    await fetchAndRenderDoctors();
    document.getElementById("pat-doc-filter-btn")?.addEventListener("click", fetchAndRenderDoctors);
  },

  async loadAppointmentsPanel(historyOnly = false) {
    const target = document.getElementById(historyOnly ? "pat-history-table" : "pat-appts-table");
    renderLoading(target, "Loading appointments...");
    try {
      const appts = await ApiClient.get("/api/appointments");
      const filtered = historyOnly
        ? appts.filter((a) => ["completed", "cancelled", "rejected", "no_show", "rescheduled"].includes(a.status))
        : appts;

      if (!filtered.length) {
        renderEmpty(target, historyOnly ? "No past appointments" : "No appointments found", "Use Book Appointment to schedule your visit.");
        return;
      }

      target.innerHTML = `
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Code</th><th>Date &amp; Time</th><th>Hospital</th><th>Doctor</th><th>Type</th><th>Status</th><th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${filtered.map((a) => `
                <tr>
                  <td class="fw-600">${escapeHtml(a.appointment_code)}</td>
                  <td>${escapeHtml(a.appointment_date)}<br><span class="text-xs text-muted">${escapeHtml(a.start_time.slice(0, 5))}</span></td>
                  <td>${escapeHtml(a.hospital_name)}<br><span class="text-xs text-muted">${escapeHtml(a.department_name || "")}</span></td>
                  <td>${escapeHtml(a.doctor_name)}</td>
                  <td>${escapeHtml(a.consultation_type.replace("_", " "))}</td>
                  <td>${statusBadge(a.status)}</td>
                  <td>
                    <div class="flex gap-2 flex-wrap">
                      ${a.consultation_type === "online" && ["pending", "confirmed"].includes(a.status) ? `<a href="/pages/teleconsultation.html?appointment_id=${a.id}" class="btn btn-sm btn-primary">Join Video / Audio</a>` : ""}
                      ${["confirmed"].includes(a.status) && !a.queue_token_number ? `<button class="btn btn-sm btn-success pat-checkin-btn" data-id="${a.id}">Check In</button>` : ""}
                      ${a.queue_token_number ? `<span class="badge badge-blue">${escapeHtml(a.queue_token_number)}</span>` : ""}
                      ${["pending", "confirmed"].includes(a.status) ? `
                        <button class="btn btn-sm btn-outline pat-resched-btn" data-id="${a.id}">Reschedule</button>
                        <button class="btn btn-sm btn-danger pat-cancel-btn" data-id="${a.id}">Cancel</button>
                      ` : ""}
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      `;

      target.querySelectorAll(".pat-cancel-btn").forEach((btn) => {
        btn.addEventListener("click", () =>
          cancelAppointmentWithConfirm(Number(btn.getAttribute("data-id")), () => this.loadAppointmentsPanel(historyOnly))
        );
      });
      target.querySelectorAll(".pat-resched-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          const appt = filtered.find((x) => x.id === Number(btn.getAttribute("data-id")));
          if (appt) openRescheduleModal(appt, () => this.loadAppointmentsPanel(historyOnly));
        });
      });
      target.querySelectorAll(".pat-checkin-btn").forEach((btn) => {
        btn.addEventListener("click", () =>
          QueueModule.checkIn(Number(btn.getAttribute("data-id")), () => this.loadAppointmentsPanel(historyOnly))
        );
      });
    } catch (err) {
      renderError(target, err.message);
    }
  },

  async loadRecordsPanel() {
    const consultBox = document.getElementById("pat-consult-records");
    const docsBox = document.getElementById("pat-uploaded-docs");
    renderLoading(consultBox, "Loading consultation notes...");
    renderLoading(docsBox, "Loading medical documents...");
    try {
      const [consults, docs] = await Promise.all([
        ApiClient.get("/api/medical-records/consultations"),
        ApiClient.get("/api/medical-records/documents"),
      ]);

      consultBox.innerHTML = consults.length
        ? consults.map((c) => `
          <div class="card mb-2">
            <div class="card-body">
              <div class="flex-between mb-1">
                <strong>${escapeHtml(c.doctor_name)} &bull; ${escapeHtml(c.hospital_name)}</strong>
                <span class="text-xs text-muted">${new Date(c.created_at).toLocaleDateString()}</span>
              </div>
              <div class="text-sm"><strong>Chief Complaint:</strong> ${escapeHtml(c.chief_complaint || "-")}</div>
              <div class="text-sm mt-1"><strong>Notes:</strong> ${escapeHtml(c.clinical_notes)}</div>
              ${c.diagnosis_summary ? `<div class="text-sm mt-1"><strong>Summary:</strong> ${escapeHtml(c.diagnosis_summary)}</div>` : ""}
              ${c.follow_up_instructions ? `<div class="text-xs text-muted mt-1"><strong>Follow-up:</strong> ${escapeHtml(c.follow_up_instructions)}</div>` : ""}
            </div>
          </div>
        `).join("")
        : `<div class="state-box">No consultation records yet.</div>`;

      docsBox.innerHTML = docs.length
        ? docs.map((d) => `
          <div class="card mb-2">
            <div class="card-body flex-between">
              <div>
                <div class="fw-700 text-sm">${escapeHtml(d.title)} <span class="badge badge-blue">${escapeHtml(d.document_type.replace("_", " "))}</span></div>
                <div class="text-xs text-muted">${escapeHtml(d.file_name)} (${(d.file_size_bytes / 1024).toFixed(1)} KB)</div>
              </div>
              <div class="flex gap-2">
                <button class="btn btn-sm btn-outline doc-dl-btn" data-id="${d.id}" data-name="${escapeHtml(d.file_name)}">Download</button>
                <button class="btn btn-sm btn-danger doc-del-btn" data-id="${d.id}">Delete</button>
              </div>
            </div>
          </div>
        `).join("")
        : `<div class="state-box">No uploaded medical documents.</div>`;

      docsBox.querySelectorAll(".doc-dl-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await ApiClient.downloadFile(`/api/medical-records/documents/${b.getAttribute("data-id")}/download`, b.getAttribute("data-name"));
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      docsBox.querySelectorAll(".doc-del-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          const ok = await confirmDialog("Delete Document", "Remove this uploaded document permanently?", "Delete", true);
          if (!ok) return;
          await ApiClient.delete(`/api/medical-records/documents/${b.getAttribute("data-id")}`);
          showToast("Document deleted.", "success");
          this.loadRecordsPanel();
        });
      });
    } catch (err) {
      renderError(consultBox, err.message);
    }
  },

  async loadPrescriptionsPanel() {
    const box = document.getElementById("pat-prescriptions-box");
    renderLoading(box, "Loading prescriptions...");
    try {
      const list = await ApiClient.get("/api/prescriptions");
      if (!list.length) {
        renderEmpty(box, "No prescriptions available", "Prescriptions issued after consultations appear here.");
        return;
      }
      box.innerHTML = list.map((rx) => `
        <div class="card mb-3">
          <div class="card-body">
            <div class="flex-between mb-2">
              <div>
                <strong style="color:var(--primary);">${escapeHtml(rx.prescription_code)}</strong>
                <div class="text-sm fw-600">${escapeHtml(rx.doctor_name)} (${escapeHtml(rx.doctor_specialization || "")}) &bull; ${escapeHtml(rx.hospital_name)}</div>
                <div class="text-xs text-muted">Issued: ${escapeHtml(rx.issued_date)}</div>
              </div>
              <button class="btn btn-primary btn-sm rx-pdf-btn" data-id="${rx.id}" data-code="${escapeHtml(rx.prescription_code)}">Download PDF</button>
            </div>
            <div class="table-wrap">
              <table class="data-table">
                <thead><tr><th>Medicine</th><th>Dosage</th><th>Frequency</th><th>Duration</th><th>Instructions</th></tr></thead>
                <tbody>
                  ${rx.items.map((it) => `<tr><td>${escapeHtml(it.medicine_name)}</td><td>${escapeHtml(it.dosage)}</td><td>${escapeHtml(it.frequency)}</td><td>${escapeHtml(it.duration)}</td><td>${escapeHtml(it.instructions || "-")}</td></tr>`).join("")}
                </tbody>
              </table>
            </div>
            ${rx.doctor_notes ? `<div class="text-sm text-muted mt-2"><strong>Doctor Notes:</strong> ${escapeHtml(rx.doctor_notes)}</div>` : ""}
          </div>
        </div>
      `).join("");

      box.querySelectorAll(".rx-pdf-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await ApiClient.downloadFile(`/api/prescriptions/${b.getAttribute("data-id")}/pdf`, `${b.getAttribute("data-code")}.pdf`);
            showToast("Prescription PDF downloaded.", "success");
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadProfilePanel() {
    const form = document.getElementById("pat-profile-form");
    if (!form) return;
    try {
      const p = await ApiClient.get("/api/patients/me/profile");
      form.full_name.value = p.full_name || "";
      form.phone.value = p.phone || "";
      form.date_of_birth.value = p.date_of_birth || "";
      form.gender.value = p.gender || "";
      form.blood_group.value = p.blood_group || "";
      form.address.value = p.address || "";
      form.allergies.value = p.allergies || "";
      form.chronic_conditions.value = p.chronic_conditions || "";
    } catch (err) {
      showToast(err.message, "error");
    }
  },

  bindForms() {
    document.getElementById("pat-upload-doc-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const form = e.target;
      const fd = new FormData(form);
      try {
        await ApiClient.post("/api/medical-records/documents", fd);
        showToast("Medical document uploaded securely.", "success");
        form.reset();
        this.loadRecordsPanel();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("pat-profile-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const form = e.target;
      try {
        const updated = await ApiClient.put("/api/patients/me/profile", {
          full_name: form.full_name.value,
          phone: form.phone.value,
          date_of_birth: form.date_of_birth.value || null,
          gender: form.gender.value || null,
          blood_group: form.blood_group.value || null,
          address: form.address.value || null,
          allergies: form.allergies.value || null,
          chronic_conditions: form.chronic_conditions.value || null,
        });
        document.getElementById("topbar-user-name").textContent = updated.full_name;
        showToast("Patient profile updated.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  },
};
