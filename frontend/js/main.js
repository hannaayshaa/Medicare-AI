/**
 * Shared UI Helpers, Public Navbar/Footer, Custom Calendar & Floating AI Chatbot Widget.
 */
function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function statusBadge(status) {
  const s = (status || "pending").toLowerCase();
  const labelMap = {
    pending: "Pending Hospital Approval",
    confirmed: "Hospital Approved",
    rejected: "Declined by Hospital",
    in_consultation: "In Consultation",
    no_show: "No Show",
  };
  const label = labelMap[s] || s.replace(/_/g, " ");
  return `<span class="badge badge-${escapeHtml(s)}">${escapeHtml(label)}</span>`;
}

function ensureToastContainer() {
  let c = document.getElementById("mc-toast-container");
  if (!c) {
    c = document.createElement("div");
    c.id = "mc-toast-container";
    c.className = "toast-container";
    document.body.appendChild(c);
  }
  return c;
}

function showToast(message, type = "info", durationMs = 4000) {
  const container = ensureToastContainer();
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.innerHTML = `
    <div>${escapeHtml(message)}</div>
    <button aria-label="Close" style="background:none;border:none;cursor:pointer;font-size:1rem;color:#64748b;">&times;</button>
  `;
  toast.querySelector("button").addEventListener("click", () => toast.remove());
  container.appendChild(toast);
  setTimeout(() => {
    if (toast.parentNode) toast.remove();
  }, durationMs);
}

function confirmDialog(title, message, confirmText = "Confirm", danger = false) {
  return new Promise((resolve) => {
    let modal = document.getElementById("mc-confirm-modal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "mc-confirm-modal";
      modal.className = "modal-backdrop";
      modal.innerHTML = `
        <div class="modal-card" style="max-width:440px;">
          <div class="modal-header">
            <h3 id="mc-confirm-title"></h3>
            <button id="mc-confirm-x" class="btn btn-sm btn-secondary">&times;</button>
          </div>
          <p id="mc-confirm-msg" class="text-muted mb-4"></p>
          <div class="flex" style="justify-content:flex-end;gap:10px;">
            <button id="mc-confirm-cancel" class="btn btn-outline">Cancel</button>
            <button id="mc-confirm-ok" class="btn"></button>
          </div>
        </div>
      `;
      document.body.appendChild(modal);
    }

    modal.querySelector("#mc-confirm-title").textContent = title;
    modal.querySelector("#mc-confirm-msg").textContent = message;
    const okBtn = modal.querySelector("#mc-confirm-ok");
    okBtn.textContent = confirmText;
    okBtn.className = `btn ${danger ? "btn-danger" : "btn-primary"}`;
    modal.classList.add("open");

    const cleanup = (result) => {
      modal.classList.remove("open");
      resolve(result);
    };
    modal.querySelector("#mc-confirm-x").onclick = () => cleanup(false);
    modal.querySelector("#mc-confirm-cancel").onclick = () => cleanup(false);
    okBtn.onclick = () => cleanup(true);
  });
}

function renderLoading(targetEl, text = "Loading...") {
  if (!targetEl) return;
  targetEl.innerHTML = `<div class="state-box"><div class="spinner"></div><div>${escapeHtml(text)}</div></div>`;
}

function renderEmpty(targetEl, title, subtitle = "") {
  if (!targetEl) return;
  targetEl.innerHTML = `
    <div class="state-box">
      <div class="fw-700" style="color:var(--navy);margin-bottom:6px;">${escapeHtml(title)}</div>
      <div class="text-sm text-muted">${escapeHtml(subtitle)}</div>
    </div>
  `;
}

function renderError(targetEl, message) {
  if (!targetEl) return;
  targetEl.innerHTML = `<div class="state-box error"><strong>Error:</strong> ${escapeHtml(message)}</div>`;
}

function renderPublicNavbar(activeKey = "home") {
  const header = document.getElementById("public-navbar");
  if (!header) return;
  const user = ApiClient.getUser();

  const isAdmin = user && (user.role === "platform_admin" || user.role === "hospital_admin");
  const authHtml = user
    ? `
      ${isAdmin ? `<a href="/pages/admin.html" class="btn btn-secondary btn-sm">Admin Portal</a>` : ""}
      <a href="${AuthService.getDashboardUrl(user.role)}" class="btn btn-outline btn-sm">Dashboard</a>
      <button id="nav-logout-btn" class="btn btn-secondary btn-sm">Logout</button>
    `
    : `
      <a href="/pages/login.html" class="btn btn-outline btn-sm">Login</a>
      <a href="/pages/register.html" class="btn btn-secondary btn-sm">Register</a>
    `;

  header.className = "navbar";
  header.innerHTML = `
    <div class="container navbar-inner" id="navbar-inner">
      <a href="/index.html" class="brand">
        <img src="/assets/images/medicare-logo.svg" alt="MediCare AI logo" />
        <span>MediCare <span class="accent">AI</span></span>
      </a>
      <button class="mobile-menu-btn" id="mobile-menu-toggle" aria-label="Toggle Menu">&#9776;</button>
      <ul class="nav-links">
        <li><a href="/index.html" class="${activeKey === "home" ? "active" : ""}">Home</a></li>
        <li><a href="/pages/hospitals.html" class="${activeKey === "hospitals" ? "active" : ""}">Hospitals</a></li>
        <li><a href="/pages/doctors.html" class="${activeKey === "doctors" ? "active" : ""}">Doctors</a></li>
        <li><a href="/pages/beds.html" class="${activeKey === "beds" ? "active" : ""}">Beds</a></li>
        <li><a href="/pages/pharmacy.html" class="${activeKey === "pharmacy" ? "active" : ""}">Pharmacy</a></li>
        <li><a href="/pages/lab-tests.html" class="${activeKey === "labs" ? "active" : ""}">Lab Tests</a></li>
        <li><a href="/pages/report-explainer.html" class="${activeKey === "report-explainer" ? "active" : ""}">Report AI</a></li>
        <li><a href="/pages/emergency.html" class="${activeKey === "emergency" ? "active" : ""}" style="color:#dc2626;font-weight:700;">Emergency</a></li>
      </ul>
      <div class="nav-actions">
        ${authHtml}
        <a href="/pages/book-appointment.html" class="btn btn-primary btn-sm">Book Appointment</a>
      </div>
    </div>
  `;

  const toggle = header.querySelector("#mobile-menu-toggle");
  if (toggle) {
    toggle.addEventListener("click", () => {
      header.querySelector("#navbar-inner").classList.toggle("mobile-open");
    });
  }
  const logoutBtn = header.querySelector("#nav-logout-btn");
  if (logoutBtn) {
    logoutBtn.addEventListener("click", () => AuthService.logout());
  }
}

function renderFooter() {
  const footer = document.getElementById("public-footer");
  if (!footer) return;
  footer.className = "footer";
  footer.innerHTML = `
    <div class="container">
      <div class="footer-grid">
        <div>
          <div class="brand" style="color:#ffffff;margin-bottom:12px;">
            <img src="/assets/images/medicare-logo.svg" alt="MediCare AI" />
            <span>MediCare <span style="color:#38bdf8;">AI</span></span>
          </div>
          <p class="text-sm" style="color:#94a3b8;max-width:300px;">
            Multi-hospital appointment, digital records, live queue, and AI healthcare navigation platform.
          </p>
        </div>
        <div>
          <h4>Platform</h4>
          <ul class="text-sm">
            <li><a href="/pages/hospitals.html">Find Hospitals</a></li>
            <li><a href="/pages/doctors.html">Find Doctors</a></li>
            <li><a href="/pages/beds.html">Hospital Bed Availability</a></li>
            <li><a href="/pages/pharmacy.html">Online Pharmacy</a></li>
            <li><a href="/pages/lab-tests.html">Lab Test Booking</a></li>
            <li><a href="/pages/report-explainer.html">AI Report Explainer</a></li>
          </ul>
        </div>
        <div>
          <h4>Portals</h4>
          <ul class="text-sm">
            <li><a href="/pages/login.html">Patient Login</a></li>
            <li><a href="/pages/register.html?tab=doctor">Doctor Registration</a></li>
            <li><a href="/pages/admin.html">Admin Portal</a></li>
            <li><a href="/pages/queue.html">Live Queue Tracker</a></li>
            <li><a href="/docs" target="_blank">API Docs (Swagger)</a></li>
          </ul>
        </div>
        <div>
          <h4>Support</h4>
          <ul class="text-sm">
            <li><a href="/index.html#about">About MediCare AI</a></li>
            <li><a href="/index.html#contact">Contact Support</a></li>
            <li><span style="color:#94a3b8;">Emergency: Dial 112 / 108</span></li>
          </ul>
        </div>
      </div>
      <div class="footer-bottom">
        <span>&copy; ${new Date().getFullYear()} MediCare AI. Multi-Hospital Healthcare Platform.</span>
        <span>Built with FastAPI, MySQL 8 &amp; Vanilla JavaScript</span>
      </div>
    </div>
  `;
}

/**
 * Custom Vanilla JavaScript Calendar Component.
 */
class MediCalendar {
  constructor(containerEl, { eventDates = [], selectedDate = null, minDate = null, onSelect = null } = {}) {
    this.container = typeof containerEl === "string" ? document.querySelector(containerEl) : containerEl;
    this.eventDates = new Set(eventDates);
    this.selectedDate = selectedDate || new Date().toISOString().slice(0, 10);
    this.minDate = minDate;
    this.onSelect = onSelect;
    const base = new Date(this.selectedDate + "T00:00:00");
    this.year = base.getFullYear();
    this.month = base.getMonth();
    this.render();
  }

  setEventDates(dates) {
    this.eventDates = new Set(dates);
    this.render();
  }

  render() {
    if (!this.container) return;
    const monthNames = [
      "January", "February", "March", "April", "May", "June",
      "July", "August", "September", "October", "November", "December"
    ];
    const firstDay = new Date(this.year, this.month, 1).getDay();
    const daysInMonth = new Date(this.year, this.month + 1, 0).getDate();

    let cellsHtml = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
      .map((d) => `<div class="medi-cal-dow">${d}</div>`)
      .join("");

    for (let i = 0; i < firstDay; i++) {
      cellsHtml += `<div></div>`;
    }

    for (let day = 1; day <= daysInMonth; day++) {
      const m = String(this.month + 1).padStart(2, "0");
      const d = String(day).padStart(2, "0");
      const iso = `${this.year}-${m}-${d}`;
      const isDisabled = this.minDate && iso < this.minDate;
      const isSelected = this.selectedDate === iso;
      const hasEvent = this.eventDates.has(iso);
      const cls = [
        "medi-cal-day",
        isDisabled ? "disabled" : "",
        isSelected ? "selected" : "",
        hasEvent ? "has-event" : "",
      ].filter(Boolean).join(" ");
      cellsHtml += `<div class="${cls}" data-date="${iso}">${day}</div>`;
    }

    this.container.innerHTML = `
      <div class="medi-calendar">
        <div class="medi-cal-header">
          <button type="button" class="btn btn-sm btn-secondary" data-cal-nav="-1">&lsaquo;</button>
          <strong>${monthNames[this.month]} ${this.year}</strong>
          <button type="button" class="btn btn-sm btn-secondary" data-cal-nav="1">&rsaquo;</button>
        </div>
        <div class="medi-cal-grid">${cellsHtml}</div>
      </div>
    `;

    this.container.querySelectorAll("[data-cal-nav]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const delta = parseInt(btn.getAttribute("data-cal-nav"), 10);
        this.month += delta;
        if (this.month < 0) { this.month = 11; this.year -= 1; }
        if (this.month > 11) { this.month = 0; this.year += 1; }
        this.render();
      });
    });

    this.container.querySelectorAll(".medi-cal-day:not(.disabled)").forEach((el) => {
      el.addEventListener("click", () => {
        this.selectedDate = el.getAttribute("data-date");
        this.render();
        if (this.onSelect) this.onSelect(this.selectedDate);
      });
    });
  }
}

/**
 * Floating AI Healthcare Assistant Widget (available across website & dashboards).
 */
function initFloatingChatbot() {
  if (document.getElementById("mc-chatbot-fab")) return;

  const fab = document.createElement("button");
  fab.id = "mc-chatbot-fab";
  fab.className = "chatbot-fab";
  fab.innerHTML = `<span>&#129302;</span> <span>MediCare AI Assistant</span>`;

  const drawer = document.createElement("div");
  drawer.id = "mc-chatbot-drawer";
  drawer.className = "chatbot-drawer";
  drawer.innerHTML = `
    <div class="chatbot-header">
      <div>
        <div class="fw-700">MediCare AI Assistant</div>
        <div class="text-xs" style="color:#93c5fd;">Hospital &amp; Doctor Navigation</div>
      </div>
      <div class="flex gap-2">
        <a href="/pages/chatbot.html" class="btn btn-sm" style="background:rgba(255,255,255,0.14);color:#fff;padding:4px 8px;">Full View</a>
        <button id="mc-chat-close" style="background:none;border:none;color:#fff;font-size:1.3rem;cursor:pointer;">&times;</button>
      </div>
    </div>
    <div class="chatbot-messages" id="mc-fab-messages">
      <div class="chat-bubble assistant">
        Hello! I'm your MediCare AI navigation assistant. Ask me to find hospitals, medical departments, doctors, or guide you through booking an appointment.
      </div>
    </div>
    <form class="chatbot-input-row" id="mc-fab-form">
      <input type="text" id="mc-fab-input" class="form-control" placeholder="e.g. Skin concern, cardiology..." required />
      <button type="submit" class="btn btn-primary btn-sm">Send</button>
    </form>
  `;

  document.body.appendChild(fab);
  document.body.appendChild(drawer);

  let sessionId = localStorage.getItem("mc_chat_session") || null;

  fab.addEventListener("click", () => drawer.classList.toggle("open"));
  drawer.querySelector("#mc-chat-close").addEventListener("click", () => drawer.classList.remove("open"));

  const msgBox = drawer.querySelector("#mc-fab-messages");
  const form = drawer.querySelector("#mc-fab-form");
  const input = drawer.querySelector("#mc-fab-input");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = "";

    const userDiv = document.createElement("div");
    userDiv.className = "chat-bubble user";
    userDiv.textContent = text;
    msgBox.appendChild(userDiv);
    msgBox.scrollTop = msgBox.scrollHeight;

    const typingDiv = document.createElement("div");
    typingDiv.className = "chat-bubble assistant";
    typingDiv.textContent = "Thinking...";
    msgBox.appendChild(typingDiv);
    msgBox.scrollTop = msgBox.scrollHeight;

    try {
      const res = await ApiClient.post("/api/chatbot/message", {
        message: text,
        session_id: sessionId,
      });
      sessionId = res.session_id;
      localStorage.setItem("mc_chat_session", sessionId);
      typingDiv.remove();

      const botDiv = document.createElement("div");
      botDiv.className = `chat-bubble assistant ${res.is_emergency ? "emergency" : ""}`;
      let extraHtml = "";
      if (res.doctors && res.doctors.length) {
        extraHtml += `<div class="mt-2" style="display:grid;gap:8px;">`;
        res.doctors.slice(0, 3).forEach((d) => {
          const slotTxt = d.available_slots && d.available_slots[0]
            ? `Next: ${d.available_slots[0].date} ${d.available_slots[0].start_time}`
            : "Check slots";
          extraHtml += `
            <div style="background:#f8fbff;border:1px solid #dbe7f6;border-radius:8px;padding:8px;">
              <div class="fw-700 text-xs">${escapeHtml(d.doctor_name)} (${escapeHtml(d.department_name || d.specialization)})</div>
              <div class="text-xs text-muted">${escapeHtml(d.hospital_name)} &bull; ${escapeHtml(slotTxt)}</div>
              <a href="/pages/book-appointment.html?hospital_id=${d.hospital_id}&doctor_id=${d.doctor_id}" class="btn btn-primary btn-sm mt-1" style="padding:4px 10px;font-size:0.74rem;">Book Appointment</a>
            </div>
          `;
        });
        extraHtml += `</div>`;
      }
      botDiv.innerHTML = `<div>${escapeHtml(res.reply)}</div>${extraHtml}<div class="text-xs text-muted mt-2">${escapeHtml(res.disclaimer)}</div>`;
      msgBox.appendChild(botDiv);
      msgBox.scrollTop = msgBox.scrollHeight;
    } catch (err) {
      typingDiv.textContent = `Assistant unavailable: ${err.message}`;
    }
  });
}
