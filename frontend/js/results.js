/**
 * DISASTER AI - Results and Reports Controller
 * Executive summaries, report generation, and full plot gallery
 */

window.ResultsManager = {
  data: null,

  async init() {
    this.data = await window.API.getResults();
    this.renderPlotsGallery();
  },

  renderPlotsGallery() {
    const container = document.getElementById("plotsGalleryGrid");
    if (!container) return;

    if (!this.data || !this.data.plots) {
      container.innerHTML = `<p class="text-muted text-sm" style="grid-column: 1 / -1;">Evaluation plots are unavailable. Check the server connection and reload.</p>`;
      return;
    }

    if (this.data.plots.length === 0) {
      container.innerHTML = `<p class="text-muted text-sm" style="grid-column: 1 / -1;">No evaluation plots have been generated yet.</p>`;
      return;
    }

    const apiBase = window.API_BASE || "http://127.0.0.1:5000";

    container.innerHTML = this.data.plots.map(p => {
      // Clean display title from filename
      let title = p.filename.replace(".png", "").replace(/_/g, " ");
      title = title.charAt(0).toUpperCase() + title.slice(1);
      const fullUrl = p.url.startsWith("http") ? p.url : `${apiBase}${p.url}`;

      return `
        <div class="plot-card" onclick="window.ResultsManager.openImageModal('${fullUrl}', '${title}')">
          <img src="${fullUrl}" alt="${p.filename}" class="plot-thumbnail" loading="lazy" onerror="this.onerror=null; this.src='results/plots/${p.filename}'">
          <div class="plot-card-body">
            <span class="plot-filename" title="${p.filename}">${title}</span>
            <span class="badge badge-neutral">${p.size_kb} KB</span>
          </div>
        </div>
      `;
    }).join("");
  },

  openImageModal(src, title) {
    const modal = document.getElementById("imageModal");
    const img = document.getElementById("imageModalSrc");
    const titleEl = document.getElementById("imageModalTitle");

    img.src = src;
    titleEl.textContent = title || "Evaluation Plot Inspection";
    modal.classList.remove("hidden");
  },

  closeImageModal() {
    document.getElementById("imageModal").classList.add("hidden");
  },

  downloadClassificationCSV() {
    if (window.ClassificationAnalytics) {
      window.ClassificationAnalytics.exportCSV();
    }
  },

  downloadRegressionCSV() {
    if (window.RegressionAnalytics) {
      window.RegressionAnalytics.exportCSV();
    }
  },

  exportFullJson() {
    if (!this.data) return;
    const jsonStr = "data:text/json;charset=utf-8," + encodeURIComponent(JSON.stringify(this.data, null, 2));
    const link = document.createElement("a");
    link.setAttribute("href", jsonStr);
    link.setAttribute("download", "disaster_ai_full_results.json");
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.App.showToast("Exported disaster_ai_full_results.json", "success");
  }
};
