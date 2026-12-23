/**
 * Chart.js Analytics Renderer for Hospital Admin & Platform Admin Dashboards.
 */
const AnalyticsModule = {
  charts: {},

  destroyAll() {
    Object.values(this.charts).forEach((c) => {
      try { c.destroy(); } catch {}
    });
    this.charts = {};
  },

  renderChart(canvasId, type, labels, datasets, extraOptions = {}) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    if (this.charts[canvasId]) {
      this.charts[canvasId].destroy();
    }
    this.charts[canvasId] = new Chart(canvas.getContext("2d"), {
      type,
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "bottom" },
        },
        ...extraOptions,
      },
    });
  },

  async loadHospitalAnalytics(filters = {}) {
    const params = new URLSearchParams();
    if (filters.department_id) params.set("department_id", filters.department_id);
    if (filters.start_date) params.set("start_date", filters.start_date);
    if (filters.end_date) params.set("end_date", filters.end_date);

    const data = await ApiClient.get(`/api/analytics/hospital?${params.toString()}`);
    const s = data.summary;
    const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };

    setTxt("an-total", s.total_appointments);
    setTxt("an-daily", s.daily_appointments);
    setTxt("an-weekly", s.weekly_appointments);
    setTxt("an-monthly", s.monthly_appointments);
    setTxt("an-completed", s.completed_appointments);
    setTxt("an-cancelled", s.cancelled_appointments);
    setTxt("an-pending", s.pending_appointments);
    setTxt("an-noshow", s.no_show_appointments);

    const c = data.charts;
    this.renderChart("chart-daily-line", "line", c.daily_trend.labels, [
      { label: "Daily Appointments", data: c.daily_trend.values, borderColor: "#0d6efd", backgroundColor: "rgba(13,110,253,0.12)", fill: true, tension: 0.3 },
    ]);
    this.renderChart("chart-monthly-bar", "bar", c.monthly_trend.labels, [
      { label: "Monthly Appointments", data: c.monthly_trend.values, backgroundColor: "#0d6efd", borderRadius: 6 },
    ]);
    this.renderChart("chart-dept-doughnut", "doughnut", c.department_distribution.labels, [
      { data: c.department_distribution.values, backgroundColor: ["#0d6efd", "#38bdf8", "#0f2a4a", "#10b981", "#f59e0b", "#6366f1", "#ec4899", "#14b8a6"] },
    ]);
    this.renderChart("chart-status-pie", "pie", c.status_distribution.labels, [
      { data: c.status_distribution.values, backgroundColor: ["#10b981", "#0d6efd", "#ef4444", "#f59e0b", "#64748b", "#0284c7"] },
    ]);
    this.renderChart("chart-doc-avail", "bar", c.doctor_availability.labels, [
      { label: "Open Slots", data: c.doctor_availability.available_slots, backgroundColor: "#10b981", borderRadius: 4 },
      { label: "Booked Slots", data: c.doctor_availability.booked_slots, backgroundColor: "#0d6efd", borderRadius: 4 },
    ]);
  },

  async loadPlatformAnalytics(filters = {}) {
    const params = new URLSearchParams();
    if (filters.hospital_id) params.set("hospital_id", filters.hospital_id);
    if (filters.start_date) params.set("start_date", filters.start_date);
    if (filters.end_date) params.set("end_date", filters.end_date);

    const data = await ApiClient.get(`/api/analytics/platform?${params.toString()}`);
    const c = data.charts;

    this.renderChart("plat-chart-hospitals", "bar", c.hospital_comparison.labels, [
      { label: "Appointments per Hospital", data: c.hospital_comparison.values, backgroundColor: "#0d6efd", borderRadius: 6 },
    ]);
    this.renderChart("plat-chart-depts", "doughnut", c.department_popularity.labels, [
      { data: c.department_popularity.values, backgroundColor: ["#0d6efd", "#38bdf8", "#0f2a4a", "#10b981", "#f59e0b", "#6366f1", "#ec4899", "#14b8a6"] },
    ]);
    this.renderChart("plat-chart-monthly", "line", c.monthly_activity.labels, [
      { label: "Monthly Activity", data: c.monthly_activity.values, borderColor: "#0284c7", backgroundColor: "rgba(2,132,199,0.12)", fill: true, tension: 0.3 },
    ]);
    this.renderChart("plat-chart-status", "pie", c.status_distribution.labels, [
      { data: c.status_distribution.values, backgroundColor: ["#10b981", "#0d6efd", "#ef4444", "#f59e0b", "#64748b"] },
    ]);
  },
};
