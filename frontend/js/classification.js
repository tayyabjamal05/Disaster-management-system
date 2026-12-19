/**
 * DISASTER AI - Classification Analytics Controller
 * Handles model benchmarks, interactive confusion matrix viewer, and feature importance
 */

window.ClassificationAnalytics = {
  data: null,
  currentFilter: "all",

  async init() {
    this.data = await window.API.getResults();
    if (this.data && this.data.classification) {
      this.renderTable();
      this.renderComparisonChart();
      this.renderSelectedCM();
      this.loadFeatureImportance(document.getElementById("fiDisasterSelect").value || "drought");
    }
  },

  filterDisaster(disaster) {
    this.currentFilter = disaster;
    this.renderTable();
  },

  renderTable() {
    const tbody = document.getElementById("clfResultsBody");
    if (!tbody) return;

    if (!this.data || !this.data.classification) {
      tbody.innerHTML = `<tr><td colspan="7" class="table-state-cell text-danger"><i data-lucide="alert-circle"></i> Classification results are unavailable. Check the server connection and reload.</td></tr>`;
      if (window.lucide) window.lucide.createIcons();
      return;
    }

    let rows = this.data.classification;
    if (this.currentFilter !== "all") {
      rows = rows.filter(r => r.disaster.toLowerCase() === this.currentFilter.toLowerCase());
    }

    if (rows.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" class="table-state-cell text-muted">No classification results match the selected filter.</td></tr>`;
      return;
    }

    tbody.innerHTML = rows.map(r => {
      const accPct = (r.accuracy * 100).toFixed(2);
      const prec = r.precision.toFixed(4);
      const rec = r.recall.toFixed(4);
      const f1 = r.f1_score.toFixed(4);

      let tierBadge = '<span class="badge badge-success">High Tier</span>';
      if (r.f1_score < 0.6) {
        tierBadge = '<span class="badge badge-amber">Exploratory</span>';
      } else if (r.f1_score < 0.8) {
        tierBadge = '<span class="badge badge-blue">Production</span>';
      }

      return `
        <tr>
          <td><strong class="uppercase text-xs font-mono">${r.disaster}</strong></td>
          <td>${r.model}</td>
          <td><span class="font-mono font-semibold">${accPct}%</span></td>
          <td class="font-mono text-muted">${prec}</td>
          <td class="font-mono text-muted">${rec}</td>
          <td><strong class="font-mono text-blue">${f1}</strong></td>
          <td>${tierBadge}</td>
        </tr>
      `;
    }).join("");
  },

  renderComparisonChart() {
    if (!this.data || !this.data.classification) return;
    const disasters = ["heatwave", "drought", "earthquakes", "flood", "landslide"];
    const models = ["Random Forest", "XGBoost", "Decision Tree", "Logistic Regression"];
    const palette = ["#2563eb", "#06b6d4", "#f59e0b", "#64748b"];

    const datasets = models.map((modelName, idx) => {
      const scores = disasters.map(d => {
        const item = this.data.classification.find(r => r.disaster === d && r.model === modelName);
        return item ? item.f1_score : 0;
      });
      return {
        label: modelName,
        data: scores,
        backgroundColor: palette[idx],
        borderRadius: 4
      };
    });

    const displayLabels = ["Heatwave", "Drought", "Earthquake", "Flood", "Landslide"];
    window.ChartHelpers.createBarChart("clfComparisonChart", displayLabels, datasets, {
      scales: {
        y: { max: 1.0, min: 0.0, ticks: { callback: v => (v * 100).toFixed(0) + "%" } }
      }
    });
  },

  renderSelectedCM() {
    if (!this.data || !this.data.confusion_matrices) return;

    const disaster = document.getElementById("cmDisasterSelect").value;
    const model = document.getElementById("cmModelSelect").value;
    const tablePane = document.getElementById("cmTablePane");
    const plotImg = document.getElementById("cmPlotImg");

    // Update Matplotlib Plot image preview
    const safeModel = model.toLowerCase().replace(/\s+/g, "_");
    const plotFilename = `${disaster}_${safeModel}_cm.png`;
    const apiBase = window.API_BASE || "http://127.0.0.1:5000";
    plotImg.src = `${apiBase}/api/results/plots/${plotFilename}`;
    plotImg.onerror = function() {
      // Fallback to local static copy if running via VS Code Live Server
      this.onerror = null;
      this.src = `results/plots/${plotFilename}`;
    };
    plotImg.onclick = () => window.ResultsManager.openImageModal(plotImg.src, `${disaster.toUpperCase()} - ${model} Confusion Matrix`);

    // Find CM entry in results
    const entry = this.data.confusion_matrices.find(
      item => item.disaster === disaster && item.model === model
    );

    if (!entry || !entry.confusion_matrix) {
      tablePane.innerHTML = `<p class="text-muted">Confusion matrix data not available for this selection.</p>`;
      return;
    }

    const cm = entry.confusion_matrix;
    const n = cm.length;

    // Get class labels based on disaster
    let classLabels = [];
    if (disaster === "earthquakes") classLabels = ["Light (<4.5)", "Moderate (4.5-5.5)", "Strong (>=5.5)"];
    else if (disaster === "landslide") classLabels = ["Small", "Medium", "Large/V.Large"];
    else if (disaster === "heatwave") classLabels = ["Normal", "Heatwave"];
    else if (disaster === "drought") classLabels = ["Normal", "Mild/Mod", "Severe", "Extreme"];
    else if (disaster === "flood") classLabels = ["Low", "Moderate", "High"];
    else classLabels = Array.from({ length: n }, (_, i) => `Class ${i}`);

    // Compute max for heatmap intensity
    let maxVal = 1;
    cm.forEach(row => row.forEach(val => { if (val > maxVal) maxVal = val; }));

    let html = `
      <div class="table-responsive">
        <table class="cm-matrix-table">
          <thead>
            <tr>
              <th style="background: transparent; border: none;"></th>
              <th colspan="${n}" style="text-align: center; padding: 6px; font-weight: 700; color: var(--color-primary); font-size: 11px; text-transform: uppercase;">PREDICTED CLASS</th>
            </tr>
            <tr>
              <th style="padding: 6px; font-size: 10px; color: var(--text-muted);">ACTUAL</th>
              ${classLabels.map(l => `<th style="padding: 8px; font-size: 11px; text-align: center;">${l}</th>`).join("")}
            </tr>
          </thead>
          <tbody>
    `;

    for (let r = 0; r < n; r++) {
      html += `<tr>`;
      html += `<th style="padding: 8px; font-size: 11px; text-align: right; white-space: nowrap;">${classLabels[r]}</th>`;
      for (let c = 0; c < n; c++) {
        const val = cm[r][c];
        const isDiag = r === c;
        const opacity = Math.max(0.12, val / maxVal);
        const bg = isDiag ? `rgba(37, 99, 235, ${opacity})` : `rgba(239, 68, 68, ${opacity * 0.7})`;
        const textColor = opacity > 0.5 ? "#ffffff" : "var(--text-main)";

        html += `
          <td class="cm-cell" style="background: ${bg}; color: ${textColor};" title="Actual: ${classLabels[r]}, Predicted: ${classLabels[c]}">
            ${val.toLocaleString()}
          </td>
        `;
      }
      html += `</tr>`;
    }

    html += `
          </tbody>
        </table>
      </div>
      <div class="flex items-center justify-between text-xs text-muted mt-3">
        <span>Diagonal = Correct Predictions</span>
        <span>Accuracy: ${(entry.accuracy * 100).toFixed(1)}% | F1: ${entry.f1_score}</span>
      </div>
    `;

    tablePane.innerHTML = html;
  },

  async loadFeatureImportance(disaster) {
    const res = await window.API.getFeatureImportance(disaster);
    if (!res) return;

    let imps = res.classifier_importance["Random Forest"] || res.classifier_importance["XGBoost"] || {};
    const sorted = Object.entries(imps).sort((a, b) => b[1] - a[1]);
    const labels = sorted.map(x => x[0]);
    const values = sorted.map(x => x[1]);

    window.ChartHelpers.createBarChart("clfFeatureImportanceChart", labels, [{
      label: "Feature Importance Weight (Gini Index)",
      data: values,
      backgroundColor: "#2563eb",
      borderRadius: 4
    }], {
      indexAxis: "y",
      scales: {
        x: { beginAtZero: true }
      }
    });
  },

  exportCSV() {
    if (!this.data || !this.data.classification) return;
    const headers = ["Disaster", "Model", "Accuracy", "Precision", "Recall", "F1_Score"];
    const rows = this.data.classification.map(r => [
      r.disaster, `"${r.model}"`, r.accuracy, r.precision, r.recall, r.f1_score
    ]);

    const csvContent = "data:text/csv;charset=utf-8," + [headers.join(","), ...rows.map(e => e.join(","))].join("\n");
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement("a");
    link.setAttribute("href", encodedUri);
    link.setAttribute("download", "classification_results.csv");
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.App.showToast("Exported classification_results.csv", "success");
  }
};
