/**
 * DISASTER AI - Login History Controller (admin only)
 * ===================================================
 * Renders every authentication attempt persisted in the relational `login_logs`
 * table (backed by /api/auth/login-history). Read-only - nothing is edited here.
 */

window.LoginHistory = {
  logs: [],
  loading: false,
  error: null,

  STATUS_BADGES: {
    success: "badge-success",
    failed: "badge-rose"
  },

  // ----------------------------------------------------------------
  // Lifecycle
  // ----------------------------------------------------------------
  async init() {
    this.wireFilters();
    await this.load();
  },

  wireFilters() {
    const status = document.getElementById("lhStatusFilter");
    if (status && !status.dataset.wired) {
      status.dataset.wired = "1";
      status.addEventListener("change", () => this.load());
    }
  },

  currentFilters() {
    const status = document.getElementById("lhStatusFilter");
    return { status: status ? status.value : "" };
  },

  resetFilters() {
    const status = document.getElementById("lhStatusFilter");
    if (status) status.value = "";
    this.load();
  },

  // ----------------------------------------------------------------
  // Data loading
  // ----------------------------------------------------------------
  async load() {
    this.loading = true;
    this.error = null;
    this.renderStates();

    try {
      const res = await window.API.getLoginHistory({ limit: 200 });
      let logs = (res && res.logs) || [];
      const { status } = this.currentFilters();
      if (status) logs = logs.filter((log) => log.status === status);
      this.logs = logs;
      this.error = null;
    } catch (err) {
      this.logs = [];
      this.error = err.message || "Failed to load login history";
      window.App.showToast(this.error, "danger");
    } finally {
      this.loading = false;
      this.renderTable();
      this.renderSummary();
    }
  },

  renderStates() {
    const tbody = document.getElementById("lhTableBody");
    if (!tbody) return;

    if (this.loading) {
      tbody.innerHTML = `
        <tr><td colspan="6" class="table-state-cell">
          <span class="table-spinner"></span> Loading login history...
        </td></tr>`;
    }
  },

  renderSummary() {
    const total = document.getElementById("lhStatTotal");
    const success = document.getElementById("lhStatSuccess");
    const failed = document.getElementById("lhStatFailed");

    const successCount = this.logs.filter((l) => l.status === "success").length;
    const failedCount = this.logs.filter((l) => l.status === "failed").length;

    if (total) total.textContent = this.logs.length.toLocaleString();
    if (success) success.textContent = successCount.toLocaleString();
    if (failed) failed.textContent = failedCount.toLocaleString();
  },

  // ----------------------------------------------------------------
  // Rendering
  // ----------------------------------------------------------------
  escape(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  },

  formatTime(iso) {
    if (!iso) return "—";
    const date = new Date(iso);
    return Number.isNaN(date.getTime()) ? this.escape(iso) : date.toLocaleString();
  },

  truncate(value, max = 60) {
    if (!value) return "—";
    const str = String(value);
    return str.length > max ? `${str.slice(0, max)}…` : str;
  },

  renderTable() {
    const tbody = document.getElementById("lhTableBody");
    const badge = document.getElementById("lhCountBadge");
    if (!tbody) return;

    if (badge) {
      badge.textContent = `${this.logs.length} Entr${this.logs.length === 1 ? "y" : "ies"}`;
    }

    if (this.error) {
      tbody.innerHTML = `
        <tr><td colspan="6" class="table-state-cell text-danger">
          <i data-lucide="alert-circle"></i> ${this.escape(this.error)}
        </td></tr>`;
      if (window.lucide) window.lucide.createIcons();
      return;
    }

    if (this.logs.length === 0) {
      tbody.innerHTML = `
        <tr><td colspan="6" class="table-state-cell text-muted">
          <i data-lucide="inbox"></i>
          No login attempts recorded yet.
        </td></tr>`;
      if (window.lucide) window.lucide.createIcons();
      return;
    }

    tbody.innerHTML = this.logs.map((log) => {
      const statusBadge = this.STATUS_BADGES[log.status] || "badge-neutral";
      const statusLabel = log.status === "success" ? "Success" : "Failed";
      const userName = log.user_name || "—";

      return `
        <tr>
          <td class="font-mono text-xs">${this.formatTime(log.created_at)}</td>
          <td>${this.escape(log.email)}</td>
          <td class="text-muted">${this.escape(userName)}</td>
          <td><span class="badge ${statusBadge}">${statusLabel}</span></td>
          <td class="font-mono text-xs">${this.escape(log.ip_address || "—")}</td>
          <td class="text-xs text-muted" title="${this.escape(log.user_agent || "")}">${this.escape(this.truncate(log.user_agent))}</td>
        </tr>
      `;
    }).join("");

    if (window.lucide) window.lucide.createIcons();
  }
};
