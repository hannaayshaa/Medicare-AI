/**
 * Hospital Discovery & Hospital Details Page Logic.
 */
async function loadHospitalFilters() {
  const locSelect = document.getElementById("filter-location");
  const deptSelect = document.getElementById("filter-department");
  try {
    const [locations, depts] = await Promise.all([
      ApiClient.get("/api/hospitals/locations"),
      ApiClient.get("/api/departments/unique-names"),
    ]);
    if (locSelect) {
      locations.forEach((loc) => {
        const opt = document.createElement("option");
        opt.value = loc;
        opt.textContent = loc;
        locSelect.appendChild(opt);
      });
    }
    if (deptSelect) {
      depts.forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d;
        opt.textContent = d;
        deptSelect.appendChild(opt);
      });
    }
  } catch (err) {
    console.warn("Filter preload error:", err);
  }
}

function renderHospitalCard(h) {
  const deptTags = (h.departments || [])
    .slice(0, 4)
    .map((d) => `<span class="tag">${escapeHtml(d.name)}</span>`)
    .join("");
  return `
    <div class="card card-hover">
      <img src="${escapeHtml(h.image_url || "/assets/images/hospital-1.svg")}" alt="${escapeHtml(h.name)}" class="hospital-card-img" />
      <div class="card-body">
        <div class="flex-between mb-2">
          <span class="badge badge-blue">${escapeHtml(h.city)}</span>
          <span class="text-xs text-muted">${h.doctor_count || 0} Doctors</span>
        </div>
        <h3 style="font-size:1.12rem;margin-bottom:6px;">${escapeHtml(h.name)}</h3>
        <p class="text-sm text-muted mb-2">${escapeHtml(h.address)}</p>
        <p class="text-xs text-muted mb-3">Tel: ${escapeHtml(h.phone)}</p>
        <div class="tag-list mb-3">${deptTags || '<span class="tag">Multi-Specialty</span>'}</div>
        <div class="flex-between">
          <a href="/pages/hospital-details.html?id=${h.id}" class="btn btn-outline btn-sm">View Hospital</a>
          <a href="/pages/book-appointment.html?hospital_id=${h.id}" class="btn btn-primary btn-sm">Book Appointment</a>
        </div>
      </div>
    </div>
  `;
}

async function fetchAndRenderHospitals() {
  const container = document.getElementById("hospitals-list");
  if (!container) return;
  renderLoading(container, "Searching partner hospitals...");

  const params = new URLSearchParams();
  const search = document.getElementById("filter-search")?.value?.trim();
  const city = document.getElementById("filter-location")?.value?.trim();
  const dept = document.getElementById("filter-department")?.value?.trim();
  const avail = document.getElementById("filter-available")?.checked;

  if (search) params.set("search", search);
  if (city) params.set("city", city);
  if (dept) params.set("department", dept);
  if (avail) params.set("available_only", "true");

  try {
    const hospitals = await ApiClient.get(`/api/hospitals?${params.toString()}`);
    if (!hospitals.length) {
      renderEmpty(container, "No hospitals match your filters", "Try clearing location or department filters.");
      return;
    }
    container.innerHTML = `<div class="grid-3">${hospitals.map(renderHospitalCard).join("")}</div>`;
  } catch (err) {
    renderError(container, err.message);
  }
}

async function loadHospitalDetailsPage() {
  const target = document.getElementById("hospital-details-root");
  if (!target) return;
  const id = new URLSearchParams(window.location.search).get("id");
  if (!id) {
    renderError(target, "No hospital ID specified.");
    return;
  }

  renderLoading(target, "Loading hospital details...");
  try {
    const [h, doctors, beds] = await Promise.all([
      ApiClient.get(`/api/hospitals/${id}`),
      ApiClient.get(`/api/doctors?hospital_id=${id}`),
      ApiClient.get(`/api/beds?hospital_id=${id}`),
    ]);
    const hBed = (beds.hospital_summaries || [])[0] || { general_available: 0, icu_available: 0 };

    const facilitiesHtml = (h.facilities || [])
      .map((f) => `<span class="tag">${escapeHtml(f)}</span>`)
      .join("");
    const hoursHtml = Object.entries(h.operating_hours || {})
      .map(([k, v]) => `<div class="flex-between text-sm" style="padding:4px 0;border-bottom:1px solid #eef2f7;"><span>${escapeHtml(k)}</span><strong>${escapeHtml(v)}</strong></div>`)
      .join("");

    const deptCards = (h.departments || [])
      .map(
        (d) => `
          <div class="card">
            <div class="card-body">
              <div class="fw-700">${escapeHtml(d.name)}</div>
              <div class="text-sm text-muted mt-1">${escapeHtml(d.description || "")}</div>
              <div class="text-xs text-muted mt-2">${d.doctor_count} Approved Doctor(s)</div>
            </div>
          </div>
        `
      )
      .join("");

    const docCards = doctors.length
      ? `<div class="grid-3">${doctors.map((d) => renderDoctorCard(d, h.id)).join("")}</div>`
      : `<div class="state-box">No doctors listed at this hospital yet.</div>`;

    target.innerHTML = `
      <div class="card mb-4">
        <div class="grid-2" style="gap:0;">
          <img src="${escapeHtml(h.image_url || "/assets/images/hospital-1.svg")}" alt="${escapeHtml(h.name)}" style="width:100%;height:100%;min-height:260px;object-fit:cover;" />
          <div class="card-body" style="padding:30px;">
            <span class="badge badge-blue mb-2">${escapeHtml(h.city)}${h.state ? ", " + escapeHtml(h.state) : ""}</span>
            <h1 style="font-size:1.9rem;margin-bottom:10px;">${escapeHtml(h.name)}</h1>
            <p class="text-muted mb-3">${escapeHtml(h.description || "")}</p>
            <div class="text-sm mb-2"><strong>Address:</strong> ${escapeHtml(h.address)}</div>
            <div class="text-sm mb-2"><strong>Phone:</strong> ${escapeHtml(h.phone)} &bull; <strong>Email:</strong> ${escapeHtml(h.email)}</div>
            <div class="flex gap-2 flex-wrap mb-3">
              <span class="badge badge-green">General Beds Available: ${hBed.general_available}</span>
              <span class="badge badge-blue">ICU Beds Available: ${hBed.icu_available}</span>
            </div>
            <div class="tag-list mt-3 mb-4">${facilitiesHtml}</div>
            <div class="flex gap-2 flex-wrap">
              <a href="/pages/book-appointment.html?hospital_id=${h.id}" class="btn btn-primary">Book Appointment Here</a>
              <a href="/pages/doctors.html?hospital_id=${h.id}" class="btn btn-outline">Browse Hospital Doctors</a>
            </div>
          </div>
        </div>
      </div>

      <div class="grid-3 mb-4">
        <div class="card" style="grid-column: span 2;">
          <div class="card-body">
            <h2 class="mb-3" style="font-size:1.25rem;">Departments (${(h.departments || []).length})</h2>
            <div class="grid-2">${deptCards || "<p class='text-muted'>No departments added.</p>"}</div>
          </div>
        </div>
        <div class="card">
          <div class="card-body">
            <h2 class="mb-3" style="font-size:1.25rem;">Operating &amp; Consultation Hours</h2>
            ${hoursHtml || "<p class='text-muted text-sm'>Standard hospital hours apply.</p>"}
          </div>
        </div>
      </div>

      <div>
        <h2 class="mb-3" style="font-size:1.35rem;">Available Doctors at ${escapeHtml(h.name)}</h2>
        ${docCards}
      </div>
    `;
  } catch (err) {
    renderError(target, err.message);
  }
}
