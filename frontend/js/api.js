/**
 * Centralized API Client for MediCare AI.
 * Uses Fetch API with JWT Bearer auth, automatic token refresh, and safe error handling.
 */
const API_BASE = (() => {
  if (window.location.protocol === "file:") {
    return "http://127.0.0.1:8000";
  }
  if (window.location.port && window.location.port !== "8000") {
    return "http://127.0.0.1:8000";
  }
  return "";
})();

const ApiClient = {
  getAccessToken() {
    return localStorage.getItem("mc_access_token");
  },

  getRefreshToken() {
    return localStorage.getItem("mc_refresh_token");
  },

  setSession(authData) {
    localStorage.setItem("mc_access_token", authData.access_token);
    localStorage.setItem("mc_refresh_token", authData.refresh_token);
    localStorage.setItem("mc_user", JSON.stringify(authData.user));
    if (authData.hospital_id !== undefined && authData.hospital_id !== null) {
      localStorage.setItem("mc_hospital_id", String(authData.hospital_id));
    } else {
      localStorage.removeItem("mc_hospital_id");
    }
    if (authData.doctor_id !== undefined && authData.doctor_id !== null) {
      localStorage.setItem("mc_doctor_id", String(authData.doctor_id));
    } else {
      localStorage.removeItem("mc_doctor_id");
    }
    if (authData.patient_id !== undefined && authData.patient_id !== null) {
      localStorage.setItem("mc_patient_id", String(authData.patient_id));
    } else {
      localStorage.removeItem("mc_patient_id");
    }
  },

  clearSession() {
    localStorage.removeItem("mc_access_token");
    localStorage.removeItem("mc_refresh_token");
    localStorage.removeItem("mc_user");
    localStorage.removeItem("mc_hospital_id");
    localStorage.removeItem("mc_doctor_id");
    localStorage.removeItem("mc_patient_id");
  },

  getUser() {
    try {
      const raw = localStorage.getItem("mc_user");
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  },

  async tryRefresh() {
    const rt = this.getRefreshToken();
    if (!rt) return false;
    try {
      const res = await fetch(`${API_BASE}/api/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: rt }),
      });
      if (!res.ok) return false;
      const data = await res.json();
      this.setSession(data);
      return true;
    } catch {
      return false;
    }
  },

  async request(path, options = {}, retry = true) {
    const headers = { ...(options.headers || {}) };
    const isFormData = options.body instanceof FormData;
    if (!isFormData && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const token = this.getAccessToken();
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    const res = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });

    if (res.status === 401 && retry && this.getRefreshToken()) {
      const refreshed = await this.tryRefresh();
      if (refreshed) {
        return this.request(path, options, false);
      }
      this.clearSession();
    }

    if (!res.ok) {
      let message = `Request failed (${res.status})`;
      try {
        const errData = await res.json();
        if (typeof errData.detail === "string") {
          message = errData.detail;
        } else if (Array.isArray(errData.detail)) {
          message = errData.detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
        }
      } catch {
        // ignore JSON parse errors
      }
      const err = new Error(message);
      err.status = res.status;
      throw err;
    }

    const contentType = res.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      return res.json();
    }
    return res.text();
  },

  get(path) {
    return this.request(path, { method: "GET" });
  },

  post(path, body) {
    const isForm = body instanceof FormData;
    return this.request(path, {
      method: "POST",
      body: isForm ? body : JSON.stringify(body),
    });
  },

  put(path, body) {
    return this.request(path, {
      method: "PUT",
      body: JSON.stringify(body),
    });
  },

  patch(path, body) {
    return this.request(path, {
      method: "PATCH",
      body: JSON.stringify(body),
    });
  },

  delete(path) {
    return this.request(path, { method: "DELETE" });
  },

  async downloadFile(path, fallbackName = "download") {
    const headers = {};
    const token = this.getAccessToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;

    const res = await fetch(`${API_BASE}${path}`, { headers });
    if (!res.ok) {
      let msg = "Failed to download file.";
      try {
        const data = await res.json();
        msg = data.detail || msg;
      } catch {}
      throw new Error(msg);
    }
    const blob = await res.blob();
    const disp = res.headers.get("content-disposition") || "";
    const match = disp.match(/filename="?([^"]+)"?/i);
    const filename = match ? match[1] : fallbackName;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  wsUrl(path) {
    if (API_BASE) {
      return API_BASE.replace(/^http/, "ws") + path;
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${window.location.host}${path}`;
  },
};
