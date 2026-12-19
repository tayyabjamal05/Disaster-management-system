/**
 * DISASTER AI - Earthquake Analysis Controller
 */

window.EarthquakePredictor = {
  lastResult: null,

  fillScenario(type) {
    const lat = document.getElementById("eq_lat");
    const lon = document.getElementById("eq_lon");
    const depth = document.getElementById("eq_depth");
    const nst = document.getElementById("eq_nst");
    const gap = document.getElementById("eq_gap");
    const rms = document.getElementById("eq_rms");
    const depthError = document.getElementById("eq_depthError");

    if (type === "minor") {
      lat.value = 36.194; lon.value = 71.022; depth.value = 110.0;
      nst.value = 14; gap.value = 135.0; rms.value = 0.62; depthError.value = 12.5;
      window.App.showToast("Loaded Scenario: Minor Tremor (< 4.5 M)", "info");
    } else if (type === "moderate") {
      lat.value = 34.50; lon.value = 73.20; depth.value = 35.0;
      nst.value = 48; gap.value = 72.0; rms.value = 0.94; depthError.value = 6.0;
      window.App.showToast("Loaded Scenario: Moderate Earthquake (5.0 M)", "warning");
    } else if (type === "major") {
      lat.value = 35.05; lon.value = 72.85; depth.value = 12.0;
      nst.value = 115; gap.value = 38.0; rms.value = 1.35; depthError.value = 2.4;
      window.App.showToast("Loaded Scenario: Major Severe Seismic Event (>= 5.5 M)", "danger");
    }
  },

  reset() {
    document.getElementById("earthquakeForm").reset();
    document.getElementById("eq_lat").value = 36.194;
    document.getElementById("eq_lon").value = 71.022;
    document.getElementById("eq_depth").value = 76.7;
    document.getElementById("eq_nst").value = 24;
    document.getElementById("eq_gap").value = 98.8;
    document.getElementById("eqPlaceholder").classList.remove("hidden");
    document.getElementById("eqActiveResult").classList.add("hidden");
    window.App.showToast("Earthquake parameters reset to defaults", "info");
  },

  async predict(e) {
    e.preventDefault();
    const btn = document.getElementById("eqSubmitBtn");
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" class="animate-spin"></i> Analyzing Seismic Telemetry...`;
    if (window.lucide) window.lucide.createIcons();

    const year = parseFloat(document.getElementById("eq_year").value) || 2024;
    const month = parseFloat(document.getElementById("eq_month").value) || 7;
    const hour = parseFloat(document.getElementById("eq_hour").value) || 12;
    const day = 15;
    const day_of_year = Math.min(365, Math.max(1, Math.round(month * 30.4 + day)));

    const features = {
      latitude: parseFloat(document.getElementById("eq_lat").value),
      longitude: parseFloat(document.getElementById("eq_lon").value),
      depth: parseFloat(document.getElementById("eq_depth").value),
      nst: parseFloat(document.getElementById("eq_nst").value),
      gap: parseFloat(document.getElementById("eq_gap").value),
      rms: parseFloat(document.getElementById("eq_rms").value),
      depthError: parseFloat(document.getElementById("eq_depthError").value),
      year,
      month,
      day,
      hour,
      day_of_year
    };

    const clf_model = document.getElementById("eq_clf_model").value;
    const reg_model = document.getElementById("eq_reg_model").value;

    try {
      const res = await window.API.predict("earthquakes", { features, clf_model, reg_model });
      this.lastResult = res;
      this.renderResults(res);
      window.App.showToast("Seismic event evaluated successfully!", "success");
    } catch (err) {
      window.App.showToast(`Seismic evaluation failed: ${err.message}`, "danger");
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="play" class="btn-icon"></i> Analyze Earthquake Event`;
      if (window.lucide) window.lucide.createIcons();
    }
  },

  renderResults(res) {
    document.getElementById("eqPlaceholder").classList.add("hidden");
    document.getElementById("eqActiveResult").classList.remove("hidden");

    const clf = res.classification;
    const reg = res.regression;

    const badge = document.getElementById("eqRiskBadge");
    badge.textContent = `${clf.risk_level} Hazard`;
    badge.className = `result-pill ${clf.risk_level === 'High' ? 'badge-rose' : clf.risk_level === 'Moderate' ? 'badge-amber' : 'badge-success'}`;

    document.getElementById("eqInferenceTime").textContent = `Latency: ${res.inference_time_ms} ms (${clf.model_used})`;
    document.getElementById("eqClassTitle").textContent = clf.label;
    document.getElementById("eqClassDesc").textContent = clf.description;

    // Magnitude display
    const mag = reg.details.richter_magnitude || reg.raw_value;
    document.getElementById("eqPredictedMag").textContent = `M ${mag.toFixed(2)}`;
    
    // Estimate energy in gigajoules: 10^(1.5 * mag + 4.8) Joules
    const joules = Math.pow(10, 1.5 * mag + 4.8);
    const terajoules = (joules / 1e12).toFixed(1);
    document.getElementById("eqEnergyEquiv").textContent = `~${terajoules} Terajoules`;

    // Severity gauge
    const score = clf.risk_score || 50;
    document.getElementById("eqGaugeVal").textContent = `Severity Score: ${score}/100`;
    const bar = document.getElementById("eqProgressBar");
    bar.style.width = `${score}%`;
    bar.className = `progress-bar-fill ${score > 70 ? 'bg-danger' : score > 40 ? 'bg-warning' : 'bg-success'}`;

    // Probabilities
    const probList = document.getElementById("eqProbList");
    const classLabels = ["Light (<4.5 M)", "Moderate (4.5-5.5 M)", "Strong (>=5.5 M)"];
    probList.innerHTML = Object.entries(clf.probabilities || {}).map(([idx, prob]) => {
      const pct = (prob * 100).toFixed(1);
      return `
        <div class="prob-item">
          <span style="min-width: 130px;">${classLabels[idx] || `Class ${idx}`}</span>
          <div class="prob-track">
            <div class="prob-fill ${idx == 2 ? 'bg-danger' : idx == 1 ? 'bg-warning' : 'bg-success'}" style="width: ${pct}%;"></div>
          </div>
          <span class="prob-percent">${pct}%</span>
        </div>
      `;
    }).join("");

    // Telemetry radar
    const radarLabels = ["Stations (nst)", "Focal Depth", "Gap Focus (360-gap)", "RMS Arrival", "Latitude Scale"];
    const inputVals = [
      Math.min(100, (res.input_features.nst / 100) * 100),
      Math.min(100, (res.input_features.depth / 200) * 100),
      Math.max(0, ((360 - res.input_features.gap) / 360) * 100),
      Math.min(100, (res.input_features.rms / 2.0) * 100),
      Math.min(100, (res.input_features.latitude / 50) * 100)
    ];
    const medians = [24, 38, 72, 47, 72];

    window.ChartHelpers.createRadarChart("eqFeatureChart", radarLabels, [
      { label: "Active Seismic Event", data: inputVals, borderColor: "#8b5cf6", backgroundColor: "rgba(139, 92, 246, 0.2)" },
      { label: "Regional Baseline Median", data: medians, borderColor: "#94a3b8", backgroundColor: "rgba(148, 163, 184, 0.1)" }
    ]);
  }
};
