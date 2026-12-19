/**
 * DISASTER AI - Dataset Management Controller
 * Cataloging, searching, filtering, and previewing verified and raw datasets
 */

window.DatasetManager = {
  datasets: [],
  currentQuery: "",
  currentCategory: "all",
  loading: false,
  error: null,

  async init() {
    this.loading = true;
    this.error = null;
    this.renderTable();

    const res = await window.API.getDatasets();
    this.loading = false;

    if (res && res.datasets) {
      this.datasets = res.datasets;
      this.error = null;
    } else {
      this.datasets = [];
      this.error = "Could not load the dataset catalog from the server.";
    }
    this.renderTable();
  },

  filter(query) {
    this.currentQuery = query.toLowerCase().trim();
    this.renderTable();
  },

  setCategory(cat, btn) {
    this.currentCategory = cat;
    document.querySelectorAll(".pill-filter").forEach(p => p.classList.remove("active"));
    if (btn) btn.classList.add("active");
    this.renderTable();
  },

  renderTable() {
    const tbody = document.getElementById("datasetsTableBody");
    const countBadge = document.getElementById("datasetCountBadge");
    if (!tbody) return;

    if (this.loading) {
      tbody.innerHTML = `<tr><td colspan="9" class="table-state-cell"><span class="table-spinner"></span> Loading dataset catalog...</td></tr>`;
      return;
    }

    if (this.error) {
      tbody.innerHTML = `<tr><td colspan="9" class="table-state-cell text-danger"><i data-lucide="alert-circle"></i> ${this.error}</td></tr>`;
      if (window.lucide) window.lucide.createIcons();
      return;
    }

    let filtered = this.datasets;

    if (this.currentCategory === "processed") {
      filtered = filtered.filter(d => d.type.includes("Processed"));
    } else if (this.currentCategory !== "all") {
      filtered = filtered.filter(d => d.category.toLowerCase() === this.currentCategory.toLowerCase());
    }

    if (this.currentQuery) {
      filtered = filtered.filter(d => 
        d.name.toLowerCase().includes(this.currentQuery) ||
        d.category.toLowerCase().includes(this.currentQuery) ||
        d.type.toLowerCase().includes(this.currentQuery)
      );
    }

    if (countBadge) countBadge.textContent = `${filtered.length} Datasets`;

    if (filtered.length === 0) {
      tbody.innerHTML = `<tr><td colspan="9" class="table-state-cell text-muted">No datasets matched your query.</td></tr>`;
      return;
    }

    const apiBase = window.API_BASE || "http://127.0.0.1:5000";

    tbody.innerHTML = filtered.map(d => {
      const isProcessed = d.type.includes("Processed");
      const statusBadge = isProcessed
        ? '<span class="badge badge-success"><i data-lucide="check" class="w-3 h-3"></i> Validated</span>'
        : '<span class="badge badge-neutral">Raw Source</span>';

      return `
        <tr>
          <td>
            <div class="flex items-center gap-2">
              <i data-lucide="${isProcessed ? 'file-spreadsheet' : 'archive'}" class="${isProcessed ? 'text-blue' : 'text-amber'} w-4 h-4"></i>
              <strong>${d.name}</strong>
            </div>
          </td>
          <td><span class="badge ${d.category === 'flood' ? 'badge-blue' : d.category === 'earthquakes' ? 'badge-purple' : d.category === 'heatwave' ? 'badge-rose' : d.category === 'drought' ? 'badge-emerald' : 'badge-amber'}">${d.category.toUpperCase()}</span></td>
          <td class="text-xs text-muted">${d.type}</td>
          <td class="font-mono">${d.rows.toLocaleString()}</td>
          <td class="font-mono text-muted">${d.cols}</td>
          <td class="font-mono">${d.size_mb} MB</td>
          <td class="text-xs ${isProcessed ? 'text-success font-semibold' : 'text-muted'}">${d.missing_values}</td>
          <td>${statusBadge}</td>
          <td>
            <div class="flex items-center gap-2">
              <button class="btn btn-sm btn-outline" onclick="window.DatasetManager.preview('${d.name}')" title="Preview Rows">
                <i data-lucide="eye"></i> Preview
              </button>
              <a href="${apiBase}/api/datasets/download?name=${encodeURIComponent(d.name)}" class="btn btn-sm btn-outline" title="Download CSV">
                <i data-lucide="download"></i>
              </a>
            </div>
          </td>
        </tr>
      `;
    }).join("");

    if (window.lucide) window.lucide.createIcons();
  },

  async preview(name) {
    const modal = document.getElementById("datasetModal");
    const title = document.getElementById("modalDatasetTitle");
    const meta = document.getElementById("modalDatasetMeta");
    const tagBox = document.getElementById("modalSchemaTags");
    const head = document.getElementById("modalTableHead");
    const body = document.getElementById("modalTableBody");
    const dlBtn = document.getElementById("modalDownloadBtn");

    title.textContent = `Dataset Preview: ${name}`;
    meta.textContent = "Loading preview stream from server...";
    tagBox.innerHTML = "";
    head.innerHTML = "";
    body.innerHTML = `<tr><td class="table-state-cell text-muted">Reading records from disk...</td></tr>`;
    modal.classList.remove("hidden");

    const apiBase = window.API_BASE || "http://127.0.0.1:5000";
    if (dlBtn) dlBtn.href = `${apiBase}/api/datasets/download?name=${encodeURIComponent(name)}`;

    const res = await window.API.getDatasetPreview(name);
    if (!res || !res.columns) {
      body.innerHTML = `<tr><td class="table-state-cell text-danger">Could not load preview for ${name}.</td></tr>`;
      return;
    }

    meta.textContent = `Showing first ${res.total_preview_rows} records • ${res.columns.length} columns`;

    // Render schema tags
    tagBox.innerHTML = res.column_summary.map(c => `
      <span class="schema-tag" title="Type: ${c.type}">${c.name} <span class="text-muted text-xs">(${c.type})</span></span>
    `).join("");

    // Render Table Header
    head.innerHTML = `<tr>${res.columns.map(c => `<th>${c}</th>`).join("")}</tr>`;

    // Render Table Body
    body.innerHTML = res.rows.map(row => `
      <tr>${res.columns.map(c => `<td class="font-mono text-xs">${row[c] !== undefined ? row[c] : ''}</td>`).join("")}</tr>
    `).join("");
  },

  closeModal() {
    document.getElementById("datasetModal").classList.add("hidden");
  }
};
