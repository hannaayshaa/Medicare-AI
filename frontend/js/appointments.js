/**
 * Appointment Booking Wizard (12-Step Flow), Smart Recommendations & Appointment Actions.
 */
const BookingWizard = {
  state: {
    hospitalId: null,
    hospitalName: "",
    departmentId: null,
    departmentName: "",
    doctorId: null,
    doctorName: "",
    consultationFee: 0,
    consultationType: "in_person",
    selectedDate: new Date().toISOString().slice(0, 10),
    slotId: null,
    slotLabel: "",
  },
  hospitals: [],
  doctors: [],
  slots: [],
  calendar: null,

  async init() {
    const user = ApiClient.getUser();
    const authBanner = document.getElementById("booking-auth-banner");
    if (authBanner && (!user || user.role !== "patient")) {
      authBanner.innerHTML = `
        <div class="card mb-4" style="border-color:#93c5fd;background:#ebf4ff;">
          <div class="card-body flex-between flex-wrap">
            <div>
              <strong>Sign in as a Patient to confirm your booking.</strong>
              <div class="text-sm text-muted">You can explore hospitals, doctors, and smart slot recommendations right now.</div>
            </div>
            <a href="/pages/login.html?next=${encodeURIComponent(window.location.pathname + window.location.search)}" class="btn btn-primary btn-sm">Patient Login</a>
          </div>
        </div>
      `;
    }

    const qs = new URLSearchParams(window.location.search);
    if (qs.get("hospital_id")) this.state.hospitalId = Number(qs.get("hospital_id"));
    if (qs.get("doctor_id")) this.state.doctorId = Number(qs.get("doctor_id"));
    if (qs.get("slot_id")) this.state.slotId = Number(qs.get("slot_id"));

    await this.loadHospitals();
    this.initCalendar();
    this.bindEvents();
    await this.runRecommendations();
  },

  async loadHospitals() {
    const hospSel = document.getElementById("bk-hospital");
    const recHospSel = document.getElementById("rec-hospital");
    try {
      this.hospitals = await ApiClient.get("/api/hospitals");
      [hospSel, recHospSel].forEach((sel) => {
        if (!sel) return;
        this.hospitals.forEach((h) => {
          const opt = document.createElement("option");
          opt.value = h.id;
          opt.textContent = `${h.name} (${h.city})`;
          sel.appendChild(opt);
        });
      });

      const depts = await ApiClient.get("/api/departments/unique-names");
      const recDeptSel = document.getElementById("rec-department");
      if (recDeptSel) {
        depts.forEach((d) => {
          const opt = document.createElement("option");
          opt.value = d;
          opt.textContent = d;
          recDeptSel.appendChild(opt);
        });
      }

      if (this.state.hospitalId && hospSel) {
        hospSel.value = String(this.state.hospitalId);
        await this.onHospitalChange();
      } else if (this.state.doctorId) {
        const doc = await ApiClient.get(`/api/doctors/${this.state.doctorId}`);
        if (doc.hospitals && doc.hospitals[0]) {
          this.state.hospitalId = doc.hospitals[0].hospital_id;
          if (hospSel) hospSel.value = String(this.state.hospitalId);
          await this.onHospitalChange();
        }
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  },

  async onHospitalChange() {
    const hospSel = document.getElementById("bk-hospital");
    const deptSel = document.getElementById("bk-department");
    const docSel = document.getElementById("bk-doctor");
    const hid = Number(hospSel.value || 0);
    this.state.hospitalId = hid || null;
    const hObj = this.hospitals.find((h) => h.id === hid);
    this.state.hospitalName = hObj ? hObj.name : "";

    deptSel.innerHTML = `<option value="">All Departments</option>`;
    docSel.innerHTML = `<option value="">Select Doctor</option>`;
    if (!hid) return;

    try {
      const depts = await ApiClient.get(`/api/departments?hospital_id=${hid}`);
      depts.forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d.id;
        opt.textContent = d.name;
        deptSel.appendChild(opt);
      });
      await this.onDepartmentChange();
    } catch (err) {
      showToast(err.message, "error");
    }
  },

  async onDepartmentChange() {
    const deptSel = document.getElementById("bk-department");
    const docSel = document.getElementById("bk-doctor");
    const did = Number(deptSel.value || 0);
    this.state.departmentId = did || null;
    this.state.departmentName = did ? deptSel.options[deptSel.selectedIndex].textContent : "";

    docSel.innerHTML = `<option value="">Select Doctor</option>`;
    if (!this.state.hospitalId) return;

    try {
      let url = `/api/doctors?hospital_id=${this.state.hospitalId}`;
      if (did) url += `&department_id=${did}`;
      this.doctors = await ApiClient.get(url);
      this.doctors.forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d.id;
        opt.textContent = `${d.full_name} (${d.specialization})`;
        docSel.appendChild(opt);
      });
      if (this.state.doctorId && this.doctors.some((d) => d.id === this.state.doctorId)) {
        docSel.value = String(this.state.doctorId);
        await this.onDoctorChange();
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  },

  async onDoctorChange() {
    const docSel = document.getElementById("bk-doctor");
    const docId = Number(docSel.value || 0);
    this.state.doctorId = docId || null;
    const dObj = this.doctors.find((d) => d.id === docId);
    if (dObj) {
      this.state.doctorName = dObj.full_name;
      const assoc = (dObj.hospitals || []).find((h) => h.hospital_id === this.state.hospitalId);
      this.state.consultationFee = assoc && assoc.consultation_fee != null ? assoc.consultation_fee : dObj.consultation_fee;
      if (!this.state.departmentId && assoc && assoc.department_id) {
        this.state.departmentId = assoc.department_id;
        this.state.departmentName = assoc.department_name || dObj.specialization;
      }
    }
    await this.loadDoctorSlots();
    this.updateSummary();
  },

  initCalendar() {
    const calEl = document.getElementById("bk-calendar");
    if (!calEl) return;
    const today = new Date().toISOString().slice(0, 10);
    this.calendar = new MediCalendar(calEl, {
      selectedDate: this.state.selectedDate,
      minDate: today,
      onSelect: async (isoDate) => {
        this.state.selectedDate = isoDate;
        this.state.slotId = null;
        this.state.slotLabel = "";
        await this.renderSlotsForDate(isoDate);
        this.updateSummary();
      },
    });
  },

  async loadDoctorSlots() {
    const slotsContainer = document.getElementById("bk-slots");
    if (!this.state.doctorId || !this.state.hospitalId) {
      if (slotsContainer) renderEmpty(slotsContainer, "Select a hospital and doctor", "Available appointment slots will appear here.");
      return;
    }
    renderLoading(slotsContainer, "Fetching real-time slot availability...");
    try {
      this.slots = await ApiClient.get(
        `/api/doctors/${this.state.doctorId}/slots?hospital_id=${this.state.hospitalId}&consultation_type=${this.state.consultationType}`
      );
      const datesWithSlots = [...new Set(this.slots.map((s) => s.slot_date))];
      if (this.calendar) {
        this.calendar.setEventDates(datesWithSlots);
      }
      if (this.state.slotId) {
        const pre = this.slots.find((s) => s.id === this.state.slotId);
        if (pre) {
          this.state.selectedDate = pre.slot_date;
          this.state.slotLabel = `${pre.start_time.slice(0, 5)} - ${pre.end_time.slice(0, 5)}`;
          if (this.calendar) {
            this.calendar.selectedDate = pre.slot_date;
            this.calendar.render();
          }
        }
      } else if (datesWithSlots.length && !datesWithSlots.includes(this.state.selectedDate)) {
        this.state.selectedDate = datesWithSlots[0];
        if (this.calendar) {
          this.calendar.selectedDate = this.state.selectedDate;
          this.calendar.render();
        }
      }
      await this.renderSlotsForDate(this.state.selectedDate);
    } catch (err) {
      renderError(slotsContainer, err.message);
    }
  },

  async renderSlotsForDate(isoDate) {
    const slotsContainer = document.getElementById("bk-slots");
    if (!slotsContainer) return;
    const daySlots = this.slots.filter((s) => s.slot_date === isoDate);
    if (!daySlots.length) {
      renderEmpty(slotsContainer, `No open slots on ${isoDate}`, "Dates with a blue dot on the calendar have open slots.");
      return;
    }
    slotsContainer.innerHTML = `<div class="slot-grid">${daySlots.map((s) => `
      <button type="button" class="slot-btn ${this.state.slotId === s.id ? "active" : ""}" data-slot-id="${s.id}" data-slot-label="${escapeHtml(s.start_time.slice(0, 5))} - ${escapeHtml(s.end_time.slice(0, 5))}">
        ${escapeHtml(s.start_time.slice(0, 5))} - ${escapeHtml(s.end_time.slice(0, 5))}
      </button>
    `).join("")}</div>`;

    slotsContainer.querySelectorAll("[data-slot-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.slotId = Number(btn.getAttribute("data-slot-id"));
        this.state.slotLabel = btn.getAttribute("data-slot-label");
        slotsContainer.querySelectorAll(".slot-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        this.updateSummary();
      });
    });
  },

  updateSummary() {
    const sumEl = document.getElementById("bk-summary");
    if (!sumEl) return;
    sumEl.innerHTML = `
      <div style="display:grid;gap:8px;" class="text-sm">
        <div class="flex-between"><span class="text-muted">Hospital:</span><strong>${escapeHtml(this.state.hospitalName || "Not selected")}</strong></div>
        <div class="flex-between"><span class="text-muted">Department:</span><strong>${escapeHtml(this.state.departmentName || "General")}</strong></div>
        <div class="flex-between"><span class="text-muted">Doctor:</span><strong>${escapeHtml(this.state.doctorName || "Not selected")}</strong></div>
        <div class="flex-between"><span class="text-muted">Consultation Type:</span><strong>${escapeHtml(this.state.consultationType.replace("_", " "))}</strong></div>
        <div class="flex-between"><span class="text-muted">Date:</span><strong>${escapeHtml(this.state.selectedDate)}</strong></div>
        <div class="flex-between"><span class="text-muted">Time Slot:</span><strong>${escapeHtml(this.state.slotLabel || "Not selected")}</strong></div>
        <div class="flex-between"><span class="text-muted">Consultation Fee:</span><strong>&#8377;${Number(this.state.consultationFee || 0).toFixed(0)}</strong></div>
      </div>
    `;
  },

  async runRecommendations() {
    const recBox = document.getElementById("rec-results");
    if (!recBox) return;
    renderLoading(recBox, "Finding best matching doctors & slots...");

    const payload = {
      department_name: document.getElementById("rec-department")?.value || null,
      hospital_id: Number(document.getElementById("rec-hospital")?.value || 0) || null,
      preferred_date: document.getElementById("rec-date")?.value || null,
      preferred_time_window: document.getElementById("rec-time")?.value || "any",
      consultation_type: document.getElementById("rec-type")?.value || "in_person",
    };

    try {
      const items = await ApiClient.post("/api/appointments/recommendations", payload);
      if (!items.length) {
        renderEmpty(recBox, "No matching recommendations found", "Try broadening your department or hospital filters.");
        return;
      }
      recBox.innerHTML = `<div class="grid-2">${items.slice(0, 4).map((r) => `
        <div class="card">
          <div class="card-body">
            <div class="flex-between mb-1">
              <span class="badge badge-blue">${escapeHtml(r.department_name || r.specialization)}</span>
              <span class="badge badge-green">Match ${r.match_score}%</span>
            </div>
            <div class="fw-700">${escapeHtml(r.doctor_name)}</div>
            <div class="text-xs text-muted mb-2">${escapeHtml(r.hospital_name)} (${escapeHtml(r.hospital_city)}) &bull; &#8377;${r.consultation_fee}</div>
            <p class="text-xs text-muted mb-2">${escapeHtml(r.explanation)}</p>
            ${r.earliest_slot ? `
              <button type="button" class="btn btn-primary btn-sm rec-apply-btn"
                data-hid="${r.hospital_id}" data-did="${r.doctor_id}" data-dept="${r.department_id || ""}"
                data-slot="${r.earliest_slot.id}" data-date="${r.earliest_slot.slot_date}">
                Select ${escapeHtml(r.earliest_slot.slot_date)} ${escapeHtml(r.earliest_slot.start_time.slice(0, 5))}
              </button>
            ` : ""}
          </div>
        </div>
      `).join("")}</div>`;

      recBox.querySelectorAll(".rec-apply-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const hid = Number(btn.getAttribute("data-hid"));
          const did = Number(btn.getAttribute("data-did"));
          const slotId = Number(btn.getAttribute("data-slot"));
          this.state.hospitalId = hid;
          this.state.doctorId = did;
          this.state.slotId = slotId;
          document.getElementById("bk-hospital").value = String(hid);
          await this.onHospitalChange();
          document.getElementById("bk-doctor").value = String(did);
          await this.onDoctorChange();
          document.getElementById("bk-wizard-card").scrollIntoView({ behavior: "smooth" });
          showToast("Recommended doctor and slot selected!", "success");
        });
      });
    } catch (err) {
      renderError(recBox, err.message);
    }
  },

  bindEvents() {
    document.getElementById("bk-hospital")?.addEventListener("change", () => this.onHospitalChange());
    document.getElementById("bk-department")?.addEventListener("change", () => this.onDepartmentChange());
    document.getElementById("bk-doctor")?.addEventListener("change", () => this.onDoctorChange());
    document.getElementById("bk-type")?.addEventListener("change", (e) => {
      this.state.consultationType = e.target.value;
      this.state.slotId = null;
      this.loadDoctorSlots();
      this.updateSummary();
    });
    document.getElementById("rec-search-btn")?.addEventListener("click", () => this.runRecommendations());

    document.getElementById("bk-confirm-btn")?.addEventListener("click", async () => {
      const user = ApiClient.getUser();
      if (!user || user.role !== "patient") {
        showToast("Please log in as a patient to book an appointment.", "warning");
        window.location.href = `/pages/login.html?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
        return;
      }
      if (!this.state.hospitalId || !this.state.doctorId || !this.state.slotId) {
        showToast("Please select a hospital, doctor, date, and available time slot.", "warning");
        return;
      }
      const btn = document.getElementById("bk-confirm-btn");
      btn.disabled = true;
      btn.textContent = "Confirming...";
      try {
        const appt = await ApiClient.post("/api/appointments", {
          hospital_id: this.state.hospitalId,
          department_id: this.state.departmentId,
          doctor_id: this.state.doctorId,
          slot_id: this.state.slotId,
          consultation_type: this.state.consultationType,
          reason: document.getElementById("bk-reason")?.value?.trim() || null,
          symptoms_summary: document.getElementById("bk-symptoms")?.value?.trim() || null,
        });
        showToast("Appointment request submitted! Awaiting hospital approval.", "success");
        const confBox = document.getElementById("bk-confirmation-panel");
        confBox.style.display = "block";
        confBox.innerHTML = `
          <div class="card" style="border-color:#93c5fd;background:#eff6ff;">
            <div class="card-body">
              <h2 style="color:#0f2a4a;margin-bottom:8px;">Appointment Submitted — Pending Hospital Approval</h2>
              <p class="mb-3">Your unique Appointment ID is <strong>${escapeHtml(appt.appointment_code)}</strong>. <strong>${escapeHtml(appt.hospital_name)}</strong> has been notified and will approve your appointment shortly.</p>
              <div class="text-sm" style="display:grid;gap:4px;">
                <div><strong>Hospital:</strong> ${escapeHtml(appt.hospital_name)}</div>
                <div><strong>Department:</strong> ${escapeHtml(appt.department_name || "General")}</div>
                <div><strong>Doctor:</strong> ${escapeHtml(appt.doctor_name)}</div>
                <div><strong>Date &amp; Time:</strong> ${escapeHtml(appt.appointment_date)} at ${escapeHtml(appt.start_time.slice(0, 5))}</div>
                <div><strong>Type:</strong> ${escapeHtml(appt.consultation_type)} &bull; <strong>Status:</strong> ${statusBadge(appt.status)}</div>
              </div>
              <div class="flex gap-2 mt-4">
                <a href="/pages/patient-dashboard.html" class="btn btn-primary btn-sm">Go to Patient Dashboard</a>
                <a href="/pages/appointments.html" class="btn btn-outline btn-sm">Manage Appointments</a>
              </div>
            </div>
          </div>
        `;
        confBox.scrollIntoView({ behavior: "smooth" });
        await this.loadDoctorSlots();
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "Confirm Appointment";
      }
    });
  },
};

async function cancelAppointmentWithConfirm(appointmentId, onDone) {
  const ok = await confirmDialog(
    "Cancel Appointment",
    "Are you sure you want to cancel this appointment? The slot will be released for other patients.",
    "Yes, Cancel Appointment",
    true
  );
  if (!ok) return;
  try {
    await ApiClient.post(`/api/appointments/${appointmentId}/cancel`, {
      cancellation_reason: "Cancelled by user",
    });
    showToast("Appointment cancelled and slot released.", "success");
    if (onDone) onDone();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function openRescheduleModal(appt, onDone) {
  let modal = document.getElementById("mc-reschedule-modal");
  if (!modal) {
    modal = document.createElement("div");
    modal.id = "mc-reschedule-modal";
    modal.className = "modal-backdrop";
    modal.innerHTML = `
      <div class="modal-card">
        <div class="modal-header">
          <h3>Reschedule Appointment</h3>
          <button id="rs-close" class="btn btn-sm btn-secondary">&times;</button>
        </div>
        <div id="rs-info" class="text-sm text-muted mb-3"></div>
        <div class="form-group mb-3">
          <label class="form-label">Select New Available Slot</label>
          <select id="rs-slot-select" class="form-control"></select>
        </div>
        <div class="flex" style="justify-content:flex-end;gap:10px;">
          <button id="rs-cancel" class="btn btn-outline">Close</button>
          <button id="rs-submit" class="btn btn-primary">Confirm Reschedule</button>
        </div>
      </div>
    `;
    document.body.appendChild(modal);
  }

  modal.querySelector("#rs-info").textContent =
    `${appt.appointment_code} — ${appt.doctor_name} at ${appt.hospital_name}`;
  const sel = modal.querySelector("#rs-slot-select");
  sel.innerHTML = `<option value="">Loading available slots...</option>`;
  modal.classList.add("open");

  const close = () => modal.classList.remove("open");
  modal.querySelector("#rs-close").onclick = close;
  modal.querySelector("#rs-cancel").onclick = close;

  try {
    const slots = await ApiClient.get(
      `/api/doctors/${appt.doctor_id}/slots?hospital_id=${appt.hospital_id}`
    );
    if (!slots.length) {
      sel.innerHTML = `<option value="">No open slots available</option>`;
    } else {
      sel.innerHTML = slots
        .map((s) => `<option value="${s.id}">${s.slot_date} (${s.start_time.slice(0, 5)} - ${s.end_time.slice(0, 5)})</option>`)
        .join("");
    }
  } catch (err) {
    showToast(err.message, "error");
  }

  modal.querySelector("#rs-submit").onclick = async () => {
    const newSlotId = Number(sel.value || 0);
    if (!newSlotId) {
      showToast("Please choose an available slot.", "warning");
      return;
    }
    try {
      await ApiClient.post(`/api/appointments/${appt.id}/reschedule`, {
        new_slot_id: newSlotId,
        reason: "Rescheduled by user",
      });
      showToast("Appointment rescheduled successfully!", "success");
      close();
      if (onDone) onDone();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
}
