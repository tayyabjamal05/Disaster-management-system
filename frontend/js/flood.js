/**
 * DISASTER AI - Flood Prediction Controller
 */

window.FloodPredictor = {
  lastResult: null,

  fillScenario(type) {
    const lat = document.getElementById("flood_lat");
    const lon = document.getElementById("flood_lon");
    const subtype = document.getElementById("flood_disaster_subtype");
    const cpi = document.getElementById("flood_cpi");
    const country = document.getElementById("flood_country_code");
    const region = document.getElementById("flood_region_code");
    const subregion = document.getElementById("flood_subregion_code");

    if (type === "low") {
      lat.value = 10.178; lon.value = -65.8495;
      subtype.value = "3"; cpi.value = 64.26;
      country.value = 37; region.value = 5; subregion.value = 246;
      window.App.showToast("Loaded Scenario: Minor Hydrological Inundation", "info");
    } else if (type === "moderate") {
      lat.value = 31.52; lon.value = 74.35;
      subtype.value = "2"; cpi.value = 88.50;
      country.value = 18; region.value = 2; subregion.value = 120;
      window.App.showToast("Loaded Scenario: Moderate Riverine Flooding", "warning");
    } else if (type === "severe") {
      lat.value = 25.38; lon.value = 68.37;
      subtype.value = "3"; cpi.value = 125.0;
      country.value = 18; region.value = 2; subregion.value = 45;
      window.App.showToast("Loaded Scenario: Severe Catastrophic Flood Event", "danger");
    }
  },

  reset() {
    document.getElementById("floodForm").reset();
    document.getElementById("flood_lat").value = 10.178;
    document.getElementById("flood_lon").value = -65.8495;
    document.getElementById("flood_cpi").value = 64.26;
    document.getElementById("floodPlaceholder").classList.remove("hidden");
    document.getElementById("floodActiveResult").classList.add("hidden");
    window.App.showToast("Flood parameters reset to defaults", "info");
  },

  async predict(e) {
    e.preventDefault();
    const btn = document.getElementById("floodSubmitBtn");
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" class="animate-spin"></i> Processing Model Pipeline...`;
    if (window.lucide) window.lucide.createIcons();

    const year = parseFloat(document.getElementById("flood_year").value) || 2024;
    const month = parseFloat(document.getElementById("flood_month").value) || 7;
    const day = parseFloat(document.getElementById("flood_day").value) || 15;
    const day_of_year = Math.min(365, Math.max(1, Math.round(month * 30.4 + day)));

    const features = {
      lat: parseFloat(document.getElementById("flood_lat").value),
      lon: parseFloat(document.getElementById("flood_lon").value),
      year,
      month,
      day,
      day_of_year,
      "disaster subtype_code": parseFloat(document.getElementById("flood_disaster_subtype").value),
      country_code: parseFloat(document.getElementById("flood_country_code").value),
      subregion_code: parseFloat(document.getElementById("flood_subregion_code").value),
      region_code: parseFloat(document.getElementById("flood_region_code").value),
      origin_code: 539.0,
      cpi: parseFloat(document.getElementById("flood_cpi").value)
    };

    const clf_model = document.getElementById("flood_clf_model").value;
    const reg_model = document.getElementById("flood_reg_model").value;

    try {
      const res = await window.API.predict("flood", { features, clf_model, reg_model });
      this.lastResult = res;
      this.renderResults(res);
      window.App.showToast("Flood prediction generated successfully!", "success");
    } catch (err) {
      window.App.showToast(`Prediction failed: ${err.message}`, "danger");
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="play" class="btn-icon"></i> Generate Flood Prediction`;
      if (window.lucide) window.lucide.createIcons();
    }
  },

  renderResults(res) {
    document.getElementById("floodPlaceholder").classList.add("hidden");
    document.getElementById("floodActiveResult").classList.remove("hidden");

    const clf = res.classification;
    const reg = res.regression;

    // Badges & Headers
    const badge = document.getElementById("floodRiskBadge");
    badge.textContent = `${clf.risk_level} Risk`;
    badge.className = `result-pill ${clf.risk_level === 'High' ? 'badge-rose' : clf.risk_level === 'Moderate' ? 'badge-amber' : 'badge-success'}`;

    document.getElementById("floodInferenceTime").textContent = `Latency: ${res.inference_time_ms} ms (${clf.model_used})`;
    document.getElementById("floodClassTitle").textContent = clf.label;
    document.getElementById("floodClassDesc").textContent = clf.description;

    // Risk Gauge
    const score = clf.risk_score || 50;
    document.getElementById("floodRiskScore").textContent = `${score} / 100`;
    const bar = document.getElementById("floodRiskBar");
    bar.style.width = `${score}%`;
    bar.className = `progress-bar-fill ${score > 70 ? 'bg-danger' : score > 40 ? 'bg-warning' : 'bg-success'}`;

    // Regression
    const est = reg.details.estimated_affected_people || 0;
    document.getElementById("floodEstAffected").textContent = `${est.toLocaleString()} People (Est.)`;
    document.getElementById("floodRawLog").textContent = `${reg.raw_value.toFixed(4)} [${reg.model_used}]`;

    // Probabilities
    const probList = document.getElementById("floodProbList");
    const classLabels = ["Low Severity (0)", "Moderate Severity (1)", "High / Critical (2)"];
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

    // Radar feature comparison chart
    const radarLabels = ["Latitude", "Longitude", "Month", "CPI Index", "Disaster Subtype"];
    const inputVals = [
      Math.min(100, Math.abs(res.input_features.lat) * 1.5),
      Math.min(100, Math.abs(res.input_features.lon)),
      (res.input_features.month / 12) * 100,
      Math.min(100, (res.input_features.cpi / 150) * 100),
      (res.input_features["disaster subtype_code"] / 4) * 100
    ];
    const medians = [20, 45, 58, 43, 75];

    window.ChartHelpers.createRadarChart("floodFeatureChart", radarLabels, [
      { label: "Active Input Profile", data: inputVals, borderColor: "#2563eb", backgroundColor: "rgba(37, 99, 235, 0.2)" },
      { label: "Corpus Baseline Median", data: medians, borderColor: "#94a3b8", backgroundColor: "rgba(148, 163, 184, 0.1)" }
    ]);
  }
};
