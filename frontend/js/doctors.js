/**
 * Doctor Discovery & Doctor Details Page Logic.
 */
function renderDoctorCard(d, preferredHospitalId = null) {
  const primaryHosp =
    (preferredHospitalId && (d.hospitals || []).find((h) => h.hospital_id === Number(preferredHospitalId))) ||
    (d.hospitals && d.hospitals[0]);
  const hospId = primaryHosp ? primaryHosp.hospital_id : "";
  const hospName = primaryHosp ? primaryHosp.hospital_name : "Partner Hospital";
  const fee = primaryHosp && primaryHosp.consultation_fee != null ? primaryHosp.consultation_fee : d.consultation_fee;

  return `
    <div class="card card-hover">
      <div class="card-body">
        <div class="doctor-card-head">
          <img src="${escapeHtml(d.profile_image_url || "/assets/images/doctor-avatar-1.svg")}" alt="${escapeHtml(d.full_name)}" class="doctor-avatar" />
          <div>
            <h3 style="font-size:1.05rem;">${escapeHtml(d.full_name)}</h3>
            <div class="text-sm fw-600" style="color:var(--primary);">${escapeHtml(d.specialization)}</div>
            <div class="text-xs text-muted">${escapeHtml(d.qualifications)} &bull; ${d.experience_years} yrs exp</div>
          </div>
        </div>
        <div class="text-sm mb-2"><strong>Hospital:</strong> ${escapeHtml(hospName)}</div>
        <div class="flex-between text-sm mb-3">
          <span><strong>Fee:</strong> &#8377;${Number(fee).toFixed(0)}</span>
          <span class="badge ${d.next_available_slot ? "badge-green" : "badge-gray"}">
            ${d.next_available_slot ? "Next: " + escapeHtml(d.next_available_slot) : "Check Schedule"}
          </span>
        </div>
        <div class="flex-between">
          <a href="/pages/doctor-details.html?id=${d.id}" class="btn btn-outline btn-sm">View Profile</a>
          <a href="/pages/book-appointment.html?doctor_id=${d.id}&hospital_id=${hospId}" class="btn btn-primary btn-sm">Book Appointment</a>
        </div>
      </div>
    </div>
  `;
}

async function loadDoctorFilters() {
  const hospSel = document.getElementById("doc-filter-hospital");
  const deptSel = document.getElementById("doc-filter-department");
  try {
    const [hospitals, depts] = await Promise.all([
      ApiClient.get("/api/hospitals"),
      ApiClient.get("/api/departments/unique-names"),
    ]);
    if (hospSel) {
      hospitals.forEach((h) => {
        const opt = document.createElement("option");
        opt.value = h.id;
        opt.textContent = `${h.name} (${h.city})`;
        hospSel.appendChild(opt);
      });
    }
    if (deptSel) {
      depts.forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d;
        opt.textContent = d;
        deptSel.appendChild(opt);
      });
    }
  } catch (err) {
    console.warn(err);
  }
}

async function fetchAndRenderDoctors() {
  const container = document.getElementById("doctors-list");
  if (!container) return;
  renderLoading(container, "Finding approved doctors...");

  const params = new URLSearchParams();
  const search = document.getElementById("doc-filter-search")?.value?.trim();
  const hospId = document.getElementById("doc-filter-hospital")?.value;
  const dept = document.getElementById("doc-filter-department")?.value;
  const avail = document.getElementById("doc-filter-available")?.checked;

  if (search) params.set("search", search);
  if (hospId) params.set("hospital_id", hospId);
  if (dept) params.set("department_name", dept);
  if (avail) params.set("available_only", "true");

  try {
    const doctors = await ApiClient.get(`/api/doctors?${params.toString()}`);
    if (!doctors.length) {
      renderEmpty(container, "No doctors found", "Try adjusting your specialization or hospital filter.");
      return;
    }
    container.innerHTML = `<div class="grid-3">${doctors.map((d) => renderDoctorCard(d, hospId)).join("")}</div>`;
  } catch (err) {
    renderError(container, err.message);
  }
}

async function loadDoctorDetailsPage() {
  const target = document.getElementById("doctor-details-root");
  if (!target) return;
  const id = new URLSearchParams(window.location.search).get("id");
  if (!id) {
    renderError(target, "No doctor ID specified.");
    return;
  }

  renderLoading(target, "Loading doctor profile...");
  try {
    const doc = await ApiClient.get(`/api/doctors/${id}`);
    const hospOptions = (doc.hospitals || [])
      .map((h) => `<option value="${h.hospital_id}">${escapeHtml(h.hospital_name)} (${escapeHtml(h.hospital_city)})</option>`)
      .join("");

    target.innerHTML = `
      <div class="card mb-4">
        <div class="card-body" style="padding:30px;">
          <div class="flex flex-wrap gap-3" style="align-items:center;">
            <img src="${escapeHtml(doc.profile_image_url || "/assets/images/doctor-avatar-1.svg")}" alt="${escapeHtml(doc.full_name)}" style="width:100px;height:100px;border-radius:20px;" />
            <div style="flex:1;min-width:240px;">
              <span class="badge badge-blue mb-1">${escapeHtml(doc.specialization)}</span>
              <h1 style="font-size:1.85rem;">${escapeHtml(doc.full_name)}</h1>
              <div class="text-muted">${escapeHtml(doc.qualifications)} &bull; ${doc.experience_years} Years Experience</div>
              <div class="text-sm mt-2"><strong>Consultation Fee:</strong> &#8377;${Number(doc.consultation_fee).toFixed(0)}</div>
            </div>
            <div>
              <a href="/pages/book-appointment.html?doctor_id=${doc.id}" class="btn btn-primary btn-lg">Book Appointment</a>
            </div>
          </div>
          <p class="mt-4 text-muted">${escapeHtml(doc.bio || "Experienced specialist committed to patient-centered healthcare.")}</p>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-body">
            <h2 style="font-size:1.2rem;" class="mb-3">Hospital Affiliations</h2>
            ${(doc.hospitals || []).map((h) => `
              <div class="flex-between" style="padding:10px 0;border-bottom:1px solid #eef2f7;">
                <div>
                  <div class="fw-700">${escapeHtml(h.hospital_name)}</div>
                  <div class="text-xs text-muted">${escapeHtml(h.department_name || doc.specialization)} &bull; ${escapeHtml(h.hospital_city)}</div>
                </div>
                <a href="/pages/book-appointment.html?doctor_id=${doc.id}&hospital_id=${h.hospital_id}" class="btn btn-sm btn-outline">Book Here</a>
              </div>
            `).join("")}
          </div>
        </div>
        <div class="card">
          <div class="card-body">
            <div class="flex-between mb-3">
              <h2 style="font-size:1.2rem;">Upcoming Available Slots</h2>
              <select id="doc-detail-hosp-sel" class="form-control" style="max-width:220px;">${hospOptions}</select>
            </div>
            <div id="doc-detail-slots"></div>
          </div>
        </div>
      </div>
    `;

    const sel = document.getElementById("doc-detail-hosp-sel");
    const slotsDiv = document.getElementById("doc-detail-slots");
    const loadSlots = async () => {
      if (!sel.value) return;
      renderLoading(slotsDiv, "Loading slots...");
      try {
        const slots = await ApiClient.get(`/api/doctors/${doc.id}/slots?hospital_id=${sel.value}`);
        if (!slots.length) {
          renderEmpty(slotsDiv, "No open slots found", "Check back soon or pick another hospital.");
          return;
        }
        slotsDiv.innerHTML = `<div class="slot-grid">${slots.slice(0, 12).map((s) => `
          <a href="/pages/book-appointment.html?doctor_id=${doc.id}&hospital_id=${sel.value}&slot_id=${s.id}" class="slot-btn" style="text-align:center;">
            <div>${escapeHtml(s.slot_date)}</div>
            <div class="text-xs text-muted">${escapeHtml(s.start_time.slice(0, 5))}</div>
          </a>
        `).join("")}</div>`;
      } catch (err) {
        renderError(slotsDiv, err.message);
      }
    };
    sel.addEventListener("change", loadSlots);
    loadSlots();
  } catch (err) {
    renderError(target, err.message);
  }
}
