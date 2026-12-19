/**
 * DISASTER AI - Heatwave Forecast Controller
 */

window.HeatwavePredictor = {
  lastResult: null,

  fillScenario(type) {
    const tlag1 = document.getElementById("hw_tmax_lag1");
    const tlag2 = document.getElementById("hw_tmax_lag2");
    const troll7 = document.getElementById("hw_tmax_roll7");
    const tmin1 = document.getElementById("hw_tmin_lag1");
    const plag1 = document.getElementById("hw_prcp_lag1");
    const proll7 = document.getElementById("hw_prcp_roll7");

    if (type === "normal") {
      tlag1.value = 29.5; tlag2.value = 29.0; troll7.value = 29.2;
      tmin1.value = 16.0; plag1.value = 2.0; proll7.value = 8.5;
      window.App.showToast("Loaded Scenario: Normal Seasonal Climatology (30°C)", "info");
    } else if (type === "elevated") {
      tlag1.value = 37.5; tlag2.value = 36.8; troll7.value = 37.0;
      tmin1.value = 24.0; plag1.value = 0.0; proll7.value = 0.0;
      window.App.showToast("Loaded Scenario: Elevated Heat (37°C)", "warning");
    } else if (type === "heatwave") {
      tlag1.value = 44.5; tlag2.value = 43.8; troll7.value = 43.5;
      tmin1.value = 29.5; plag1.value = 0.0; proll7.value = 0.0;
      window.App.showToast("Loaded Scenario: Severe Extreme Heatwave (> 40°C Critical Alert)", "danger");
    }
  },

  reset() {
    document.getElementById("heatwaveForm").reset();
    document.getElementById("hw_lat").value = 30.251;
    document.getElementById("hw_lon").value = 71.419;
    document.getElementById("hw_elevation").value = 353.0;
    document.getElementById("hw_tmax_lag1").value = 31.0;
    document.getElementById("hw_tmax_lag2").value = 31.0;
    document.getElementById("hw_tmax_roll7").value = 31.03;
    document.getElementById("hwPlaceholder").classList.remove("hidden");
    document.getElementById("hwActiveResult").classList.add("hidden");
    window.App.showToast("Heatwave parameters reset", "info");
  },

  async predict(e) {
    e.preventDefault();
    const btn = document.getElementById("hwSubmitBtn");
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" class="animate-spin"></i> Running Thermal Models...`;
    if (window.lucide) window.lucide.createIcons();

    const year = 2024;
    const month = 6;
    const day_of_year = 182;

    const features = {
      LATITUDE: parseFloat(document.getElementById("hw_lat").value),
      LONGITUDE: parseFloat(document.getElementById("hw_lon").value),
      ELEVATION: parseFloat(document.getElementById("hw_elevation").value),
      year,
      month,
      day_of_year,
      tmax_lag1: parseFloat(document.getElementById("hw_tmax_lag1").value),
      tmax_lag2: parseFloat(document.getElementById("hw_tmax_lag2").value),
      tmax_roll7_mean: parseFloat(document.getElementById("hw_tmax_roll7").value),
      tmin_lag1: parseFloat(document.getElementById("hw_tmin_lag1").value),
      prcp_lag1: parseFloat(document.getElementById("hw_prcp_lag1").value),
      prcp_roll7_sum: parseFloat(document.getElementById("hw_prcp_roll7").value)
    };

    const clf_model = document.getElementById("hw_clf_model").value;
    const reg_model = document.getElementById("hw_reg_model").value;

    try {
      const res = await window.API.predict("heatwave", { features, clf_model, reg_model });
      this.lastResult = res;
      this.renderResults(res);
      window.App.showToast("Thermal forecast generated successfully!", "success");
    } catch (err) {
      window.App.showToast(`Thermal prediction failed: ${err.message}`, "danger");
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="play" class="btn-icon"></i> Forecast Thermal Status`;
      if (window.lucide) window.lucide.createIcons();
    }
  },

  renderResults(res) {
    document.getElementById("hwPlaceholder").classList.add("hidden");
    document.getElementById("hwActiveResult").classList.remove("hidden");

    const clf = res.classification;
    const reg = res.regression;

    const badge = document.getElementById("hwRiskBadge");
    badge.textContent = `${clf.predicted_class === 1 ? 'Emergency' : 'Normal'} Status`;
    badge.className = `result-pill ${clf.predicted_class === 1 ? 'badge-rose' : 'badge-success'}`;

    document.getElementById("hwInferenceTime").textContent = `Latency: ${res.inference_time_ms} ms (${clf.model_used})`;
    document.getElementById("hwClassTitle").textContent = clf.label;
    document.getElementById("hwClassDesc").textContent = clf.description;

    const tmaxC = reg.details.tmax_celsius !== undefined ? reg.details.tmax_celsius : reg.raw_value;
    const tmaxF = reg.details.tmax_fahrenheit !== undefined ? reg.details.tmax_fahrenheit : (tmaxC * 9/5 + 32);

    const tmaxEl = document.getElementById("hwPredictedTmax");
    tmaxEl.textContent = `${tmaxC.toFixed(1)} °C`;
    tmaxEl.className = `reg-value ${tmaxC >= 40 ? 'text-danger' : tmaxC >= 36 ? 'text-warning' : 'text-rose'}`;

    document.getElementById("hwPredictedFahr").textContent = `${tmaxF.toFixed(1)} °F`;

    // Threshold delta against 40.0°C alert benchmark
    const delta = (tmaxC - 40.0).toFixed(1);
    const deltaEl = document.getElementById("hwThresholdDelta");
    if (tmaxC >= 40.0) {
      deltaEl.textContent = `+${delta} °C OVER CRITICAL HEATWAVE ALERT`;
      deltaEl.className = "gauge-val text-danger";
    } else {
      deltaEl.textContent = `${Math.abs(delta)} °C below critical threshold`;
      deltaEl.className = "gauge-val text-success";
    }

    const pctBar = Math.min(100, Math.max(10, Math.round((tmaxC / 50.0) * 100)));
    const bar = document.getElementById("hwProgressBar");
    bar.style.width = `${pctBar}%`;
    bar.className = `progress-bar-fill ${tmaxC >= 40 ? 'bg-danger' : tmaxC >= 35 ? 'bg-warning' : 'bg-success'}`;

    const probList = document.getElementById("hwProbList");
    const classLabels = ["Normal Conditions (< 40°C)", "Heatwave Emergency Alert (>= 40°C)"];
    probList.innerHTML = Object.entries(clf.probabilities || {}).map(([idx, prob]) => {
      const pct = (prob * 100).toFixed(1);
      return `
        <div class="prob-item">
          <span style="min-width: 150px;">${classLabels[idx] || `Class ${idx}`}</span>
          <div class="prob-track">
            <div class="prob-fill ${idx == 1 ? 'bg-danger' : 'bg-success'}" style="width: ${pct}%;"></div>
          </div>
          <span class="prob-percent">${pct}%</span>
        </div>
      `;
    }).join("");

    const chartLabels = ["Lag 2 Day", "Lag 1 Day", "7-Day Mean", "Min Lag 1", "Forecast TMAX"];
    const chartVals = [
      res.input_features.tmax_lag2,
      res.input_features.tmax_lag1,
      res.input_features.tmax_roll7_mean,
      res.input_features.tmin_lag1,
      tmaxC
    ];

    window.ChartHelpers.createBarChart("hwFeatureChart", chartLabels, [{
      label: "Thermal Evolution Trajectory (°C)",
      data: chartVals,
      backgroundColor: ["#94a3b8", "#64748b", "#3b82f6", "#06b6d4", tmaxC >= 40 ? "#ef4444" : "#f43f5e"],
      borderRadius: 4
    }], {
      scales: {
        y: { min: 10, max: 55, ticks: { callback: v => v + "°C" } }
      }
    });
  }
};
