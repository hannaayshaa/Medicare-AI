/**
 * Authentication & Role-Based Route Guards for MediCare AI.
 */
const AuthService = {
  getDashboardUrl(role) {
    switch (role) {
      case "platform_admin":
        return "/pages/platform-admin-dashboard.html";
      case "hospital_admin":
        return "/pages/hospital-admin-dashboard.html";
      case "doctor":
        return "/pages/doctor-dashboard.html";
      case "patient":
      default:
        return "/pages/patient-dashboard.html";
    }
  },

  requireAuth(allowedRoles = null) {
    const token = ApiClient.getAccessToken();
    const user = ApiClient.getUser();
    if (!token || !user) {
      const next = encodeURIComponent(window.location.pathname + window.location.search);
      window.location.href = `/pages/login.html?next=${next}`;
      return null;
    }
    if (allowedRoles && !allowedRoles.includes(user.role)) {
      window.location.href = this.getDashboardUrl(user.role);
      return null;
    }
    return user;
  },

  async logout() {
    try {
      if (ApiClient.getAccessToken()) {
        await ApiClient.post("/api/auth/logout", {});
      }
    } catch {
      // ignore logout error
    } finally {
      ApiClient.clearSession();
      window.location.href = "/pages/login.html";
    }
  },
};
