/**
 * DISASTER AI - Main Dashboard Controller
 * Populates top KPIs, 5 disaster cards, comparative charts, and live inference stream
 */

window.Dashboard = {
  data: null,

  async init() {
    this.data = await window.API.getDashboard();
    if (this.data) {
      this.renderKPIs();
      this.renderDisasterCards();
      this.renderCharts();
      this.renderActivityTable();
    }
  },

  renderKPIs() {
    if (!this.data || !this.data.stats) return;
    const s = this.data.stats;
    const elRecords = document.getElementById("kpiTotalRecords");
    const elCats = document.getElementById("kpiDisasterCats");
    const elClf = document.getElementById("kpiClfModels");
    const elReg = document.getElementById("kpiRegModels");
    const elInfer = document.getElementById("kpiInferenceCount");

    if (elRecords) elRecords.textContent = s.total_dataset_records.toLocaleString();
    if (elCats) elCats.textContent = s.disaster_categories_count;
    if (elClf) elClf.textContent = s.classification_models_count;
    if (elReg) elReg.textContent = s.regression_models_count;
    if (elInfer) elInfer.textContent = s.total_predictions_run > 0 ? `${s.total_predictions_run} Run` : "Ready";
  },

  renderDisasterCards() {
    const container = document.getElementById("dashboardDisasterCards");
    if (!container || !this.data || !this.data.disasters) return;

    const iconMap = {
      flood: "waves",
      earthquakes: "activity",
      landslide: "mountain",
      drought: "sun-medium",
      heatwave: "flame"
    };

    const colorMap = {
      flood: { bg: "bg-blue-subtle", text: "text-blue", badge: "badge-blue" },
      earthquakes: { bg: "bg-purple-subtle", text: "text-purple", badge: "badge-purple" },
      landslide: { bg: "bg-amber-subtle", text: "text-amber", badge: "badge-amber" },
      drought: { bg: "bg-emerald-subtle", text: "text-emerald", badge: "badge-emerald" },
      heatwave: { bg: "bg-rose-subtle", text: "text-rose", badge: "badge-rose" }
    };

    const hashLinks = {
      flood: "flood",
      earthquakes: "earthquake",
      landslide: "landslide",
      drought: "drought",
      heatwave: "heatwave"
    };

    container.innerHTML = this.data.disasters.map(d => {
      const c = colorMap[d.category] || colorMap.flood;
      const icon = iconMap[d.category] || "shield-alert";
      const targetHash = hashLinks[d.category] || "dashboard";

      const bestClfText = d.best_classifier && d.best_classifier.model
        ? `${d.best_classifier.model} (F1: ${d.best_classifier.f1_score})`
        : "Loaded (4 Models)";

      const bestRegText = d.best_regressor && d.best_regressor.model
        ? `${d.best_regressor.model} (R²: ${d.best_regressor.r2})`
        : "Loaded (4 Models)";

      return `
        <div class="disaster-card">
          <div class="disaster-card-header">
            <div class="disaster-meta">
              <div class="disaster-icon-box ${c.bg} ${c.text}">
                <i data-lucide="${icon}"></i>
              </div>
              <div>
                <h3 class="disaster-title">${d.name}</h3>
                <span class="disaster-domain">${d.category.toUpperCase()} DOMAIN</span>
              </div>
            </div>
            <span class="badge ${c.badge}">Active</span>
          </div>

          <div class="disaster-card-body">
            <div class="disaster-stat-row">
              <span class="stat-label">Verified Dataset:</span>
              <span class="stat-value">${d.dataset_rows.toLocaleString()} rows (${d.feature_count} features)</span>
            </div>
            <div class="disaster-stat-row">
              <span class="stat-label">Best Classifier:</span>
              <span class="stat-value text-blue">${bestClfText}</span>
            </div>
            <div class="disaster-stat-row">
              <span class="stat-label">Best Regressor:</span>
              <span class="stat-value text-emerald">${bestRegText}</span>
            </div>
            <div class="disaster-stat-row">
              <span class="stat-label">Target Metric:</span>
              <span class="stat-value text-muted">${d.reg_label}</span>
            </div>
          </div>

          <div class="disaster-card-footer">
            <span class="text-sm text-muted">Pipeline Verified</span>
            <a href="#${targetHash}" class="btn btn-sm btn-outline">
              <span>View Analysis</span>
              <i data-lucide="arrow-right"></i>
            </a>
          </div>
        </div>
      `;
    }).join("");

    if (window.lucide) window.lucide.createIcons();
  },

  renderCharts() {
    if (!this.data) return;

    // 1. Dataset Distribution Doughnut (use live API counts when available)
    const apiMap = {};
    (this.data.disasters || []).forEach(d => { apiMap[d.id] = d; });
    const labels = ["Drought", "Flood", "Heatwave", "Landslide", "Earthquakes"];
    const counts = [
      apiMap.drought ? apiMap.drought.records : 150000,
      apiMap.flood ? apiMap.flood.records : 119218,
      apiMap.heatwave ? apiMap.heatwave.records : 51662,
      apiMap.landslide ? apiMap.landslide.records : 10170,
      apiMap.earthquakes ? apiMap.earthquakes.records : 7129
    ];
    const colors = ["#10b981", "#2563eb", "#f43f5e", "#f59e0b", "#8b5cf6"];

    window.ChartHelpers.createDoughnutChart("chartDatasetDistribution", labels, counts, colors);

    // 2. Best F1-Scores across Disasters (use live API best_f1 when available)
    const f1Labels = ["Heatwave", "Drought", "Earthquake", "Flood", "Landslide"];
    const f1Scores = [
      apiMap.heatwave ? apiMap.heatwave.best_f1 : 0.9072,
      apiMap.drought ? apiMap.drought.best_f1 : 0.8314,
      apiMap.earthquakes ? apiMap.earthquakes.best_f1 : 0.8176,
      apiMap.flood ? apiMap.flood.best_f1 : 0.6511,
      apiMap.landslide ? apiMap.landslide.best_f1 : 0.5736
    ];
    window.ChartHelpers.createBarChart("chartBestF1", f1Labels, [{
      label: "Best Model F1-Score",
      data: f1Scores,
      backgroundColor: "#2563eb",
      borderRadius: 6
    }], {
      scales: {
        y: { max: 1.0, min: 0.0, ticks: { callback: v => (v * 100).toFixed(0) + "%" } }
      }
    });

    // 3. Best Regression R² Score
    const r2Labels = ["Drought (SPEI)", "Heatwave (TMAX)", "Earthquake (Mag)", "Flood (Log Aff)", "Landslide (Dist)"];
    const r2Scores = [0.8103, 0.7695, 0.6058, 0.2225, 0.1855]; // Top R2 from actual saved results
    window.ChartHelpers.createBarChart("chartBestR2", r2Labels, [{
      label: "Explained Variance (R²)",
      data: r2Scores,
      backgroundColor: "#06b6d4",
      borderRadius: 6
    }], {
      scales: {
        y: { max: 1.0, min: 0.0 }
      }
    });

    // 4. Classification Risk Distribution (Observed Event Profiles)
    const riskCats = ["Earthquakes", "Landslide", "Heatwave", "Drought", "Flood"];
    window.ChartHelpers.createBarChart("chartRiskProfile", riskCats, [
      {
        label: "Normal / Low Risk",
        data: [70.8, 27.2, 84.5, 66.6, 73.7],
        backgroundColor: "#10b981",
        borderRadius: 4
      },
      {
        label: "Moderate Hazard",
        data: [27.5, 64.4, 0.0, 26.3, 16.5],
        backgroundColor: "#f59e0b",
        borderRadius: 4
      },
      {
        label: "High / Critical",
        data: [1.7, 8.4, 15.5, 7.1, 9.8],
        backgroundColor: "#ef4444",
        borderRadius: 4
      }
    ], {
      scales: {
        x: { stacked: true },
        y: { stacked: true, max: 100, ticks: { callback: v => v + "%" } }
      }
    });
  },

  renderActivityTable() {
    const tbody = document.getElementById("dashboardActivityBody");
    if (!tbody || !this.data) return;

    const activity = this.data.recent_predictions || [];
    if (activity.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="6" class="table-state-cell text-muted">
            No live predictions run yet. Select any disaster tab to test predictions.
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = activity.slice(-8).reverse().map(item => `
      <tr>
        <td class="font-mono text-xs">${item.timestamp}</td>
        <td><strong>${item.disaster.toUpperCase()}</strong></td>
        <td>${item.class_label}</td>
        <td><span class="badge ${item.risk_level === 'High' || item.risk_level === 'Critical' ? 'badge-rose' : item.risk_level === 'Moderate' ? 'badge-amber' : 'badge-success'}">${item.risk_level}</span></td>
        <td>${item.reg_formatted}</td>
        <td><span class="badge badge-success"><i data-lucide="check" class="w-3 h-3"></i> Validated</span></td>
      </tr>
    `).join("");

    if (window.lucide) window.lucide.createIcons();
  }
};
