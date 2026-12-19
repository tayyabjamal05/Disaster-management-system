/**
 * DISASTER AI - Global Application Coordinator
 * Bootstraps modules, manages notification toasts, and maintains live telemetry heartbeat
 */

window.App = {
  async init() {
    // 0. Verify the session and render the account menu (redirects if signed out)
    if (window.Auth) {
      const authenticated = await window.Auth.init();
      if (!authenticated) return;
    }

    // 1. Initialize Theme
    window.ThemeManager.init();

    // 2. Initialize Navigation & Routing
    window.Navigation.init();

    // 3. Setup Global Refresh Button
    const refreshBtn = document.getElementById("quickRefreshBtn");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", () => this.refreshTelemetry());
    }

    // 4. Initial Health Check
    await this.checkHealth();

    // 5. Periodic Heartbeat (every 30s)
    setInterval(() => this.checkHealth(), 30000);

    // Initial lucide icon hydration
    if (window.lucide) window.lucide.createIcons();
  },

  async checkHealth() {
    const health = await window.API.getHealth();
    const pill = document.getElementById("apiStatusPill");
    const statusText = document.getElementById("systemStatusText");
    const uptimeText = document.getElementById("systemUptimeText");

    if (health && health.status === "healthy") {
      if (pill) {
        pill.className = "api-status-pill";
        pill.querySelector(".pill-text").textContent = "API Connected";
      }
      if (statusText) statusText.textContent = "Core ML Online";
      if (uptimeText) uptimeText.textContent = `${health.loaded_models.length}/5 Models Active`;
    } else {
      if (pill) {
        pill.className = "api-status-pill offline";
        pill.querySelector(".pill-text").textContent = "Backend Offline";
      }
      if (statusText) statusText.textContent = "Backend Offline";
      if (uptimeText) uptimeText.textContent = "Run 'python server.py'";
    }
  },

  async refreshTelemetry() {
    this.showToast("Refreshing environmental models and telemetry...", "info");
    await this.checkHealth();
    
    // Re-initialize active view
    const hash = window.location.hash.replace("#", "").trim() || "dashboard";
    window.Navigation.triggerViewInit(hash);
    
    setTimeout(() => {
      this.showToast("Telemetry refreshed successfully!", "success");
    }, 600);
  },

  showToast(message, type = "info") {
    const container = document.getElementById("toastContainer");
    if (!container) return;

    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;

    let iconName = "info";
    if (type === "success") iconName = "check-circle";
    else if (type === "danger") iconName = "alert-circle";
    else if (type === "warning") iconName = "alert-triangle";

    // Build with DOM nodes so the message is inserted as text, never parsed as
    // HTML (prevents DOM-XSS if a server-provided message ever contains markup).
    const icon = document.createElement("i");
    icon.setAttribute("data-lucide", iconName);
    const span = document.createElement("span");
    span.textContent = message;
    toast.append(icon, span);

    container.appendChild(toast);
    if (window.lucide) window.lucide.createIcons();

    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transform = "translateX(20px)";
      toast.style.transition = "all 0.3s ease";
      setTimeout(() => toast.remove(), 300);
    }, 4000);
  },

  exportPredictionReport(disaster) {
    let result = null;
    if (disaster === "flood" && window.FloodPredictor) result = window.FloodPredictor.lastResult;
    else if (disaster === "earthquakes" && window.EarthquakePredictor) result = window.EarthquakePredictor.lastResult;
    else if (disaster === "landslide" && window.LandslidePredictor) result = window.LandslidePredictor.lastResult;
    else if (disaster === "drought" && window.DroughtPredictor) result = window.DroughtPredictor.lastResult;
    else if (disaster === "heatwave" && window.HeatwavePredictor) result = window.HeatwavePredictor.lastResult;

    if (!result) {
      this.showToast("No prediction generated yet to export.", "warning");
      return;
    }

    const jsonStr = "data:text/json;charset=utf-8," + encodeURIComponent(JSON.stringify(result, null, 2));
    const link = document.createElement("a");
    link.setAttribute("href", jsonStr);
    link.setAttribute("download", `${disaster}_prediction_report.json`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    this.showToast(`Exported ${disaster}_prediction_report.json`, "success");
  }
};

// Auto start on page ready
document.addEventListener("DOMContentLoaded", () => {
  window.App.init();
});
