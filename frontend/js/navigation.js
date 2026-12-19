/**
 * DISASTER AI - Navigation Controller
 * Handles SPA hash routing, sidebar drawer, and page headings
 */

window.Navigation = {
  PAGE_TITLES: {
    dashboard: { title: "Main Dashboard", subtitle: "Real-time Multi-Disaster Environmental Monitoring & Telemetry" },
    disasters: { title: "Disaster Records", subtitle: "Incident Registry - Create, Track, Update & Archive Disaster Events" },
    map: { title: "Disaster GIS Map", subtitle: "Interactive Geospatial Layer - OpenStreetMap Base Map & Live Disaster Points" },
    flood: { title: "Flood Inundation Prediction", subtitle: "Hydrological Hazard Modeling & Affected Population Estimation" },
    earthquake: { title: "Earthquake Severity Analysis", subtitle: "Seismic Station Telemetry & Richter Magnitude Estimation" },
    landslide: { title: "Landslide Hazard Assessment", subtitle: "Terrain Trigger Evaluation & Spatial Displacement Hazard" },
    drought: { title: "Drought Severity Prediction", subtitle: "Multi-Scalar Atmospheric Moisture & SPEI-3 Aridity Tracking" },
    heatwave: { title: "Extreme Heatwave Forecast", subtitle: "Thermal Climatology, Lag Dynamics & Critical 40°C Alerts" },
    classification: { title: "Classification Models Analytics", subtitle: "Cross-Disaster F1 Benchmarks, Accuracies & Confusion Matrices" },
    regression: { title: "Regression Models Analytics", subtitle: "Continuous Hazard Estimation, Residuals, MAE & R² Variance" },
    datasets: { title: "Dataset Management & Corpora", subtitle: "Inspection, Search, Previews & Downloads of Verified Datasets" },
    results: { title: "Results, Reports & Visual Artifacts", subtitle: "Executive Assessment Summaries and High-Resolution Plot Gallery" },
    "login-history": { title: "Login History", subtitle: "Authentication Audit Trail - Sign-in & Failed Attempt Log" }
  },

  init() {
    window.addEventListener("hashchange", () => this.handleRoute());
    
    // Sidebar toggle for mobile
    const toggleBtn = document.getElementById("menuToggleBtn");
    const closeBtn = document.getElementById("sidebarCloseBtn");
    const backdrop = document.getElementById("sidebarBackdrop");
    const sidebar = document.getElementById("sidebar");

    if (toggleBtn) {
      toggleBtn.addEventListener("click", () => {
        sidebar.classList.add("mobile-open");
        backdrop.classList.add("active");
      });
    }

    const closeSidebar = () => {
      sidebar.classList.remove("mobile-open");
      backdrop.classList.remove("active");
    };

    if (closeBtn) closeBtn.addEventListener("click", closeSidebar);
    if (backdrop) backdrop.addEventListener("click", closeSidebar);

    // Initial route
    this.handleRoute();
  },

  handleRoute() {
    const rawHash = window.location.hash.replace("#", "").trim();
    const pageId = this.PAGE_TITLES[rawHash] ? rawHash : "dashboard";

    // 1. Update active sidebar item
    document.querySelectorAll(".nav-item").forEach(item => {
      const match = item.getAttribute("data-page") === pageId;
      item.classList.toggle("active", match);
    });

    // 2. Switch visible page view
    document.querySelectorAll(".page-view").forEach(view => {
      const match = view.id === `view-${pageId}`;
      view.classList.toggle("active", match);
    });

    // 3. Update topbar headings
    const meta = this.PAGE_TITLES[pageId] || this.PAGE_TITLES.dashboard;
    const headingEl = document.getElementById("currentPageHeading");
    const subHeadingEl = document.getElementById("currentPageSubheading");
    if (headingEl) headingEl.textContent = meta.title;
    if (subHeadingEl) subHeadingEl.textContent = meta.subtitle;

    // 4. Close mobile sidebar
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebarBackdrop");
    if (sidebar) sidebar.classList.remove("mobile-open");
    if (backdrop) backdrop.classList.remove("active");

    // 5. Trigger view-specific data refresh
    this.triggerViewInit(pageId);

    // Re-create lucide icons for newly displayed view
    if (window.lucide) window.lucide.createIcons();
    window.scrollTo({ top: 0, behavior: "smooth" });
  },

  triggerViewInit(pageId) {
    if (pageId === "disasters" && window.DisasterRecords) {
      window.DisasterRecords.init();
    } else if (pageId === "map" && window.DisasterMap) {
      window.DisasterMap.init();
    } else if (pageId === "classification" && window.ClassificationAnalytics) {
      window.ClassificationAnalytics.init();
    } else if (pageId === "regression" && window.RegressionAnalytics) {
      window.RegressionAnalytics.init();
    } else if (pageId === "datasets" && window.DatasetManager) {
      window.DatasetManager.init();
    } else if (pageId === "results" && window.ResultsManager) {
      window.ResultsManager.init();
    } else if (pageId === "login-history" && window.LoginHistory) {
      window.LoginHistory.init();
    } else if (pageId === "dashboard" && window.Dashboard) {
      window.Dashboard.init();
    }
  }
};
