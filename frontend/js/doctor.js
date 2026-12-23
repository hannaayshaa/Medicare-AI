/**
 * Doctor Dashboard Controller.
 */
const DoctorDashboard = {
  user: null,
  profile: null,
  appointments: [],

  async init() {
    this.user = AuthService.requireAuth(["doctor"]);
    if (!this.user) return;
    document.getElementById("topbar-user-name").textContent = this.user.full_name;
    this.setupNavigation();
    this.bindForms();
    await this.loadOverview();
  },

  setupNavigation() {
    const items = document.querySelectorAll(".sidebar-item[data-panel]");
    const panels = document.querySelectorAll(".dash-panel");
    const sidebar = document.getElementById("dash-sidebar");

    const activate = async (key) => {
      items.forEach((b) => b.classList.toggle("active", b.getAttribute("data-panel") === key));
      panels.forEach((p) => p.classList.toggle("active", p.id === `panel-${key}`));
      if (sidebar) sidebar.classList.remove("open");

      if (key === "overview") await this.loadOverview();
      else if (key === "appointments") await this.loadAppointments();
      else if (key === "calendar") await this.loadCalendarPanel();
      else if (key === "patients") await this.loadPatientsPanel();
      else if (key === "consultations") await this.loadConsultationsPanel();
      else if (key === "prescriptions") await this.loadPrescriptionsPanel();
      else if (key === "availability") await this.loadAvailabilityPanel();
      else if (key === "queue") await this.loadQueuePanel();
      else if (key === "notifications") await NotificationModule.loadNotifications(document.getElementById("doc-notifications-box"));
      else if (key === "profile") await this.loadProfilePanel();
    };

    items.forEach((b) => b.addEventListener("click", () => activate(b.getAttribute("data-panel"))));
    document.getElementById("sidebar-toggle-btn")?.addEventListener("click", () => sidebar?.classList.toggle("open"));
    document.getElementById("sidebar-logout-btn")?.addEventListener("click", () => AuthService.logout());
  },

  async ensureProfile() {
    if (!this.profile) {
      this.profile = await ApiClient.get("/api/doctors/me/profile");
    }
    return this.profile;
  },

  async loadOverview() {
    try {
      await this.ensureProfile();
      this.appointments = await ApiClient.get("/api/appointments");
      const today = new Date().toISOString().slice(0, 10);

      document.getElementById("doc-kpi-today").textContent = this.appointments.filter((a) => a.appointment_date === today).length;
      document.getElementById("doc-kpi-upcoming").textContent = this.appointments.filter((a) => ["pending", "confirmed"].includes(a.status) && a.appointment_date >= today).length;
      document.getElementById("doc-kpi-completed").textContent = this.appointments.filter((a) => a.status === "completed").length;
      document.getElementById("doc-kpi-cancelled").textContent = this.appointments.filter((a) => a.status === "cancelled").length;

      const statusBanner = document.getElementById("doc-approval-banner");
      if (this.profile.approval_status !== "approved") {
        statusBanner.innerHTML = `<div class="card mb-3" style="border-color:#fde68a;background:#fffbeb;"><div class="card-body"><strong>Account Pending Approval:</strong> Your doctor profile is awaiting verification by your Hospital Administrator before becoming publicly bookable.</div></div>`;
      } else {
        statusBanner.innerHTML = "";
      }

      const todayList = this.appointments.filter((a) => a.appointment_date === today);
      const box = document.getElementById("doc-today-list");
      box.innerHTML = todayList.length
        ? todayList.map((a) => `
          <div style="padding:12px;border:1px solid var(--border);border-radius:10px;margin-bottom:10px;">
            <div class="flex-between">
              <strong>${escapeHtml(a.patient_name)} (${escapeHtml(a.appointment_code)})</strong>
              ${statusBadge(a.status)}
            </div>
            <div class="text-xs text-muted">${escapeHtml(a.hospital_name)} &bull; ${escapeHtml(a.start_time.slice(0, 5))} &bull; ${escapeHtml(a.consultation_type)}</div>
          </div>
        `).join("")
        : `<div class="state-box">No appointments scheduled for today.</div>`;
    } catch (err) {
      showToast(err.message, "error");
    }
  },

  async loadAppointments() {
    const target = document.getElementById("doc-appts-table");
    renderLoading(target, "Loading appointments...");
    try {
      this.appointments = await ApiClient.get("/api/appointments");
      if (!this.appointments.length) {
        renderEmpty(target, "No appointments yet", "Your scheduled consultations will appear here.");
        return;
      }
      target.innerHTML = `
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Code</th><th>Patient</th><th>Hospital</th><th>Date &amp; Time</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${this.appointments.map((a) => `
                <tr>
                  <td class="fw-600">${escapeHtml(a.appointment_code)}</td>
                  <td>${escapeHtml(a.patient_name)}<br><span class="text-xs text-muted">${escapeHtml(a.reason || "")}</span></td>
                  <td>${escapeHtml(a.hospital_name)}</td>
                  <td>${escapeHtml(a.appointment_date)} ${escapeHtml(a.start_time.slice(0, 5))}</td>
                  <td>${statusBadge(a.status)}</td>
                  <td>
                    <div class="flex gap-2 flex-wrap">
                      ${a.consultation_type === "online" && ["pending", "confirmed"].includes(a.status) ? `<a href="/pages/teleconsultation.html?appointment_id=${a.id}" class="btn btn-sm btn-secondary">Start Video / Audio</a>` : ""}
                      ${a.status === "pending" ? `<button class="btn btn-sm btn-success doc-status-btn" data-id="${a.id}" data-status="confirmed">Accept</button><button class="btn btn-sm btn-danger doc-status-btn" data-id="${a.id}" data-status="rejected">Reject</button>` : ""}
                      ${["confirmed", "rescheduled"].includes(a.status) ? `<button class="btn btn-sm btn-primary doc-consult-open" data-id="${a.id}">Consult / Notes</button><button class="btn btn-sm btn-outline doc-rx-open" data-id="${a.id}">Prescribe</button>` : ""}
                      ${a.status === "completed" && !a.has_prescription ? `<button class="btn btn-sm btn-outline doc-rx-open" data-id="${a.id}">Prescribe</button>` : ""}
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      `;

      target.querySelectorAll(".doc-status-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.patch(`/api/appointments/${b.getAttribute("data-id")}/status`, {
            status: b.getAttribute("data-status"),
          });
          showToast("Appointment status updated.", "success");
          this.loadAppointments();
        });
      });

      target.querySelectorAll(".doc-consult-open").forEach((b) => {
        b.addEventListener("click", () => {
          document.getElementById("consult-appt-id").value = b.getAttribute("data-id");
          document.querySelector('[data-panel="consultations"]').click();
        });
      });
      target.querySelectorAll(".doc-rx-open").forEach((b) => {
        b.addEventListener("click", () => {
          document.getElementById("rx-appt-id").value = b.getAttribute("data-id");
          document.querySelector('[data-panel="prescriptions"]').click();
        });
      });
    } catch (err) {
      renderError(target, err.message);
    }
  },

  async loadCalendarPanel() {
    const appts = await ApiClient.get("/api/appointments");
    const listBox = document.getElementById("doc-cal-day-list");
    const renderDay = (iso) => {
      const dayItems = appts.filter((a) => a.appointment_date === iso);
      listBox.innerHTML = dayItems.length
        ? dayItems.map((a) => `<div style="padding:10px;border:1px solid var(--border);border-radius:8px;margin-bottom:8px;"><strong>${escapeHtml(a.start_time.slice(0, 5))} - ${escapeHtml(a.patient_name)}</strong> (${escapeHtml(a.hospital_name)}) ${statusBadge(a.status)}</div>`).join("")
        : `<div class="state-box">No appointments on ${escapeHtml(iso)}.</div>`;
    };
    const today = new Date().toISOString().slice(0, 10);
    new MediCalendar("#doc-calendar-widget", {
      selectedDate: today,
      eventDates: appts.map((a) => a.appointment_date),
      onSelect: renderDay,
    });
    renderDay(today);
  },

  async loadPatientsPanel() {
    const box = document.getElementById("doc-patients-table");
    renderLoading(box, "Loading authorized patients...");
    try {
      const pats = await ApiClient.get("/api/patients/doctor/my-patients");
      if (!pats.length) {
        renderEmpty(box, "No patients yet", "Patients who book appointments with you appear here.");
        return;
      }
      box.innerHTML = `
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Name</th><th>Gender / Blood</th><th>Allergies</th><th>Chronic Conditions</th><th>Records</th></tr></thead>
            <tbody>
              ${pats.map((p) => `
                <tr>
                  <td class="fw-600">${escapeHtml(p.full_name)}<br><span class="text-xs text-muted">${escapeHtml(p.phone || "")}</span></td>
                  <td>${escapeHtml(p.gender || "-")} / ${escapeHtml(p.blood_group || "-")}</td>
                  <td>${escapeHtml(p.allergies || "None")}</td>
                  <td>${escapeHtml(p.chronic_conditions || "None")}</td>
                  <td><button class="btn btn-sm btn-outline view-pat-rec-btn" data-id="${p.id}" data-name="${escapeHtml(p.full_name)}">View History</button></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
        <div id="doc-pat-history-drawer" class="mt-4"></div>
      `;

      box.querySelectorAll(".view-pat-rec-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          const pid = b.getAttribute("data-id");
          const pname = b.getAttribute("data-name");
          const drawer = document.getElementById("doc-pat-history-drawer");
          renderLoading(drawer, `Loading authorized medical history for ${pname}...`);
          try {
            const [records, docs] = await Promise.all([
              ApiClient.get(`/api/medical-records/consultations?patient_id=${pid}`),
              ApiClient.get(`/api/medical-records/documents?patient_id=${pid}`),
            ]);
            drawer.innerHTML = `
              <div class="card">
                <div class="card-body">
                  <h3>Authorized History: ${escapeHtml(pname)}</h3>
                  <p class="text-xs text-muted mb-3">Access is audit logged for patient privacy.</p>
                  <div class="grid-2">
                    <div>
                      <h4 class="mb-2">Consultation Notes (${records.length})</h4>
                      ${records.map((r) => `<div class="text-sm mb-2" style="padding:8px;background:#f8fbff;border-radius:8px;"><strong>${escapeHtml(r.diagnosis_summary || "Consultation")}</strong><div class="text-xs text-muted">${escapeHtml(r.clinical_notes)}</div></div>`).join("") || "<p class='text-xs text-muted'>None</p>"}
                    </div>
                    <div>
                      <h4 class="mb-2">Uploaded Documents (${docs.length})</h4>
                      ${docs.map((d) => `<div class="flex-between text-sm mb-2"><span>${escapeHtml(d.title)}</span><button class="btn btn-sm btn-outline doc-pat-dl" data-id="${d.id}" data-name="${escapeHtml(d.file_name)}">Download</button></div>`).join("") || "<p class='text-xs text-muted'>None</p>"}
                    </div>
                  </div>
                </div>
              </div>
            `;
            drawer.querySelectorAll(".doc-pat-dl").forEach((dbtn) => {
              dbtn.addEventListener("click", () => ApiClient.downloadFile(`/api/medical-records/documents/${dbtn.getAttribute("data-id")}/download`, dbtn.getAttribute("data-name")));
            });
          } catch (err) {
            renderError(drawer, err.message);
          }
        });
      });
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadConsultationsPanel() {
    const listBox = document.getElementById("doc-consultations-list");
    renderLoading(listBox, "Loading consultation records...");
    try {
      const recs = await ApiClient.get("/api/medical-records/consultations");
      listBox.innerHTML = recs.length
        ? recs.map((r) => `<div class="card mb-2"><div class="card-body"><strong>${escapeHtml(r.patient_name)} (${escapeHtml(r.appointment_code || "")})</strong> &bull; <span class="text-xs text-muted">${escapeHtml(r.hospital_name)}</span><div class="text-sm mt-1">${escapeHtml(r.clinical_notes)}</div></div></div>`).join("")
        : `<div class="state-box">No consultation records saved yet.</div>`;
    } catch (err) {
      renderError(listBox, err.message);
    }
  },

  async loadPrescriptionsPanel() {
    const listBox = document.getElementById("doc-prescriptions-list");
    renderLoading(listBox, "Loading issued prescriptions...");
    try {
      const list = await ApiClient.get("/api/prescriptions");
      listBox.innerHTML = list.length
        ? list.map((rx) => `<div class="card mb-2"><div class="card-body flex-between"><div><strong>${escapeHtml(rx.prescription_code)}</strong> — ${escapeHtml(rx.patient_name)}<div class="text-xs text-muted">${escapeHtml(rx.hospital_name)} &bull; ${escapeHtml(rx.issued_date)}</div></div><button class="btn btn-sm btn-outline doc-rx-pdf" data-id="${rx.id}" data-code="${escapeHtml(rx.prescription_code)}">PDF</button></div></div>`).join("")
        : `<div class="state-box">No prescriptions issued yet.</div>`;
      listBox.querySelectorAll(".doc-rx-pdf").forEach((b) => {
        b.addEventListener("click", () => ApiClient.downloadFile(`/api/prescriptions/${b.getAttribute("data-id")}/pdf`, `${b.getAttribute("data-code")}.pdf`));
      });
    } catch (err) {
      renderError(listBox, err.message);
    }
  },

  async loadAvailabilityPanel() {
    await this.ensureProfile();
    const hospSels = [document.getElementById("avail-hospital-id"), document.getElementById("block-hospital-id")];
    hospSels.forEach((sel) => {
      if (!sel) return;
      sel.innerHTML = (this.profile.hospitals || [])
        .map((h) => `<option value="${h.hospital_id}">${escapeHtml(h.hospital_name)}</option>`)
        .join("");
    });

    const listBox = document.getElementById("doc-avail-list");
    const rows = await ApiClient.get("/api/doctors/me/availability");
    const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    listBox.innerHTML = rows.length
      ? rows.map((r) => `
        <div class="card mb-2">
          <div class="card-body flex-between" style="padding:12px 16px;">
            <div>
              <strong>${escapeHtml(r.hospital_name || "Hospital")}</strong>
              <span class="badge ${r.is_blocked ? "badge-red" : "badge-green"}">${r.is_blocked ? "Blocked" : "Active"}</span>
              <div class="text-xs text-muted">
                ${r.specific_date ? "Date: " + escapeHtml(r.specific_date) : "Every " + days[r.day_of_week || 0]}
                &bull; ${escapeHtml(r.start_time.slice(0, 5))} - ${escapeHtml(r.end_time.slice(0, 5))}
                (${r.slot_duration_minutes} min slots)
              </div>
            </div>
          </div>
        </div>
      `).join("")
      : `<div class="state-box">No availability rules added yet.</div>`;
  },

  async loadQueuePanel() {
    await this.ensureProfile();
    const hospSel = document.getElementById("doc-queue-hosp");
    if (hospSel && !hospSel.options.length) {
      hospSel.innerHTML = (this.profile.hospitals || [])
        .map((h) => `<option value="${h.hospital_id}">${escapeHtml(h.hospital_name)}</option>`)
        .join("");
    }
    const hid = Number(hospSel?.value || (this.profile.hospitals[0]?.hospital_id || 0));
    const box = document.getElementById("doc-queue-board");
    if (!hid) {
      renderEmpty(box, "No approved hospital association");
      return;
    }

    const renderSnapshot = (snap) => {
      if (!snap.tokens || !snap.tokens.length) {
        renderEmpty(box, "Queue is currently empty for today", "Checked-in patients appear here automatically.");
        return;
      }
      box.innerHTML = `
        <div class="flex-between mb-3">
          <div>Currently Serving: <strong>${escapeHtml(snap.currently_serving_token || "None")}</strong> &bull; Waiting: <strong>${snap.waiting_count}</strong></div>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Token</th><th>Patient</th><th>Status</th><th>Pos</th><th>Controls</th></tr></thead>
            <tbody>
              ${snap.tokens.map((t) => `
                <tr>
                  <td class="fw-700">${escapeHtml(t.token_number)}</td>
                  <td>${escapeHtml(t.patient_name)}<br><span class="text-xs text-muted">${escapeHtml(t.appointment_code)}</span></td>
                  <td>${statusBadge(t.status)}</td>
                  <td>${t.position || "-"}</td>
                  <td>
                    <div class="flex gap-2 flex-wrap">
                      ${["waiting", "called"].includes(t.status) ? `<button class="btn btn-sm btn-primary q-act-btn" data-id="${t.id}" data-status="in_consultation">Start Consultation</button>` : ""}
                      ${["called", "in_consultation"].includes(t.status) ? `<button class="btn btn-sm btn-success q-act-btn" data-id="${t.id}" data-status="completed">Complete</button>` : ""}
                      ${["waiting", "called"].includes(t.status) ? `<button class="btn btn-sm btn-secondary q-act-btn" data-id="${t.id}" data-status="skipped">Skip</button>` : ""}
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      `;
      box.querySelectorAll(".q-act-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.patch(`/api/queue/tokens/${b.getAttribute("data-id")}/status`, {
            status: b.getAttribute("data-status"),
          });
          this.loadQueuePanel();
        });
      });
    };

    try {
      const snap = await ApiClient.get(`/api/queue/doctor?hospital_id=${hid}`);
      renderSnapshot(snap);
      QueueModule.connectWebSocket(hid, this.profile.id, renderSnapshot);
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadProfilePanel() {
    const p = await this.ensureProfile();
    const form = document.getElementById("doc-profile-form");
    form.full_name.value = p.full_name || "";
    form.phone.value = p.phone || "";
    form.specialization.value = p.specialization || "";
    form.qualifications.value = p.qualifications || "";
    form.experience_years.value = p.experience_years || 0;
    form.consultation_fee.value = p.consultation_fee || 500;
    form.bio.value = p.bio || "";
  },

  bindForms() {
    document.getElementById("doc-consult-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/medical-records/consultations", {
          appointment_id: Number(f.appointment_id.value),
          chief_complaint: f.chief_complaint.value,
          clinical_notes: f.clinical_notes.value,
          diagnosis_summary: f.diagnosis_summary.value,
          follow_up_instructions: f.follow_up_instructions.value,
          mark_completed: f.mark_completed.checked,
        });
        showToast("Consultation record saved!", "success");
        f.reset();
        this.loadConsultationsPanel();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("doc-rx-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/prescriptions", {
          appointment_id: Number(f.appointment_id.value),
          doctor_notes: f.doctor_notes.value,
          items: [
            {
              medicine_name: f.medicine_name.value,
              dosage: f.dosage.value,
              frequency: f.frequency.value,
              duration: f.duration.value,
              instructions: f.instructions.value,
            },
          ],
        });
        showToast("Prescription created and patient notified!", "success");
        f.reset();
        this.loadPrescriptionsPanel();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("doc-avail-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/doctors/me/availability", {
          hospital_id: Number(f.hospital_id.value),
          day_of_week: Number(f.day_of_week.value),
          start_time: f.start_time.value + ":00",
          end_time: f.end_time.value + ":00",
          slot_duration_minutes: Number(f.slot_duration_minutes.value),
          consultation_type: f.consultation_type.value,
          generate_days_ahead: 14,
        });
        showToast("Schedule added & 14 days of appointment slots generated!", "success");
        this.loadAvailabilityPanel();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("doc-block-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/doctors/me/block-date", {
          hospital_id: Number(f.hospital_id.value),
          block_date: f.block_date.value,
          reason: f.reason.value || "Unavailable",
        });
        showToast("Date blocked successfully.", "success");
        this.loadAvailabilityPanel();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("doc-call-next-btn")?.addEventListener("click", async () => {
      const hid = Number(document.getElementById("doc-queue-hosp")?.value || 0);
      if (!hid) return;
      try {
        const tok = await ApiClient.post(`/api/queue/call-next?hospital_id=${hid}`, {});
        showToast(`Called token ${tok.token_number}`, "success");
        this.loadQueuePanel();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("doc-queue-hosp")?.addEventListener("change", () => this.loadQueuePanel());

    document.getElementById("doc-profile-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        const updated = await ApiClient.put("/api/doctors/me/profile", {
          full_name: f.full_name.value,
          phone: f.phone.value,
          specialization: f.specialization.value,
          qualifications: f.qualifications.value,
          experience_years: Number(f.experience_years.value),
          consultation_fee: Number(f.consultation_fee.value),
          bio: f.bio.value,
        });
        this.profile = updated;
        document.getElementById("topbar-user-name").textContent = updated.full_name;
        showToast("Doctor profile updated!", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  },
};
