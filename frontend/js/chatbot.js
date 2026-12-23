/**
 * Full-page & Dashboard AI Healthcare Assistant Chat Controller.
 */
function mountChatbotWidget(containerId) {
  const root = document.getElementById(containerId);
  if (!root) return;

  let sessionId = localStorage.getItem("mc_chat_session") || null;

  root.innerHTML = `
    <div class="card">
      <div class="card-body">
        <div class="flex-between mb-3 flex-wrap">
          <div>
            <h2 style="font-size:1.25rem;">AI Healthcare Navigation Assistant</h2>
            <p class="text-sm text-muted">Ask about hospitals, specialties, doctors, slot availability, or booking steps.</p>
          </div>
          <div class="tag-list">
            <button type="button" class="btn btn-sm btn-secondary chat-prompt-chip">I have a skin-related concern</button>
            <button type="button" class="btn btn-sm btn-secondary chat-prompt-chip">Find cardiologists</button>
            <button type="button" class="btn btn-sm btn-secondary chat-prompt-chip">How do I book an appointment?</button>
          </div>
        </div>
        <div id="full-chat-messages" class="chatbot-messages" style="height:380px;border:1px solid var(--border);border-radius:12px;">
          <div class="chat-bubble assistant">
            Welcome to MediCare AI! Tell me what specialty, hospital, or appointment help you are looking for.
          </div>
        </div>
        <form id="full-chat-form" class="flex gap-2 mt-3">
          <input type="text" id="full-chat-input" class="form-control" placeholder="Type your question here..." required />
          <button type="submit" class="btn btn-primary">Send</button>
        </form>
      </div>
    </div>
  `;

  const msgBox = root.querySelector("#full-chat-messages");
  const form = root.querySelector("#full-chat-form");
  const input = root.querySelector("#full-chat-input");

  const sendMessage = async (text) => {
    const userDiv = document.createElement("div");
    userDiv.className = "chat-bubble user";
    userDiv.textContent = text;
    msgBox.appendChild(userDiv);
    msgBox.scrollTop = msgBox.scrollHeight;

    const waitDiv = document.createElement("div");
    waitDiv.className = "chat-bubble assistant";
    waitDiv.textContent = "Analyzing available hospitals and doctors...";
    msgBox.appendChild(waitDiv);

    try {
      const res = await ApiClient.post("/api/chatbot/message", {
        message: text,
        session_id: sessionId,
      });
      sessionId = res.session_id;
      localStorage.setItem("mc_chat_session", sessionId);
      waitDiv.remove();

      const botDiv = document.createElement("div");
      botDiv.className = `chat-bubble assistant ${res.is_emergency ? "emergency" : ""}`;
      let cardsHtml = "";
      if (res.doctors && res.doctors.length) {
        cardsHtml += `<div class="grid-2 mt-2" style="gap:10px;">`;
        res.doctors.forEach((d) => {
          const slot = d.available_slots && d.available_slots[0];
          const slotLine = slot ? `${slot.date} at ${slot.start_time}` : "Check calendar";
          cardsHtml += `
            <div style="background:#f8fbff;border:1px solid #dbe7f6;border-radius:10px;padding:10px;">
              <div class="fw-700 text-sm">${escapeHtml(d.doctor_name)}</div>
              <div class="text-xs fw-600" style="color:var(--primary);">${escapeHtml(d.department_name || d.specialization)}</div>
              <div class="text-xs text-muted">${escapeHtml(d.hospital_name)} (${escapeHtml(d.hospital_city)})</div>
              <div class="text-xs text-muted mt-1">Next slot: ${escapeHtml(slotLine)}</div>
              <a href="/pages/book-appointment.html?hospital_id=${d.hospital_id}&doctor_id=${d.doctor_id}${slot ? "&slot_id=" + slot.slot_id : ""}" class="btn btn-primary btn-sm mt-2">Book Appointment</a>
            </div>
          `;
        });
        cardsHtml += `</div>`;
      }
      botDiv.innerHTML = `<div>${escapeHtml(res.reply)}</div>${cardsHtml}<div class="text-xs text-muted mt-2">${escapeHtml(res.disclaimer)}</div>`;
      msgBox.appendChild(botDiv);
      msgBox.scrollTop = msgBox.scrollHeight;
    } catch (err) {
      waitDiv.textContent = `Error: ${err.message}`;
    }
  };

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = input.value.trim();
    if (!val) return;
    input.value = "";
    sendMessage(val);
  });

  root.querySelectorAll(".chat-prompt-chip").forEach((chip) => {
    chip.addEventListener("click", () => sendMessage(chip.textContent.trim()));
  });
}
