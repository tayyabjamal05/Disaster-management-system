/**
 * DISASTER AI - Drought Severity Controller
 */

window.DroughtPredictor = {
  lastResult: null,

  fillScenario(type) {
    const s1 = document.getElementById("dr_spei1");
    const s6 = document.getElementById("dr_spei6");
    const s12 = document.getElementById("dr_spei12");
    const p1 = document.getElementById("dr_spi1");
    const p3 = document.getElementById("dr_spi3");
    const p6 = document.getElementById("dr_spi6");
    const p12 = document.getElementById("dr_spi12");

    if (type === "normal") {
      s1.value = 0.25; s6.value = 0.40; s12.value = 0.35;
      p1.value = 0.50; p3.value = 0.60; p6.value = 0.40; p12.value = 0.30;
      window.App.showToast("Loaded Scenario: Normal Moisture Balance", "info");
    } else if (type === "mild") {
      s1.value = -0.75; s6.value = -0.65; s12.value = -0.55;
      p1.value = -0.60; p3.value = -0.80; p6.value = -0.70; p12.value = -0.50;
      window.App.showToast("Loaded Scenario: Mild / Moderate Drought (-1.5 <= SPEI3 <= -0.5)", "warning");
    } else if (type === "severe") {
      s1.value = -1.75; s6.value = -1.82; s12.value = -1.65;
      p1.value = -1.80; p3.value = -1.90; p6.value = -1.75; p12.value = -1.60;
      window.App.showToast("Loaded Scenario: Severe Drought (-2.0 <= SPEI3 < -1.5)", "danger");
    } else if (type === "extreme") {
      s1.value = -2.45; s6.value = -2.60; s12.value = -2.35;
      p1.value = -2.50; p3.value = -2.80; p6.value = -2.60; p12.value = -2.40;
      window.App.showToast("Loaded Scenario: Extreme Drought Emergency (SPEI3 < -2.0)", "danger");
    }
  },

  reset() {
    document.getElementById("droughtForm").reset();
    document.getElementById("dr_lat").value = 30.625;
    document.getElementById("dr_lon").value = 69.625;
    document.getElementById("dr_spei1").value = -0.076;
    document.getElementById("dr_spei6").value = 0.007;
    document.getElementById("dr_spei12").value = 0.029;
    document.getElementById("dr_spi1").value = 0.043;
    document.getElementById("dr_spi3").value = 0.148;
    document.getElementById("drPlaceholder").classList.remove("hidden");
    document.getElementById("drActiveResult").classList.add("hidden");
    window.App.showToast("Drought parameters reset to median values", "info");
  },

  async predict(e) {
    e.preventDefault();
    const btn = document.getElementById("drSubmitBtn");
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" class="animate-spin"></i> Estimating Water Balance...`;
    if (window.lucide) window.lucide.createIcons();

    const year = 2024;
    const month = parseFloat(document.getElementById("dr_month").value) || 7;
    const day_of_year = Math.round(month * 30.4);

    const features = {
      lat: parseFloat(document.getElementById("dr_lat").value),
      lon: parseFloat(document.getElementById("dr_lon").value),
      year,
      month,
      day_of_year,
      SPEI1: parseFloat(document.getElementById("dr_spei1").value),
      SPEI6: parseFloat(document.getElementById("dr_spei6").value),
      SPEI12: parseFloat(document.getElementById("dr_spei12").value),
      SPI1: parseFloat(document.getElementById("dr_spi1").value),
      SPI3: parseFloat(document.getElementById("dr_spi3").value),
      SPI6: parseFloat(document.getElementById("dr_spi6").value),
      SPI12: parseFloat(document.getElementById("dr_spi12").value)
    };

    const clf_model = document.getElementById("dr_clf_model").value;
    const reg_model = document.getElementById("dr_reg_model").value;

    try {
      const res = await window.API.predict("drought", { features, clf_model, reg_model });
      this.lastResult = res;
      this.renderResults(res);
      window.App.showToast("Drought severity assessed successfully!", "success");
    } catch (err) {
      window.App.showToast(`Drought evaluation failed: ${err.message}`, "danger");
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="play" class="btn-icon"></i> Evaluate Drought Risk`;
      if (window.lucide) window.lucide.createIcons();
    }
  },

  renderResults(res) {
    document.getElementById("drPlaceholder").classList.add("hidden");
    document.getElementById("drActiveResult").classList.remove("hidden");

    const clf = res.classification;
    const reg = res.regression;

    const badge = document.getElementById("drRiskBadge");
    badge.textContent = `${clf.risk_level}`;
    badge.className = `result-pill ${clf.predicted_class >= 2 ? 'badge-rose' : clf.predicted_class === 1 ? 'badge-amber' : 'badge-success'}`;

    document.getElementById("drInferenceTime").textContent = `Latency: ${res.inference_time_ms} ms (${clf.model_used})`;
    document.getElementById("drClassTitle").textContent = clf.label;
    document.getElementById("drClassDesc").textContent = clf.description;

    const speiVal = reg.details.spei3_index !== undefined ? reg.details.spei3_index : reg.raw_value;
    const speiEl = document.getElementById("drPredictedSpei");
    speiEl.textContent = `${speiVal >= 0 ? '+' : ''}${speiVal.toFixed(2)}`;
    speiEl.className = `reg-value ${speiVal < -1.5 ? 'text-danger' : speiVal < -0.5 ? 'text-warning' : 'text-emerald'}`;

    let status = "Moisture Surplus / Normal";
    if (speiVal < -2.0) status = "Extreme Aridity";
    else if (speiVal < -1.5) status = "Severe Moisture Deficit";
    else if (speiVal < -0.5) status = "Moderate Dryness";
    document.getElementById("drMoistureStatus").textContent = status;

    const score = clf.risk_score || 20;
    document.getElementById("drGaugeVal").textContent = `${score} / 100`;
    const bar = document.getElementById("drProgressBar");
    bar.style.width = `${score}%`;
    bar.className = `progress-bar-fill ${score > 70 ? 'bg-danger' : score > 40 ? 'bg-warning' : 'bg-success'}`;

    const probList = document.getElementById("drProbList");
    const classLabels = [
      "Normal / Wet (SPEI3 > -0.5)",
      "Mild / Moderate (-1.5 to -0.5)",
      "Severe (-2.0 to -1.5)",
      "Extreme (SPEI3 < -2.0)"
    ];
    probList.innerHTML = Object.entries(clf.probabilities || {}).map(([idx, prob]) => {
      const pct = (prob * 100).toFixed(1);
      const colorCls = idx == 3 ? 'bg-danger' : idx == 2 ? 'bg-rose' : idx == 1 ? 'bg-warning' : 'bg-success';
      return `
        <div class="prob-item">
          <span style="min-width: 160px; font-size: 11.5px;">${classLabels[idx] || `Class ${idx}`}</span>
          <div class="prob-track">
            <div class="prob-fill ${colorCls}" style="width: ${pct}%;"></div>
          </div>
          <span class="prob-percent">${pct}%</span>
        </div>
      `;
    }).join("");

    const radarLabels = ["SPEI-1", "SPEI-6", "SPEI-12", "SPI-1", "SPI-3", "SPI-6", "SPI-12"];
    const inputVals = [
      res.input_features.SPEI1,
      res.input_features.SPEI6,
      res.input_features.SPEI12,
      res.input_features.SPI1,
      res.input_features.SPI3,
      res.input_features.SPI6,
      res.input_features.SPI12
    ];

    window.ChartHelpers.createBarChart("drFeatureChart", radarLabels, [{
      label: "Active Multi-Scalar Standardized Anomaly",
      data: inputVals,
      backgroundColor: inputVals.map(v => v < -1.5 ? "#ef4444" : v < -0.5 ? "#f59e0b" : "#10b981"),
      borderRadius: 4
    }], {
      scales: {
        y: { min: -3.0, max: 3.0 }
      }
    });
  }
};
