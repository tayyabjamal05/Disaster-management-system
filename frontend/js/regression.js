/**
 * DISASTER AI - Regression Analytics Controller
 * Benchmarks continuous severity predictions across all five domains
 */

window.RegressionAnalytics = {
  data: null,
  currentFilter: "all",

  async init() {
    this.data = await window.API.getResults();
    if (this.data && this.data.regression) {
      this.renderTable();
      this.renderCharts();
    }
  },

  filterDisaster(disaster) {
    this.currentFilter = disaster;
    this.renderTable();
  },

  renderTable() {
    const tbody = document.getElementById("regResultsBody");
    if (!tbody) return;

    if (!this.data || !this.data.regression) {
      tbody.innerHTML = `<tr><td colspan="7" class="table-state-cell text-danger"><i data-lucide="alert-circle"></i> Regression results are unavailable. Check the server connection and reload.</td></tr>`;
      if (window.lucide) window.lucide.createIcons();
      return;
    }

    let rows = this.data.regression;
    if (this.currentFilter !== "all") {
      rows = rows.filter(r => r.disaster.toLowerCase() === this.currentFilter.toLowerCase());
    }

    if (rows.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" class="table-state-cell text-muted">No regression results match the selected filter.</td></tr>`;
      return;
    }

    const targetDesc = {
      earthquakes: "Richter Magnitude (mag)",
      landslide: "Log Gazetteer Proximity (km)",
      heatwave: "Max Temperature (°C)",
      drought: "SPEI-3 Month Aridity Index",
      flood: "Log Affected Population"
    };

    tbody.innerHTML = rows.map(r => {
      const mae = r.mae.toFixed(4);
      const rmse = r.rmse.toFixed(4);
      const r2 = r.r2.toFixed(4);

      let ratingBadge = '<span class="badge badge-success">High Fit</span>';
      if (r.r2 < 0.2) {
        ratingBadge = '<span class="badge badge-amber">Exploratory</span>';
      } else if (r.r2 < 0.6) {
        ratingBadge = '<span class="badge badge-blue">Moderate Fit</span>';
      }

      return `
        <tr>
          <td><strong class="uppercase text-xs font-mono">${r.disaster}</strong></td>
          <td class="text-xs text-muted">${targetDesc[r.disaster] || r.disaster}</td>
          <td>${r.model}</td>
          <td class="font-mono text-muted">${mae}</td>
          <td class="font-mono text-muted">${rmse}</td>
          <td><strong class="font-mono ${r.r2 > 0.5 ? 'text-emerald' : 'text-blue'}">${r2}</strong></td>
          <td>${ratingBadge}</td>
        </tr>
      `;
    }).join("");
  },

  renderCharts() {
    if (!this.data || !this.data.regression) return;

    const disasters = ["drought", "heatwave", "earthquakes", "flood", "landslide"];
    const models = ["Random Forest Regressor", "XGBoost Regressor", "Linear Regression", "Decision Tree Regressor"];
    const palette = ["#10b981", "#06b6d4", "#2563eb", "#f59e0b"];

    // 1. R2 Chart
    const r2Datasets = models.map((m, idx) => {
      const vals = disasters.map(d => {
        const item = this.data.regression.find(r => r.disaster === d && r.model === m);
        return item ? Math.max(0, item.r2) : 0;
      });
      return {
        label: m,
        data: vals,
        backgroundColor: palette[idx],
        borderRadius: 4
      };
    });

    const displayLabels = ["Drought (SPEI-3)", "Heatwave (TMAX)", "Earthquake (Mag)", "Flood (Log Aff)", "Landslide (Dist)"];
    window.ChartHelpers.createBarChart("regR2Chart", displayLabels, r2Datasets, {
      scales: {
        y: { max: 1.0, min: 0.0 }
      }
    });

    // 2. MAE Chart
    const maeDatasets = models.map((m, idx) => {
      const vals = disasters.map(d => {
        const item = this.data.regression.find(r => r.disaster === d && r.model === m);
        return item ? item.mae : 0;
      });
      return {
        label: m,
        data: vals,
        backgroundColor: palette[idx],
        borderRadius: 4
      };
    });

    window.ChartHelpers.createBarChart("regMaeChart", displayLabels, maeDatasets);
  },

  exportCSV() {
    if (!this.data || !this.data.regression) return;
    const headers = ["Disaster", "Model", "MAE", "RMSE", "R2_Score"];
    const rows = this.data.regression.map(r => [
      r.disaster, `"${r.model}"`, r.mae, r.rmse, r.r2
    ]);

    const csvContent = "data:text/csv;charset=utf-8," + [headers.join(","), ...rows.map(e => e.join(","))].join("\n");
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement("a");
    link.setAttribute("href", encodedUri);
    link.setAttribute("download", "regression_results.csv");
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.App.showToast("Exported regression_results.csv", "success");
  }
};
