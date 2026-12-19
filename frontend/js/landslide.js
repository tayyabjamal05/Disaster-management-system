/**
 * DISASTER AI - Landslide Hazard Controller
 */

window.LandslidePredictor = {
  lastResult: null,

  fillScenario(type) {
    const lat = document.getElementById("ls_lat");
    const lon = document.getElementById("ls_lon");
    const cat = document.getElementById("ls_category");
    const trigger = document.getElementById("ls_trigger");
    const setting = document.getElementById("ls_setting");
    const accuracy = document.getElementById("ls_accuracy");
    const pop = document.getElementById("ls_log_pop");

    if (type === "small") {
      lat.value = 28.0; lon.value = 70.2;
      cat.value = "6"; trigger.value = "11"; setting.value = "7";
      accuracy.value = "3"; pop.value = 7.2;
      window.App.showToast("Loaded Scenario: Small Localized Rockfall", "info");
    } else if (type === "medium") {
      lat.value = 34.15; lon.value = 73.55;
      cat.value = "3"; trigger.value = "8"; setting.value = "3";
      accuracy.value = "4"; pop.value = 9.1;
      window.App.showToast("Loaded Scenario: Medium Slope Displacement", "warning");
    } else if (type === "large") {
      lat.value = 35.85; lon.value = 74.25;
      cat.value = "4"; trigger.value = "3"; setting.value = "5";
      accuracy.value = "1"; pop.value = 11.5;
      window.App.showToast("Loaded Scenario: Major Catastrophic Mass Wasting", "danger");
    }
  },

  reset() {
    document.getElementById("landslideForm").reset();
    document.getElementById("ls_lat").value = 28.005;
    document.getElementById("ls_lon").value = 70.208;
    document.getElementById("ls_log_pop").value = 9.07;
    document.getElementById("lsPlaceholder").classList.remove("hidden");
    document.getElementById("lsActiveResult").classList.add("hidden");
    window.App.showToast("Landslide parameters reset", "info");
  },

  async predict(e) {
    e.preventDefault();
    const btn = document.getElementById("lsSubmitBtn");
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" class="animate-spin"></i> Modeling Geomorphology...`;
    if (window.lucide) window.lucide.createIcons();

    const year = 2024;
    const month = 7;
    const day = 16;
    const day_of_year = 196;

    const features = {
      latitude: parseFloat(document.getElementById("ls_lat").value),
      longitude: parseFloat(document.getElementById("ls_lon").value),
      year,
      month,
      day,
      day_of_year,
      landslide_category: parseFloat(document.getElementById("ls_category").value),
      landslide_trigger: parseFloat(document.getElementById("ls_trigger").value),
      landslide_setting: parseFloat(document.getElementById("ls_setting").value),
      location_accuracy: parseFloat(document.getElementById("ls_accuracy").value),
      country_name: parseFloat(document.getElementById("ls_country").value),
      log_admin_pop: parseFloat(document.getElementById("ls_log_pop").value)
    };

    const clf_model = document.getElementById("ls_clf_model").value;
    const reg_model = document.getElementById("ls_reg_model").value;

    try {
      const res = await window.API.predict("landslide", { features, clf_model, reg_model });
      this.lastResult = res;
      this.renderResults(res);
      window.App.showToast("Landslide hazard predicted successfully!", "success");
    } catch (err) {
      window.App.showToast(`Landslide prediction failed: ${err.message}`, "danger");
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="play" class="btn-icon"></i> Predict Landslide Scale`;
      if (window.lucide) window.lucide.createIcons();
    }
  },

  renderResults(res) {
    document.getElementById("lsPlaceholder").classList.add("hidden");
    document.getElementById("lsActiveResult").classList.remove("hidden");

    const clf = res.classification;
    const reg = res.regression;

    const badge = document.getElementById("lsRiskBadge");
    badge.textContent = `${clf.risk_level} Scale`;
    badge.className = `result-pill ${clf.risk_level === 'High' ? 'badge-rose' : clf.risk_level === 'Moderate' ? 'badge-amber' : 'badge-success'}`;

    document.getElementById("lsInferenceTime").textContent = `Latency: ${res.inference_time_ms} ms (${clf.model_used})`;
    document.getElementById("lsClassTitle").textContent = clf.label;
    document.getElementById("lsClassDesc").textContent = clf.description;

    const km = reg.details.estimated_proximity_km || 5.08;
    document.getElementById("lsEstDist").textContent = `${km} km Proximity`;
    document.getElementById("lsRawLogDist").textContent = `${reg.raw_value.toFixed(4)} [${reg.model_used}]`;

    const score = clf.risk_score || 50;
    document.getElementById("lsGaugeVal").textContent = `${score} / 100`;
    const bar = document.getElementById("lsProgressBar");
    bar.style.width = `${score}%`;
    bar.className = `progress-bar-fill ${score > 70 ? 'bg-danger' : score > 40 ? 'bg-warning' : 'bg-success'}`;

    const probList = document.getElementById("lsProbList");
    const classLabels = ["Small (0)", "Medium (1)", "Large / Very Large (2)"];
    probList.innerHTML = Object.entries(clf.probabilities || {}).map(([idx, prob]) => {
      const pct = (prob * 100).toFixed(1);
      return `
        <div class="prob-item">
          <span style="min-width: 120px;">${classLabels[idx] || `Class ${idx}`}</span>
          <div class="prob-track">
            <div class="prob-fill ${idx == 2 ? 'bg-danger' : idx == 1 ? 'bg-warning' : 'bg-success'}" style="width: ${pct}%;"></div>
          </div>
          <span class="prob-percent">${pct}%</span>
        </div>
      `;
    }).join("");

    const radarLabels = ["Trigger Severity", "Slope Setting", "Admin Pop Exps", "Latitude", "Longitude"];
    const inputVals = [
      (res.input_features.landslide_trigger / 11) * 100,
      (res.input_features.landslide_setting / 10) * 100,
      Math.min(100, (res.input_features.log_admin_pop / 15) * 100),
      Math.min(100, (res.input_features.latitude / 50) * 100),
      Math.min(100, (res.input_features.longitude / 100) * 100)
    ];
    const medians = [27, 90, 60, 56, 70];

    window.ChartHelpers.createRadarChart("lsFeatureChart", radarLabels, [
      { label: "Active Terrain Factors", data: inputVals, borderColor: "#f59e0b", backgroundColor: "rgba(245, 158, 11, 0.2)" },
      { label: "Global Catalog Baseline", data: medians, borderColor: "#94a3b8", backgroundColor: "rgba(148, 163, 184, 0.1)" }
    ]);
  }
};
