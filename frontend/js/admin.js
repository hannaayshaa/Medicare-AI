/**
 * Hospital Admin Dashboard & Platform Admin Dashboard Controllers.
 */
const HospitalAdminDashboard = {
  user: null,
  hospital: null,

  async init() {
    this.user = AuthService.requireAuth(["hospital_admin"]);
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
      else if (key === "hospital-profile") await this.loadHospitalProfile();
      else if (key === "departments") await this.loadDepartments();
      else if (key === "doctors") await this.loadDoctors();
      else if (key === "patients") await this.loadPatients();
      else if (key === "appointments") await this.loadAppointments();
      else if (key === "queue") await this.loadQueue();
      else if (key === "beds") await this.loadBeds();
      else if (key === "pharmacy") await this.loadPharmacy();
      else if (key === "labs") await this.loadLabs();
      else if (key === "teleconsult") await this.loadTeleconsultAndEmergency();
      else if (key === "activity") await this.loadActivity();
      else if (key === "analytics") await this.loadAnalytics();
      else if (key === "notifications") await NotificationModule.loadNotifications(document.getElementById("ha-notifications-box"));
    };

    items.forEach((b) => b.addEventListener("click", () => activate(b.getAttribute("data-panel"))));
    document.getElementById("sidebar-toggle-btn")?.addEventListener("click", () => sidebar?.classList.toggle("open"));
    document.getElementById("sidebar-logout-btn")?.addEventListener("click", () => AuthService.logout());
  },

  async ensureHospital() {
    this.hospital = await ApiClient.get("/api/hospitals/my-hospital");
    document.getElementById("ha-hospital-badge").textContent = this.hospital.name;
    return this.hospital;
  },

  async loadOverview() {
    try {
      const h = await this.ensureHospital();
      const [analytics, doctors, appts] = await Promise.all([
        ApiClient.get("/api/analytics/hospital"),
        ApiClient.get(`/api/doctors/hospital/${h.id}/manage`),
        ApiClient.get("/api/appointments"),
      ]);
      const s = analytics.summary;
      document.getElementById("ha-kpi-appts").textContent = s.total_appointments;
      document.getElementById("ha-kpi-today").textContent = s.daily_appointments;
      document.getElementById("ha-kpi-doctors").textContent = doctors.length;
      document.getElementById("ha-kpi-depts").textContent = (h.departments || []).length;

      const pendingDocs = doctors.filter((d) => d.approval_status === "pending");
      const pendBox = document.getElementById("ha-pending-docs");
      pendBox.innerHTML = pendingDocs.length
        ? pendingDocs.map((d) => `
          <div class="flex-between" style="padding:10px;border:1px solid var(--border);border-radius:8px;margin-bottom:8px;">
            <div><strong>${escapeHtml(d.full_name)}</strong> (${escapeHtml(d.specialization)})</div>
            <button class="btn btn-sm btn-success ha-approve-doc" data-id="${d.id}">Approve</button>
          </div>
        `).join("")
        : `<div class="text-sm text-muted">No pending doctor verifications.</div>`;

      pendBox.querySelectorAll(".ha-approve-doc").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.post(`/api/doctors/${b.getAttribute("data-id")}/hospital/${h.id}/approve`, {});
          showToast("Doctor approved and now publicly bookable.", "success");
          this.loadOverview();
        });
      });

      const recentBox = document.getElementById("ha-recent-appts");
      recentBox.innerHTML = appts.slice(0, 6).map((a) => `
        <div class="flex-between flex-wrap" style="padding:10px 0;border-bottom:1px solid #eef2f7;gap:8px;">
          <div>
            <strong class="text-sm">${escapeHtml(a.appointment_code)}</strong> — ${escapeHtml(a.patient_name)}
            <div class="text-xs text-muted">${escapeHtml(a.patient_email || "")} &bull; ${escapeHtml(a.doctor_name)} &bull; ${escapeHtml(a.appointment_date)} ${escapeHtml(a.start_time.slice(0, 5))}</div>
          </div>
          <div class="flex gap-2" style="align-items:center;">
            ${statusBadge(a.status)}
            ${a.status === "pending" ? `
              <button class="btn btn-sm btn-success ha-ov-appr" data-id="${a.id}">Approve</button>
              <button class="btn btn-sm btn-danger ha-ov-rej" data-id="${a.id}">Reject</button>
            ` : ""}
          </div>
        </div>
      `).join("") || `<div class="text-sm text-muted">No appointments recorded yet.</div>`;

      recentBox.querySelectorAll(".ha-ov-appr").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.patch(`/api/appointments/${b.getAttribute("data-id")}/status`, { status: "confirmed" });
          showToast("Appointment approved! Patient notified.", "success");
          this.loadOverview();
        });
      });
      recentBox.querySelectorAll(".ha-ov-rej").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.patch(`/api/appointments/${b.getAttribute("data-id")}/status`, { status: "rejected" });
          showToast("Appointment declined and slot released.", "warning");
          this.loadOverview();
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  },

  async loadHospitalProfile() {
    const h = await this.ensureHospital();
    const f = document.getElementById("ha-hosp-form");
    f.name.value = h.name || "";
    f.city.value = h.city || "";
    f.state.value = h.state || "";
    f.address.value = h.address || "";
    f.phone.value = h.phone || "";
    f.email.value = h.email || "";
    f.description.value = h.description || "";
    f.facilities.value = (h.facilities || []).join(", ");
  },

  async loadDepartments() {
    const h = await this.ensureHospital();
    const box = document.getElementById("ha-depts-list");
    renderLoading(box, "Loading departments...");
    try {
      const depts = await ApiClient.get(`/api/departments?hospital_id=${h.id}`);
      box.innerHTML = depts.length
        ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Department</th><th>Description</th><th>Doctors</th><th>Actions</th></tr></thead><tbody>
          ${depts.map((d) => `
            <tr>
              <td class="fw-700">${escapeHtml(d.name)}</td>
              <td>${escapeHtml(d.description || "-")}</td>
              <td>${d.doctor_count}</td>
              <td><button class="btn btn-sm btn-danger ha-del-dept" data-id="${d.id}">Remove</button></td>
            </tr>
          `).join("")}
        </tbody></table></div>`
        : `<div class="state-box">No departments configured.</div>`;

      box.querySelectorAll(".ha-del-dept").forEach((b) => {
        b.addEventListener("click", async () => {
          const ok = await confirmDialog("Remove Department", "Remove this department if it has no upcoming appointments?", "Remove", true);
          if (!ok) return;
          try {
            await ApiClient.delete(`/api/departments/${b.getAttribute("data-id")}`);
            showToast("Department removed.", "success");
            this.loadDepartments();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadDoctors() {
    const h = await this.ensureHospital();
    const deptSel = document.getElementById("ha-doc-dept-select");
    if (deptSel) {
      deptSel.innerHTML = (h.departments || []).map((d) => `<option value="${d.id}">${escapeHtml(d.name)}</option>`).join("");
    }
    const box = document.getElementById("ha-doctors-table");
    renderLoading(box, "Loading hospital doctors...");
    try {
      const docs = await ApiClient.get(`/api/doctors/hospital/${h.id}/manage`);
      box.innerHTML = docs.length
        ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Name</th><th>Specialization</th><th>Fee</th><th>Status</th><th>Actions</th></tr></thead><tbody>
          ${docs.map((d) => `
            <tr>
              <td class="fw-600">${escapeHtml(d.full_name)}<br><span class="text-xs text-muted">${escapeHtml(d.email)}</span></td>
              <td>${escapeHtml(d.specialization)}</td>
              <td>&#8377;${d.consultation_fee}</td>
              <td>${statusBadge(d.approval_status)}</td>
              <td>
                <div class="flex gap-2">
                  ${d.approval_status !== "approved" ? `<button class="btn btn-sm btn-success ha-doc-appr" data-id="${d.id}">Approve</button>` : ""}
                  ${d.approval_status !== "rejected" ? `<button class="btn btn-sm btn-danger ha-doc-rej" data-id="${d.id}">Suspend</button>` : ""}
                </div>
              </td>
            </tr>
          `).join("")}
        </tbody></table></div>`
        : `<div class="state-box">No doctors affiliated yet.</div>`;

      box.querySelectorAll(".ha-doc-appr").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.post(`/api/doctors/${b.getAttribute("data-id")}/hospital/${h.id}/approve`, {});
          showToast("Doctor approved!", "success");
          this.loadDoctors();
        });
      });
      box.querySelectorAll(".ha-doc-rej").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.post(`/api/doctors/${b.getAttribute("data-id")}/hospital/${h.id}/reject`, {});
          showToast("Doctor rejected/suspended.", "warning");
          this.loadDoctors();
        });
      });
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadPatients() {
    const box = document.getElementById("ha-patients-table");
    renderLoading(box, "Loading hospital patients...");
    try {
      const pats = await ApiClient.get("/api/patients/hospital/list");
      box.innerHTML = pats.length
        ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Patient Name</th><th>Email</th><th>Phone</th><th>Gender</th><th>Address</th><th>Registered On</th></tr></thead><tbody>
          ${pats.map((p) => `<tr><td class="fw-600">${escapeHtml(p.full_name)}</td><td>${escapeHtml(p.email)}</td><td>${escapeHtml(p.phone || "-")}</td><td>${escapeHtml(p.gender || "-")}</td><td>${escapeHtml(p.address || "-")}</td><td>${new Date(p.created_at).toLocaleDateString()}</td></tr>`).join("")}
        </tbody></table></div>`
        : `<div class="state-box">No patients have booked at this hospital yet.</div>`;
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadAppointments() {
    const box = document.getElementById("ha-appts-table");
    renderLoading(box, "Loading hospital appointments...");
    try {
      const appts = await ApiClient.get("/api/appointments");
      box.innerHTML = appts.length
        ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Code</th><th>Patient Details</th><th>Doctor</th><th>Date &amp; Time</th><th>Status</th><th>Action</th></tr></thead><tbody>
          ${appts.map((a) => `
            <tr>
              <td class="fw-600">${escapeHtml(a.appointment_code)}</td>
              <td><div class="fw-600">${escapeHtml(a.patient_name)}</div><div class="text-xs text-muted">${escapeHtml(a.patient_email || "")} &bull; ${escapeHtml(a.patient_phone || "")}</div></td>
              <td>${escapeHtml(a.doctor_name)}</td>
              <td>${escapeHtml(a.appointment_date)} ${escapeHtml(a.start_time.slice(0, 5))}</td>
              <td>${statusBadge(a.status)}</td>
              <td>
                <div class="flex gap-2 flex-wrap">
                  ${a.status === "pending" ? `<button class="btn btn-sm btn-success ha-appr-appt" data-id="${a.id}">Approve</button><button class="btn btn-sm btn-danger ha-rej-appt" data-id="${a.id}">Reject</button>` : ""}
                  ${["pending", "confirmed"].includes(a.status) ? `<button class="btn btn-sm btn-outline ha-cancel-appt" data-id="${a.id}">Cancel</button>` : ""}
                </div>
              </td>
            </tr>
          `).join("")}
        </tbody></table></div>`
        : `<div class="state-box">No appointments yet.</div>`;
      box.querySelectorAll(".ha-appr-appt").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.patch(`/api/appointments/${b.getAttribute("data-id")}/status`, { status: "confirmed" });
          showToast("Appointment approved! Patient notified.", "success");
          this.loadAppointments();
        });
      });
      box.querySelectorAll(".ha-rej-appt").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.patch(`/api/appointments/${b.getAttribute("data-id")}/status`, { status: "rejected" });
          showToast("Appointment rejected and slot released.", "warning");
          this.loadAppointments();
        });
      });
      box.querySelectorAll(".ha-cancel-appt").forEach((b) => {
        b.addEventListener("click", () => cancelAppointmentWithConfirm(Number(b.getAttribute("data-id")), () => this.loadAppointments()));
      });
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadQueue() {
    const box = document.getElementById("ha-queue-box");
    renderLoading(box, "Loading hospital queue...");
    try {
      const snap = await ApiClient.get("/api/queue/doctor");
      box.innerHTML = snap.tokens.length
        ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Token</th><th>Doctor</th><th>Patient</th><th>Status</th><th>Pos</th></tr></thead><tbody>
          ${snap.tokens.map((t) => `<tr><td class="fw-700">${escapeHtml(t.token_number)}</td><td>${escapeHtml(t.doctor_name)}</td><td>${escapeHtml(t.patient_name)}</td><td>${statusBadge(t.status)}</td><td>${t.position || "-"}</td></tr>`).join("")}
        </tbody></table></div>`
        : `<div class="state-box">No queue tokens issued today.</div>`;
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadBeds() {
    const h = await this.ensureHospital();
    const dSel = document.getElementById("ha-bed-dept-select");
    if (dSel) {
      dSel.innerHTML = `<option value="">Hospital-Wide</option>` + (h.departments || []).map((d) => `<option value="${d.id}">${escapeHtml(d.name)}</option>`).join("");
    }
    const box = document.getElementById("ha-beds-table");
    renderLoading(box, "Loading hospital wards...");
    const data = await ApiClient.get(`/api/beds?hospital_id=${h.id}`);
    const wards = data.department_wards || [];
    box.innerHTML = wards.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Ward</th><th>Department</th><th>Cat</th><th>Total</th><th>Available</th><th>Occupied</th><th>Reserved</th><th>Save</th></tr></thead><tbody>
        ${wards.map((w) => `
          <tr>
            <td class="fw-600">${escapeHtml(w.ward_name)}</td>
            <td>${escapeHtml(w.department_name)}</td>
            <td><span class="badge ${w.bed_category === "icu" ? "badge-red" : "badge-blue"}">${escapeHtml(w.bed_category.toUpperCase())}</span></td>
            <td><input type="number" class="form-control bed-tot" data-id="${w.id}" value="${w.total_beds}" style="width:74px;" /></td>
            <td><input type="number" class="form-control bed-avail" data-id="${w.id}" value="${w.available_beds}" style="width:74px;" /></td>
            <td><input type="number" class="form-control bed-occ" data-id="${w.id}" value="${w.occupied_beds}" style="width:74px;" /></td>
            <td><input type="number" class="form-control bed-res" data-id="${w.id}" value="${w.reserved_beds}" style="width:74px;" /></td>
            <td><button class="btn btn-sm btn-primary ha-save-bed" data-id="${w.id}">Update</button></td>
          </tr>
        `).join("")}
      </tbody></table></div>`
      : `<div class="state-box">No wards configured yet.</div>`;

    box.querySelectorAll(".ha-save-bed").forEach((b) => {
      b.addEventListener("click", async () => {
        const id = b.getAttribute("data-id");
        try {
          await ApiClient.put(`/api/beds/${id}`, {
            total_beds: Number(box.querySelector(`.bed-tot[data-id="${id}"]`).value),
            available_beds: Number(box.querySelector(`.bed-avail[data-id="${id}"]`).value),
            occupied_beds: Number(box.querySelector(`.bed-occ[data-id="${id}"]`).value),
            reserved_beds: Number(box.querySelector(`.bed-res[data-id="${id}"]`).value),
          });
          showToast("Bed availability updated!", "success");
          this.loadBeds();
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  },

  async loadPharmacy() {
    const h = await this.ensureHospital();
    const box = document.getElementById("ha-pharmacy-orders");
    const medBox = document.getElementById("ha-pharmacy-meds");
    renderLoading(box, "Loading pharmacy orders & inventory...");
    const [orders, meds] = await Promise.all([
      ApiClient.get("/api/pharmacy/orders"),
      ApiClient.get(`/api/pharmacy/medicines?hospital_id=${h.id}`),
    ]);
    box.innerHTML = orders.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Order</th><th>Patient</th><th>Items</th><th>Total</th><th>Status</th><th>Update</th></tr></thead><tbody>
        ${orders.map((o) => `
          <tr>
            <td class="fw-700">${escapeHtml(o.order_code)}</td>
            <td>${escapeHtml(o.patient_name)}<br><span class="text-xs text-muted">${escapeHtml(o.contact_phone)}</span></td>
            <td class="text-xs">${o.items.map((i) => `${escapeHtml(i.medicine_name)} x${i.quantity}`).join(", ")}</td>
            <td>&#8377;${o.total_amount}</td>
            <td>${statusBadge(o.status)}</td>
            <td>
              <select class="form-control ha-ph-status" data-id="${o.id}" style="min-width:130px;">
                ${["pending", "confirmed", "preparing", "dispatched", "delivered", "cancelled"].map((s) => `<option value="${s}" ${o.status === s ? "selected" : ""}>${s}</option>`).join("")}
              </select>
            </td>
          </tr>
        `).join("")}
      </tbody></table></div>`
      : `<div class="state-box">No pharmacy orders for your hospital yet.</div>`;

    box.querySelectorAll(".ha-ph-status").forEach((sel) => {
      sel.addEventListener("change", async () => {
        await ApiClient.patch(`/api/pharmacy/orders/${sel.getAttribute("data-id")}/status`, { status: sel.value });
        showToast("Order status updated!", "success");
        this.loadPharmacy();
      });
    });

    if (medBox) {
      medBox.innerHTML = meds.length
        ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Medicine</th><th>Generic</th><th>Form</th><th>Price</th><th>Stock</th></tr></thead><tbody>
          ${meds.map((m) => `<tr><td class="fw-600">${escapeHtml(m.name)}</td><td>${escapeHtml(m.generic_name || "-")}</td><td>${escapeHtml(m.dosage_form || "-")}</td><td>&#8377;${m.unit_price}</td><td><span class="badge ${m.is_available ? "badge-green" : "badge-red"}">${m.stock_quantity}</span></td></tr>`).join("")}
        </tbody></table></div>`
        : `<div class="state-box">No medicines added yet.</div>`;
    }
  },

  async loadLabs() {
    const h = await this.ensureHospital();
    const box = document.getElementById("ha-lab-bookings");
    const testsBox = document.getElementById("ha-lab-tests");
    renderLoading(box, "Loading laboratory bookings & tests...");
    const [list, tests] = await Promise.all([
      ApiClient.get("/api/labs/bookings"),
      ApiClient.get(`/api/labs/tests?hospital_id=${h.id}`),
    ]);
    box.innerHTML = list.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Code</th><th>Patient</th><th>Test</th><th>Date</th><th>Status</th><th>Reports</th></tr></thead><tbody>
        ${list.map((b) => `
          <tr>
            <td class="fw-700">${escapeHtml(b.booking_code)}</td>
            <td>${escapeHtml(b.patient_name)}</td>
            <td>${escapeHtml(b.lab_test_name)}</td>
            <td>${escapeHtml(b.appointment_date)} (${escapeHtml(b.time_slot)})</td>
            <td>
              <select class="form-control ha-lab-status" data-id="${b.id}" style="min-width:140px;">
                ${["booked", "sample_collected", "processing", "report_ready", "cancelled"].map((s) => `<option value="${s}" ${b.status === s ? "selected" : ""}>${s.replace("_", " ")}</option>`).join("")}
              </select>
            </td>
            <td>
              <div class="flex gap-2 flex-wrap">
                ${b.has_report ? `<button class="btn btn-sm btn-primary ha-lab-dl" data-id="${b.id}" data-name="${escapeHtml(b.report_file_name || "report.pdf")}">Download</button>` : ""}
                <label class="btn btn-sm btn-outline" style="cursor:pointer;">${b.has_report ? "Replace" : "Upload Report"}<input type="file" class="ha-lab-up" data-id="${b.id}" style="display:none;" /></label>
              </div>
            </td>
          </tr>
        `).join("")}
      </tbody></table></div>`
      : `<div class="state-box">No lab test bookings yet.</div>`;

    box.querySelectorAll(".ha-lab-status").forEach((sel) => {
      sel.addEventListener("change", async () => {
        await ApiClient.patch(`/api/labs/bookings/${sel.getAttribute("data-id")}/status`, { status: sel.value });
        showToast("Lab booking status updated!", "success");
        this.loadLabs();
      });
    });
    box.querySelectorAll(".ha-lab-dl").forEach((btn) => {
      btn.addEventListener("click", () => ApiClient.downloadFile(`/api/labs/bookings/${btn.getAttribute("data-id")}/report/download`, btn.getAttribute("data-name")));
    });
    box.querySelectorAll(".ha-lab-up").forEach((inp) => {
      inp.addEventListener("change", async () => {
        if (!inp.files.length) return;
        const fd = new FormData();
        fd.append("file", inp.files[0]);
        await ApiClient.post(`/api/labs/bookings/${inp.getAttribute("data-id")}/report`, fd);
        showToast("Lab report uploaded and patient notified!", "success");
        this.loadLabs();
      });
    });

    if (testsBox) {
      testsBox.innerHTML = tests.length
        ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Test Name</th><th>Category</th><th>Prep Instructions</th><th>Turnaround</th><th>Price</th></tr></thead><tbody>
          ${tests.map((t) => `<tr><td class="fw-600">${escapeHtml(t.name)}</td><td>${escapeHtml(t.category)}</td><td class="text-xs text-muted">${escapeHtml(t.preparation_instructions || "-")}</td><td>${t.turnaround_hours}h</td><td>&#8377;${t.price}</td></tr>`).join("")}
        </tbody></table></div>`
        : `<div class="state-box">No lab tests configured yet.</div>`;
    }
  },

  async loadTeleconsultAndEmergency() {
    const h = await this.ensureHospital();
    const tcBox = document.getElementById("ha-teleconsult-table");
    const emBox = document.getElementById("ha-emergency-box");
    renderLoading(tcBox, "Loading online video/audio consultations...");
    try {
      const [appts, em] = await Promise.all([
        ApiClient.get("/api/appointments"),
        ApiClient.get("/api/emergency/hospitals"),
      ]);
      const online = appts.filter((a) => a.consultation_type === "online");
      tcBox.innerHTML = online.length
        ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Code</th><th>Patient</th><th>Doctor</th><th>Date &amp; Time</th><th>Status</th></tr></thead><tbody>
          ${online.map((a) => `<tr><td class="fw-600">${escapeHtml(a.appointment_code)}</td><td>${escapeHtml(a.patient_name)}</td><td>${escapeHtml(a.doctor_name)}</td><td>${escapeHtml(a.appointment_date)} ${escapeHtml(a.start_time.slice(0, 5))}</td><td>${statusBadge(a.status)}</td></tr>`).join("")}
        </tbody></table></div>`
        : `<div class="state-box">No online video/audio consultations booked at this hospital yet.</div>`;

      const mine = (em.hospitals || []).find((x) => x.id === h.id);
      emBox.innerHTML = mine
        ? `<div class="text-sm" style="display:grid;gap:6px;">
            <div><strong>Emergency Direct Phone:</strong> <span style="color:#dc2626;font-weight:700;">${escapeHtml(mine.emergency_phone)}</span></div>
            <div><strong>General Beds Free:</strong> ${mine.general_beds_available} &bull; <strong>ICU Beds Free:</strong> ${mine.icu_beds_available}</div>
            <div><strong>24/7 Emergency Dept:</strong> Active (${escapeHtml(mine.address)})</div>
          </div>`
        : `<div class="state-box">Emergency department status active.</div>`;
    } catch (err) {
      renderError(tcBox, err.message);
    }
  },

  async loadActivity() {
    const box = document.getElementById("ha-activity-table");
    renderLoading(box, "Loading live hospital activity...");
    try {
      const logs = await ApiClient.get("/api/hospitals/my-hospital/activity");
      box.innerHTML = logs.length
        ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Time</th><th>Actor</th><th>Role</th><th>Action</th><th>Resource &amp; Details</th></tr></thead><tbody>
          ${logs.map((l) => `
            <tr>
              <td class="text-xs text-muted">${new Date(l.created_at).toLocaleString()}</td>
              <td class="fw-600">${escapeHtml(l.actor_name)}<br><span class="text-xs text-muted">${escapeHtml(l.actor_email || "")}</span></td>
              <td><span class="badge badge-blue">${escapeHtml((l.actor_role || "").replace("_", " "))}</span></td>
              <td class="fw-600">${escapeHtml(l.action.replace(/_/g, " "))}</td>
              <td class="text-xs text-muted">${escapeHtml(l.resource_type)} #${escapeHtml(l.resource_id || "-")} ${l.details ? "— " + escapeHtml(JSON.stringify(l.details)) : ""}</td>
            </tr>
          `).join("")}
        </tbody></table></div>`
        : `<div class="state-box">No hospital activity recorded yet.</div>`;
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadAnalytics() {
    const h = await this.ensureHospital();
    const deptSel = document.getElementById("ha-an-dept");
    if (deptSel && deptSel.options.length <= 1) {
      (h.departments || []).forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d.id;
        opt.textContent = d.name;
        deptSel.appendChild(opt);
      });
    }
    await AnalyticsModule.loadHospitalAnalytics({
      department_id: document.getElementById("ha-an-dept")?.value || null,
      start_date: document.getElementById("ha-an-start")?.value || null,
      end_date: document.getElementById("ha-an-end")?.value || null,
    });
  },

  bindForms() {
    document.getElementById("ha-hosp-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.put(`/api/hospitals/${this.hospital.id}`, {
          name: f.name.value,
          city: f.city.value,
          state: f.state.value,
          address: f.address.value,
          phone: f.phone.value,
          email: f.email.value,
          description: f.description.value,
          facilities: f.facilities.value.split(",").map((s) => s.trim()).filter(Boolean),
        });
        showToast("Hospital details updated!", "success");
        this.ensureHospital();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("ha-add-dept-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post(`/api/departments/hospital/${this.hospital.id}`, {
          name: f.name.value,
          description: f.description.value,
          consultation_fee_default: f.consultation_fee_default.value ? Number(f.consultation_fee_default.value) : null,
        });
        showToast("Department added!", "success");
        f.reset();
        this.loadDepartments();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("ha-add-doc-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post(`/api/doctors/hospital/${this.hospital.id}/create`, {
          full_name: f.full_name.value,
          email: f.email.value,
          phone: f.phone.value,
          password: f.password.value,
          specialization: f.specialization.value,
          qualifications: f.qualifications.value,
          experience_years: Number(f.experience_years.value || 1),
          department_id: Number(f.department_id.value),
          consultation_fee: Number(f.consultation_fee.value || 500),
          auto_approve: true,
        });
        showToast("Doctor created and approved!", "success");
        f.reset();
        this.loadDoctors();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("ha-add-bed-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/beds", {
          hospital_id: this.hospital.id,
          department_id: f.department_id.value ? Number(f.department_id.value) : null,
          ward_name: f.ward_name.value,
          bed_category: f.bed_category.value,
          total_beds: Number(f.total_beds.value),
          available_beds: Number(f.available_beds.value),
          occupied_beds: Number(f.occupied_beds.value),
          reserved_beds: Number(f.reserved_beds.value || 0),
        });
        showToast("Bed ward added!", "success");
        f.reset();
        this.loadBeds();
      } catch (err) { showToast(err.message, "error"); }
    });

    document.getElementById("ha-add-med-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/pharmacy/medicines", {
          hospital_id: this.hospital.id,
          name: f.name.value,
          generic_name: f.generic_name.value || null,
          category: f.category.value || null,
          dosage_form: f.dosage_form.value || null,
          unit_price: Number(f.unit_price.value),
          stock_quantity: Number(f.stock_quantity.value),
        });
        showToast("Medicine added to hospital pharmacy!", "success");
        f.reset();
        this.loadPharmacy();
      } catch (err) { showToast(err.message, "error"); }
    });

    document.getElementById("ha-add-lab-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/labs/tests", {
          hospital_id: this.hospital.id,
          name: f.name.value,
          category: f.category.value,
          price: Number(f.price.value),
          turnaround_hours: Number(f.turnaround_hours.value || 12),
          preparation_instructions: f.preparation_instructions.value || null,
        });
        showToast("Laboratory test added!", "success");
        f.reset();
        this.loadLabs();
      } catch (err) { showToast(err.message, "error"); }
    });

    document.getElementById("ha-refresh-activity-btn")?.addEventListener("click", () => this.loadActivity());
    document.getElementById("ha-an-apply-btn")?.addEventListener("click", () => this.loadAnalytics());
    document.getElementById("ha-export-csv-btn")?.addEventListener("click", async () => {
      try {
        await ApiClient.downloadFile("/api/analytics/export-csv", "hospital_appointments_report.csv");
        showToast("CSV report exported.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  },
};

const PlatformAdminDashboard = {
  user: null,

  async init() {
    this.user = AuthService.requireAuth(["platform_admin"]);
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
      else if (key === "hospitals") await this.loadHospitals();
      else if (key === "hospital-admins") await this.loadHospitalAdmins();
      else if (key === "users") await this.loadUsers();
      else if (key === "appointments") await this.loadAppointments();
      else if (key === "beds") await this.loadBeds();
      else if (key === "pharmacy") await this.loadPharmacy();
      else if (key === "labs") await this.loadLabs();
      else if (key === "teleconsult") await this.loadTeleconsult();
      else if (key === "emergency") await this.loadEmergency();
      else if (key === "activity") await this.loadActivity();
      else if (key === "analytics") await this.loadAnalytics();
      else if (key === "settings") await this.loadSettings();
    };

    items.forEach((b) => b.addEventListener("click", () => activate(b.getAttribute("data-panel"))));
    document.getElementById("sidebar-toggle-btn")?.addEventListener("click", () => sidebar?.classList.toggle("open"));
    document.getElementById("sidebar-logout-btn")?.addEventListener("click", () => AuthService.logout());
  },

  async loadOverview() {
    try {
      const ov = await ApiClient.get("/api/admin/overview");
      document.getElementById("pa-kpi-hospitals").textContent = ov.total_hospitals;
      document.getElementById("pa-kpi-active").textContent = ov.active_hospitals;
      document.getElementById("pa-kpi-pending").textContent = ov.pending_hospital_approvals;
      document.getElementById("pa-kpi-doctors").textContent = ov.total_doctors;
      document.getElementById("pa-kpi-patients").textContent = ov.total_patients;
      document.getElementById("pa-kpi-appts").textContent = ov.total_appointments;
      await AnalyticsModule.loadPlatformAnalytics();
    } catch (err) {
      showToast(err.message, "error");
    }
  },

  async loadHospitals() {
    const box = document.getElementById("pa-hospitals-table");
    renderLoading(box, "Loading all hospitals...");
    try {
      const list = await ApiClient.get("/api/admin/hospitals");
      box.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Name</th><th>City</th><th>Doctors</th><th>Status</th><th>Actions</th></tr></thead><tbody>
        ${list.map((h) => `
          <tr>
            <td class="fw-700">${escapeHtml(h.name)}<br><span class="text-xs text-muted">${escapeHtml(h.email)}</span></td>
            <td>${escapeHtml(h.city)}</td>
            <td>${h.doctor_count}</td>
            <td>${statusBadge(h.status)}</td>
            <td>
              <div class="flex gap-2">
                ${h.status !== "approved" ? `<button class="btn btn-sm btn-success pa-hosp-appr" data-id="${h.id}">Approve</button>` : ""}
                ${h.status !== "suspended" ? `<button class="btn btn-sm btn-danger pa-hosp-susp" data-id="${h.id}">Suspend</button>` : ""}
              </div>
            </td>
          </tr>
        `).join("")}
      </tbody></table></div>`;

      box.querySelectorAll(".pa-hosp-appr").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.post(`/api/admin/hospitals/${b.getAttribute("data-id")}/approve`, {});
          showToast("Hospital approved.", "success");
          this.loadHospitals();
        });
      });
      box.querySelectorAll(".pa-hosp-susp").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.post(`/api/admin/hospitals/${b.getAttribute("data-id")}/suspend`, {});
          showToast("Hospital suspended.", "warning");
          this.loadHospitals();
        });
      });
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadHospitalAdmins() {
    const [admins, hospitals] = await Promise.all([
      ApiClient.get("/api/admin/hospital-admins"),
      ApiClient.get("/api/admin/hospitals"),
    ]);
    const sel = document.getElementById("pa-ha-hosp-select");
    if (sel) {
      sel.innerHTML = hospitals.map((h) => `<option value="${h.id}">${escapeHtml(h.name)}</option>`).join("");
    }
    const box = document.getElementById("pa-ha-table");
    box.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Name</th><th>Email</th><th>Hospital</th><th>Title</th></tr></thead><tbody>
      ${admins.map((a) => `<tr><td class="fw-600">${escapeHtml(a.full_name)}</td><td>${escapeHtml(a.email)}</td><td>${escapeHtml(a.hospital_name)}</td><td>${escapeHtml(a.title)}</td></tr>`).join("")}
    </tbody></table></div>`;
  },

  async loadUsers() {
    const role = document.getElementById("pa-user-role-filter")?.value || "";
    const box = document.getElementById("pa-users-table");
    renderLoading(box, "Loading platform users...");
    try {
      const users = await ApiClient.get(`/api/admin/users${role ? "?role=" + role : ""}`);
      box.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Action</th></tr></thead><tbody>
        ${users.map((u) => `
          <tr>
            <td class="fw-600">${escapeHtml(u.full_name)}</td>
            <td>${escapeHtml(u.email)}</td>
            <td><span class="badge badge-blue">${escapeHtml(u.role.replace("_", " "))}</span></td>
            <td><span class="badge ${u.is_active ? "badge-green" : "badge-red"}">${u.is_active ? "Active" : "Suspended"}</span></td>
            <td>
              ${u.id !== this.user.id ? `<button class="btn btn-sm ${u.is_active ? "btn-danger" : "btn-success"} pa-toggle-user" data-id="${u.id}" data-active="${!u.is_active}">${u.is_active ? "Suspend" : "Activate"}</button>` : "You"}
            </td>
          </tr>
        `).join("")}
      </tbody></table></div>`;

      box.querySelectorAll(".pa-toggle-user").forEach((b) => {
        b.addEventListener("click", async () => {
          await ApiClient.patch(`/api/admin/users/${b.getAttribute("data-id")}/status`, {
            is_active: b.getAttribute("data-active") === "true",
          });
          showToast("User status updated.", "success");
          this.loadUsers();
        });
      });
    } catch (err) {
      renderError(box, err.message);
    }
  },

  async loadAppointments() {
    const box = document.getElementById("pa-appts-table");
    renderLoading(box, "Loading platform appointments...");
    const appts = await ApiClient.get("/api/admin/appointments");
    box.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Code</th><th>Hospital</th><th>Doctor</th><th>Patient</th><th>Date &amp; Time</th><th>Status</th><th>Action</th></tr></thead><tbody>
      ${appts.map((a) => `
        <tr>
          <td class="fw-600">${escapeHtml(a.appointment_code)}</td>
          <td>${escapeHtml(a.hospital_name)}</td>
          <td>${escapeHtml(a.doctor_name)}</td>
          <td><div class="fw-600">${escapeHtml(a.patient_name)}</div><div class="text-xs text-muted">${escapeHtml(a.patient_email || "")}</div></td>
          <td>${escapeHtml(a.appointment_date)} ${escapeHtml(a.start_time.slice(0, 5))}</td>
          <td>${statusBadge(a.status)}</td>
          <td>
            ${a.status === "pending" ? `<button class="btn btn-sm btn-success pa-appr-appt" data-id="${a.id}">Approve</button> <button class="btn btn-sm btn-danger pa-rej-appt" data-id="${a.id}">Reject</button>` : "-"}
          </td>
        </tr>
      `).join("")}
    </tbody></table></div>`;
    box.querySelectorAll(".pa-appr-appt").forEach((b) => {
      b.addEventListener("click", async () => {
        await ApiClient.patch(`/api/appointments/${b.getAttribute("data-id")}/status`, { status: "confirmed" });
        showToast("Appointment approved!", "success");
        this.loadAppointments();
      });
    });
    box.querySelectorAll(".pa-rej-appt").forEach((b) => {
      b.addEventListener("click", async () => {
        await ApiClient.patch(`/api/appointments/${b.getAttribute("data-id")}/status`, { status: "rejected" });
        showToast("Appointment declined.", "warning");
        this.loadAppointments();
      });
    });
  },

  async loadBeds() {
    const sumBox = document.getElementById("pa-beds-summary");
    const wardBox = document.getElementById("pa-beds-wards");
    renderLoading(sumBox, "Loading bed availability...");
    const data = await ApiClient.get("/api/beds");
    sumBox.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Hospital</th><th>City</th><th>General Free</th><th>ICU Free</th><th>Occupied</th><th>Reserved</th></tr></thead><tbody>
      ${(data.hospital_summaries || []).map((h) => `<tr><td class="fw-700">${escapeHtml(h.hospital_name)}</td><td>${escapeHtml(h.city)}</td><td><span class="badge badge-green">${h.general_available} / ${h.general_total}</span></td><td><span class="badge badge-blue">${h.icu_available} / ${h.icu_total}</span></td><td>${h.general_occupied + h.icu_occupied}</td><td>${h.general_reserved + h.icu_reserved}</td></tr>`).join("")}
    </tbody></table></div>`;
    const wards = data.department_wards || [];
    wardBox.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Hospital</th><th>Ward</th><th>Cat</th><th>Total</th><th>Avail</th><th>Occ</th><th>Res</th><th>Update</th></tr></thead><tbody>
      ${wards.map((w) => `<tr>
        <td class="fw-600">${escapeHtml(w.hospital_name)}</td><td>${escapeHtml(w.ward_name)}</td><td>${escapeHtml(w.bed_category.toUpperCase())}</td>
        <td><input type="number" class="form-control pa-btot" data-id="${w.id}" value="${w.total_beds}" style="width:70px;" /></td>
        <td><input type="number" class="form-control pa-bav" data-id="${w.id}" value="${w.available_beds}" style="width:70px;" /></td>
        <td><input type="number" class="form-control pa-bocc" data-id="${w.id}" value="${w.occupied_beds}" style="width:70px;" /></td>
        <td><input type="number" class="form-control pa-bres" data-id="${w.id}" value="${w.reserved_beds}" style="width:70px;" /></td>
        <td><button class="btn btn-sm btn-primary pa-bsave" data-id="${w.id}">Save</button></td>
      </tr>`).join("")}
    </tbody></table></div>`;
    wardBox.querySelectorAll(".pa-bsave").forEach((b) => {
      b.addEventListener("click", async () => {
        const id = b.getAttribute("data-id");
        try {
          await ApiClient.put(`/api/beds/${id}`, {
            total_beds: Number(wardBox.querySelector(`.pa-btot[data-id="${id}"]`).value),
            available_beds: Number(wardBox.querySelector(`.pa-bav[data-id="${id}"]`).value),
            occupied_beds: Number(wardBox.querySelector(`.pa-bocc[data-id="${id}"]`).value),
            reserved_beds: Number(wardBox.querySelector(`.pa-bres[data-id="${id}"]`).value),
          });
          showToast("Bed counts updated!", "success");
          this.loadBeds();
        } catch (err) { showToast(err.message, "error"); }
      });
    });
  },

  async loadPharmacy() {
    const ordBox = document.getElementById("pa-pharmacy-orders");
    const medBox = document.getElementById("pa-pharmacy-meds");
    renderLoading(ordBox, "Loading pharmacy orders...");
    const [orders, meds, hospitals] = await Promise.all([
      ApiClient.get("/api/pharmacy/orders"),
      ApiClient.get("/api/pharmacy/medicines"),
      ApiClient.get("/api/admin/hospitals"),
    ]);
    const hSel = document.getElementById("pa-med-hosp-select");
    if (hSel && !hSel.options.length) {
      hSel.innerHTML = hospitals.map((h) => `<option value="${h.id}">${escapeHtml(h.name)}</option>`).join("");
    }
    ordBox.innerHTML = orders.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Order</th><th>Patient</th><th>Hospital</th><th>Items</th><th>Total</th><th>Status</th><th>Update</th></tr></thead><tbody>
        ${orders.map((o) => `<tr><td class="fw-700">${escapeHtml(o.order_code)}</td><td>${escapeHtml(o.patient_name)}</td><td>${escapeHtml(o.hospital_name)}</td><td class="text-xs">${o.items.map((i) => `${escapeHtml(i.medicine_name)} x${i.quantity}`).join(", ")}</td><td>&#8377;${o.total_amount}</td><td>${statusBadge(o.status)}</td><td><select class="form-control pa-ph-st" data-id="${o.id}">${["pending","confirmed","preparing","dispatched","delivered","cancelled"].map((s) => `<option value="${s}" ${o.status===s?"selected":""}>${s}</option>`).join("")}</select></td></tr>`).join("")}
      </tbody></table></div>`
      : `<div class="state-box">No pharmacy orders placed yet.</div>`;
    ordBox.querySelectorAll(".pa-ph-st").forEach((sel) => {
      sel.addEventListener("change", async () => {
        await ApiClient.patch(`/api/pharmacy/orders/${sel.getAttribute("data-id")}/status`, { status: sel.value });
        showToast("Order status updated!", "success");
        this.loadPharmacy();
      });
    });
    medBox.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Medicine</th><th>Hospital</th><th>Price</th><th>Stock</th></tr></thead><tbody>
      ${meds.map((m) => `<tr><td class="fw-600">${escapeHtml(m.name)}</td><td>${escapeHtml(m.hospital_name)}</td><td>&#8377;${m.unit_price}</td><td>${m.stock_quantity}</td></tr>`).join("")}
    </tbody></table></div>`;
  },

  async loadLabs() {
    const bBox = document.getElementById("pa-lab-bookings");
    const tBox = document.getElementById("pa-lab-tests");
    renderLoading(bBox, "Loading lab bookings...");
    const [bookings, tests, hospitals] = await Promise.all([
      ApiClient.get("/api/labs/bookings"),
      ApiClient.get("/api/labs/tests"),
      ApiClient.get("/api/admin/hospitals"),
    ]);
    const lSel = document.getElementById("pa-lab-hosp-select");
    if (lSel && !lSel.options.length) {
      lSel.innerHTML = hospitals.map((h) => `<option value="${h.id}">${escapeHtml(h.name)}</option>`).join("");
    }
    bBox.innerHTML = bookings.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Code</th><th>Patient</th><th>Hospital</th><th>Test</th><th>Date</th><th>Status</th><th>Report</th></tr></thead><tbody>
        ${bookings.map((b) => `<tr><td class="fw-700">${escapeHtml(b.booking_code)}</td><td>${escapeHtml(b.patient_name)}</td><td>${escapeHtml(b.hospital_name)}</td><td>${escapeHtml(b.lab_test_name)}</td><td>${escapeHtml(b.appointment_date)}</td><td><select class="form-control pa-lb-st" data-id="${b.id}">${["booked","sample_collected","processing","report_ready","cancelled"].map((s) => `<option value="${s}" ${b.status===s?"selected":""}>${s.replace("_"," ")}</option>`).join("")}</select></td><td>${b.has_report ? `<button class="btn btn-sm btn-outline pa-lb-dl" data-id="${b.id}" data-name="${escapeHtml(b.report_file_name||"report.pdf")}">Download</button>` : `<label class="btn btn-sm btn-secondary" style="cursor:pointer;">Upload<input type="file" class="pa-lb-up" data-id="${b.id}" style="display:none;" /></label>`}</td></tr>`).join("")}
      </tbody></table></div>`
      : `<div class="state-box">No lab bookings yet.</div>`;
    bBox.querySelectorAll(".pa-lb-st").forEach((sel) => {
      sel.addEventListener("change", async () => {
        await ApiClient.patch(`/api/labs/bookings/${sel.getAttribute("data-id")}/status`, { status: sel.value });
        showToast("Lab status updated!", "success");
        this.loadLabs();
      });
    });
    bBox.querySelectorAll(".pa-lb-dl").forEach((btn) => btn.addEventListener("click", () => ApiClient.downloadFile(`/api/labs/bookings/${btn.getAttribute("data-id")}/report/download`, btn.getAttribute("data-name"))));
    bBox.querySelectorAll(".pa-lb-up").forEach((inp) => inp.addEventListener("change", async () => {
      if (!inp.files.length) return;
      const fd = new FormData(); fd.append("file", inp.files[0]);
      await ApiClient.post(`/api/labs/bookings/${inp.getAttribute("data-id")}/report`, fd);
      showToast("Lab report uploaded!", "success");
      this.loadLabs();
    }));
    tBox.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Test</th><th>Hospital</th><th>Category</th><th>Price</th><th>TAT</th></tr></thead><tbody>
      ${tests.map((t) => `<tr><td class="fw-600">${escapeHtml(t.name)}</td><td>${escapeHtml(t.hospital_name)}</td><td>${escapeHtml(t.category)}</td><td>&#8377;${t.price}</td><td>${t.turnaround_hours}h</td></tr>`).join("")}
    </tbody></table></div>`;
  },

  async loadTeleconsult() {
    const tcBox = document.getElementById("pa-teleconsult-table");
    const aiBox = document.getElementById("pa-ai-activity");
    renderLoading(tcBox, "Loading online consultations & AI activity...");
    const [appts, logs] = await Promise.all([
      ApiClient.get("/api/admin/appointments"),
      ApiClient.get("/api/admin/audit-logs"),
    ]);
    const online = appts.filter((a) => a.consultation_type === "online");
    tcBox.innerHTML = online.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Code</th><th>Hospital</th><th>Doctor</th><th>Patient</th><th>Date &amp; Time</th><th>Status</th></tr></thead><tbody>
        ${online.map((a) => `<tr><td class="fw-600">${escapeHtml(a.appointment_code)}</td><td>${escapeHtml(a.hospital_name)}</td><td>${escapeHtml(a.doctor_name)}</td><td>${escapeHtml(a.patient_name)}</td><td>${escapeHtml(a.appointment_date)} ${escapeHtml(a.start_time.slice(0,5))}</td><td>${statusBadge(a.status)}</td></tr>`).join("")}
      </tbody></table></div>`
      : `<div class="state-box">No online consultations yet.</div>`;

    const aiLogs = logs.filter((l) => ["AI_REPORT_EXPLAINED", "AI_EXPLAIN_DOCUMENT", "TELECONSULT_SESSION_OPENED"].includes(l.action));
    aiBox.innerHTML = aiLogs.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Time</th><th>User</th><th>Role</th><th>Action</th><th>Details</th></tr></thead><tbody>
        ${aiLogs.map((l) => `<tr><td class="text-xs text-muted">${new Date(l.created_at).toLocaleString()}</td><td class="fw-600">${escapeHtml(l.actor_name)}</td><td>${escapeHtml(l.actor_role || "")}</td><td>${escapeHtml(l.action.replace(/_/g," "))}</td><td class="text-xs text-muted">${escapeHtml(JSON.stringify(l.details || {}))}</td></tr>`).join("")}
      </tbody></table></div>`
      : `<div class="state-box">No AI report explainer or teleconsultation room joins logged yet.</div>`;
  },

  async loadEmergency() {
    const box = document.getElementById("pa-emergency-table");
    renderLoading(box, "Loading emergency department directory...");
    const data = await ApiClient.get("/api/emergency/hospitals");
    box.innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Hospital</th><th>City</th><th>Emergency Helpline</th><th>General Beds</th><th>ICU Beds</th></tr></thead><tbody>
      ${(data.hospitals || []).map((h) => `<tr><td class="fw-700">${escapeHtml(h.name)}</td><td>${escapeHtml(h.city)}</td><td style="color:#dc2626;font-weight:700;">${escapeHtml(h.emergency_phone)}</td><td>${h.general_beds_available}</td><td>${h.icu_beds_available}</td></tr>`).join("")}
    </tbody></table></div>`;
  },

  async loadActivity() {
    const box = document.getElementById("pa-activity-table");
    renderLoading(box, "Loading live website activity...");
    const logs = await ApiClient.get("/api/admin/audit-logs");
    box.innerHTML = logs.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Time</th><th>User</th><th>Role</th><th>Hospital</th><th>Action</th><th>Details</th></tr></thead><tbody>
        ${logs.map((l) => `<tr><td class="text-xs text-muted">${new Date(l.created_at).toLocaleString()}</td><td class="fw-600">${escapeHtml(l.actor_name)}<br><span class="text-xs text-muted">${escapeHtml(l.actor_email || "")}</span></td><td><span class="badge badge-blue">${escapeHtml((l.actor_role||"").replace("_"," "))}</span></td><td class="text-xs">${escapeHtml(l.hospital_name || "Platform")}</td><td class="fw-600">${escapeHtml(l.action.replace(/_/g," "))}</td><td class="text-xs text-muted">${escapeHtml(l.resource_type)} #${escapeHtml(l.resource_id||"-")} ${l.details ? escapeHtml(JSON.stringify(l.details)) : ""}</td></tr>`).join("")}
      </tbody></table></div>`
      : `<div class="state-box">No activity recorded yet.</div>`;
  },

  async loadAnalytics() {
    const hospitals = await ApiClient.get("/api/admin/hospitals");
    const sel = document.getElementById("pa-an-hosp");
    if (sel && sel.options.length <= 1) {
      hospitals.forEach((h) => {
        const opt = document.createElement("option");
        opt.value = h.id;
        opt.textContent = h.name;
        sel.appendChild(opt);
      });
    }
    await AnalyticsModule.loadPlatformAnalytics({
      hospital_id: document.getElementById("pa-an-hosp")?.value || null,
      start_date: document.getElementById("pa-an-start")?.value || null,
      end_date: document.getElementById("pa-an-end")?.value || null,
    });
  },

  async loadSettings() {
    const [sys, logs] = await Promise.all([
      ApiClient.get("/api/admin/settings"),
      ApiClient.get("/api/admin/audit-logs"),
    ]);
    document.getElementById("pa-sys-settings").innerHTML = Object.entries(sys)
      .map(([k, v]) => `<div class="flex-between text-sm" style="padding:8px 0;border-bottom:1px solid #eef2f7;"><span>${escapeHtml(k)}</span><strong>${escapeHtml(String(v))}</strong></div>`)
      .join("");
    document.getElementById("pa-audit-logs").innerHTML = logs.slice(0, 30).map((l) => `
      <div class="text-xs" style="padding:8px 0;border-bottom:1px solid #eef2f7;">
        <strong>${escapeHtml(l.action.replace(/_/g, " "))}</strong> &bull;
        ${escapeHtml(l.actor_name || "System")} (${escapeHtml(l.actor_role || "system")}) &bull;
        ${escapeHtml(l.hospital_name || "Platform")} &bull;
        ${escapeHtml(l.resource_type)} #${escapeHtml(l.resource_id || "-")} &bull;
        ${new Date(l.created_at).toLocaleString()}
      </div>
    `).join("");
  },

  bindForms() {
    document.getElementById("pa-add-hosp-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/admin/hospitals", {
          name: f.name.value,
          city: f.city.value,
          state: f.state.value,
          address: f.address.value,
          phone: f.phone.value,
          email: f.email.value,
          description: f.description.value,
          facilities: f.facilities.value.split(",").map((s) => s.trim()).filter(Boolean),
          status: "approved",
        });
        showToast("Hospital added to platform!", "success");
        f.reset();
        this.loadHospitals();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("pa-add-ha-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/admin/hospital-admins", {
          full_name: f.full_name.value,
          email: f.email.value,
          phone: f.phone.value,
          password: f.password.value,
          hospital_id: Number(f.hospital_id.value),
          title: f.title.value || "Hospital Administrator",
        });
        showToast("Hospital Administrator created!", "success");
        f.reset();
        this.loadHospitalAdmins();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("pa-add-med-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/pharmacy/medicines", {
          hospital_id: Number(f.hospital_id.value),
          name: f.name.value,
          generic_name: f.generic_name.value || null,
          dosage_form: f.dosage_form.value || null,
          unit_price: Number(f.unit_price.value),
          stock_quantity: Number(f.stock_quantity.value),
        });
        showToast("Medicine added to hospital pharmacy!", "success");
        f.reset();
        this.loadPharmacy();
      } catch (err) { showToast(err.message, "error"); }
    });

    document.getElementById("pa-add-lab-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      try {
        await ApiClient.post("/api/labs/tests", {
          hospital_id: Number(f.hospital_id.value),
          name: f.name.value,
          category: f.category.value,
          price: Number(f.price.value),
          turnaround_hours: Number(f.turnaround_hours.value || 12),
          preparation_instructions: f.preparation_instructions.value || null,
        });
        showToast("Laboratory diagnostic test added!", "success");
        f.reset();
        this.loadLabs();
      } catch (err) { showToast(err.message, "error"); }
    });

    document.getElementById("pa-refresh-activity-btn")?.addEventListener("click", () => this.loadActivity());
    document.getElementById("pa-user-role-filter")?.addEventListener("change", () => this.loadUsers());
    document.getElementById("pa-an-apply-btn")?.addEventListener("click", () => this.loadAnalytics());
    document.getElementById("pa-export-csv-btn")?.addEventListener("click", () => ApiClient.downloadFile("/api/analytics/export-csv", "platform_appointments_report.csv"));
  },
};
