/**
 * DISASTER AI - Disaster Records CRUD Controller
 * ==============================================
 * Full create / read / update / delete management for disaster incident
 * records backed by the Flask + SQLAlchemy REST APIs (/api/disasters).
 *
 * Records are never persisted client-side - every action round-trips to the
 * database and the table is re-rendered from the server response.
 */

window.DisasterRecords = {
  records: [],
  loading: false,
  error: null,
  pendingDeleteId: null,
  searchTimer: null,

  DISASTER_TYPES: ["earthquake", "landslide", "heatwave", "drought", "flood"],
  SEVERITY_LEVELS: ["Low", "Moderate", "High", "Critical"],
  STATUS_OPTIONS: ["Active", "Monitoring", "Resolved", "Archived"],

  TYPE_BADGES: {
    earthquake: "badge-purple",
    landslide: "badge-amber",
    heatwave: "badge-rose",
    drought: "badge-cyan",
    flood: "badge-blue"
  },

  SEVERITY_BADGES: {
    Low: "badge-success",
    Moderate: "badge-cyan",
    High: "badge-amber",
    Critical: "badge-rose"
  },

  STATUS_BADGES: {
    Active: "badge-blue",
    Monitoring: "badge-amber",
    Resolved: "badge-success",
    Archived: "badge-neutral"
  },

  // ----------------------------------------------------------------
  // Lifecycle
  // ----------------------------------------------------------------
  async init() {
    this.wireFilters();
    const hiddenId = document.getElementById("drRecordId");
    if (hiddenId) hiddenId.value = "";
    await this.load();
  },

  wireFilters() {
    const search = document.getElementById("drSearchInput");
    if (search && !search.dataset.wired) {
      search.dataset.wired = "1";
      search.addEventListener("input", () => {
        clearTimeout(this.searchTimer);
        this.searchTimer = setTimeout(() => this.load(), 320);
      });
    }

    ["drTypeFilter", "drSeverityFilter"].forEach(id => {
      const el = document.getElementById(id);
      if (el && !el.dataset.wired) {
        el.dataset.wired = "1";
        el.addEventListener("change", () => this.load());
      }
    });
  },

  resetFilters() {
    const search = document.getElementById("drSearchInput");
    const type = document.getElementById("drTypeFilter");
    const severity = document.getElementById("drSeverityFilter");
    if (search) search.value = "";
    if (type) type.value = "";
    if (severity) severity.value = "";
    this.load();
  },

  currentFilters() {
    const search = document.getElementById("drSearchInput");
    const type = document.getElementById("drTypeFilter");
    const severity = document.getElementById("drSeverityFilter");
    return {
      search: search ? search.value.trim() : "",
      disaster_type: type ? type.value : "",
      severity: severity ? severity.value : ""
    };
  },

  // ----------------------------------------------------------------
  // Data loading
  // ----------------------------------------------------------------
  async load() {
    this.loading = true;
    this.error = null;
    this.renderStates();

    try {
      const res = await window.API.listDisasters(this.currentFilters());
      this.records = (res && res.records) || [];
      this.error = null;
    } catch (err) {
      this.records = [];
      this.error = err.message || "Failed to load disaster records";
      window.App.showToast(this.error, "danger");
    } finally {
      this.loading = false;
      this.renderTable();
      this.renderSummary();
    }
  },

  renderStates() {
    const tbody = document.getElementById("drTableBody");
    if (!tbody) return;

    if (this.loading) {
      tbody.innerHTML = `
        <tr><td colspan="9" class="table-state-cell">
          <span class="table-spinner"></span> Loading disaster records...
        </td></tr>`;
    }
  },

  renderSummary() {
    const total = document.getElementById("drStatTotal");
    const active = document.getElementById("drStatActive");
    const severe = document.getElementById("drStatSevere");
    const affected = document.getElementById("drStatAffected");

    const activeCount = this.records.filter(r => r.status === "Active").length;
    const severeCount = this.records.filter(r => r.severity === "High" || r.severity === "Critical").length;
    const affectedTotal = this.records.reduce((sum, r) => sum + (Number(r.affected_people) || 0), 0);

    if (total) total.textContent = this.records.length.toLocaleString();
    if (active) active.textContent = activeCount.toLocaleString();
    if (severe) severe.textContent = severeCount.toLocaleString();
    if (affected) affected.textContent = affectedTotal.toLocaleString();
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

  renderTable() {
    const tbody = document.getElementById("drTableBody");
    const badge = document.getElementById("drCountBadge");
    if (!tbody) return;

    if (badge) {
      badge.textContent = `${this.records.length} Record${this.records.length === 1 ? "" : "s"}`;
    }

    if (this.error) {
      tbody.innerHTML = `
        <tr><td colspan="9" class="table-state-cell text-danger">
          <i data-lucide="alert-circle"></i> ${this.escape(this.error)}
        </td></tr>`;
      if (window.lucide) window.lucide.createIcons();
      return;
    }

    if (this.records.length === 0) {
      tbody.innerHTML = `
        <tr><td colspan="9" class="table-state-cell text-muted">
          <i data-lucide="inbox"></i>
          No disaster records found. Use "Add New Disaster" to create the first record.
        </td></tr>`;
      if (window.lucide) window.lucide.createIcons();
      return;
    }

    tbody.innerHTML = this.records.map(record => {
      const typeBadge = this.TYPE_BADGES[record.disaster_type] || "badge-neutral";
      const severityBadge = this.SEVERITY_BADGES[record.severity] || "badge-neutral";
      const statusBadge = this.STATUS_BADGES[record.status] || "badge-neutral";
      const creator = record.creator ? record.creator.full_name : "Unknown";

      return `
        <tr>
          <td>
            <div class="record-title-cell">
              <strong>${this.escape(record.title)}</strong>
              <span class="text-xs text-muted">${this.escape(record.description || "")}</span>
            </div>
          </td>
          <td><span class="badge ${typeBadge}">${this.escape(String(record.disaster_type).toUpperCase())}</span></td>
          <td>
            <div class="flex items-center gap-2">
              <i data-lucide="map-pin" class="w-4 h-4 text-muted"></i>
              <span>${this.escape(record.location)}</span>
            </div>
          </td>
          <td><span class="badge ${severityBadge}">${this.escape(record.severity)}</span></td>
          <td class="font-mono text-xs">${this.escape(record.event_date || "—")}</td>
          <td class="font-mono">${Number(record.affected_people || 0).toLocaleString()}</td>
          <td><span class="badge ${statusBadge}">${this.escape(record.status)}</span></td>
          <td class="text-xs text-muted">${this.escape(creator)}</td>
          <td>
            <div class="flex items-center gap-2">
              <button class="btn btn-sm btn-outline" onclick="window.DisasterRecords.openView(${record.id})" title="View Details">
                <i data-lucide="eye"></i>
              </button>
              <button class="btn btn-sm btn-outline" onclick="window.DisasterRecords.openEdit(${record.id})" title="Edit Record">
                <i data-lucide="pencil"></i>
              </button>
              <button class="btn btn-sm btn-outline text-danger" onclick="window.DisasterRecords.askDelete(${record.id})" title="Delete Record">
                <i data-lucide="trash-2"></i>
              </button>
            </div>
          </td>
        </tr>
      `;
    }).join("");

    if (window.lucide) window.lucide.createIcons();
  },

  findRecord(id) {
    return this.records.find(record => record.id === Number(id)) || null;
  },

  /**
   * Resolve a record for the detail/edit modals. Falls back to the API when the
   * record is not in the local table cache (e.g. opened from the GIS map popup).
   */
  async resolveRecord(id) {
    const cached = this.findRecord(id);
    if (cached) return cached;

    try {
      const res = await window.API.getDisaster(id);
      return (res && res.record) || null;
    } catch (err) {
      return null;
    }
  },

  /** Ask the GIS map to re-draw its markers after a record changed. */
  notifyMap() {
    if (window.DisasterMap && window.DisasterMap.map) {
      window.DisasterMap.refresh();
    }
  },

  // ----------------------------------------------------------------
  // Create / Edit form
  // ----------------------------------------------------------------
  clearFormErrors() {
    ["drTitle", "drDisasterType", "drLocation", "drSeverity", "drLatitude",
      "drLongitude", "drEventDate", "drAffectedPeople", "drStatus", "drDescription"]
      .forEach(field => this.setFieldError(field, ""));

    const banner = document.getElementById("disasterFormError");
    if (banner) {
      banner.classList.add("hidden");
      banner.textContent = "";
    }
  },

  setFieldError(fieldId, message) {
    const el = document.getElementById(`${fieldId}Error`);
    const input = document.getElementById(fieldId);
    if (el) el.textContent = message || "";
    if (input) input.classList.toggle("input-invalid", Boolean(message));
  },

  showFormError(message) {
    const banner = document.getElementById("disasterFormError");
    if (!banner) return;
    banner.textContent = message;
    banner.classList.remove("hidden");
  },

  resetFormFields() {
    const values = {
      drRecordId: "",
      drTitle: "",
      drDisasterType: "",
      drLocation: "",
      drSeverity: "",
      drLatitude: "",
      drLongitude: "",
      drEventDate: "",
      drAffectedPeople: "",
      drDescription: ""
    };
    Object.entries(values).forEach(([id, value]) => {
      const el = document.getElementById(id);
      if (el) el.value = value;
    });
    const status = document.getElementById("drStatus");
    if (status) status.value = "Active";
  },

  openCreate() {
    this.clearFormErrors();
    this.resetFormFields();
    const title = document.getElementById("disasterFormTitle");
    const subtitle = document.getElementById("disasterFormSubtitle");
    const label = document.getElementById("drSaveBtnLabel");
    if (title) title.textContent = "Add New Disaster Record";
    if (subtitle) subtitle.textContent = "Provide the incident details below";
    if (label) label.textContent = "Save Record";

    document.getElementById("disasterFormModal").classList.remove("hidden");
    if (window.lucide) window.lucide.createIcons();
  },

  async openEdit(id) {
    const record = await this.resolveRecord(id);
    if (!record) {
      window.App.showToast("That disaster record could not be loaded.", "danger");
      return;
    }

    this.clearFormErrors();
    this.closeViewModal();

    const set = (fieldId, value) => {
      const el = document.getElementById(fieldId);
      if (el) el.value = value === null || value === undefined ? "" : value;
    };

    set("drRecordId", record.id);
    set("drTitle", record.title);
    set("drDisasterType", record.disaster_type);
    set("drLocation", record.location);
    set("drSeverity", record.severity);
    set("drLatitude", record.latitude);
    set("drLongitude", record.longitude);
    set("drEventDate", record.event_date || "");
    set("drAffectedPeople", record.affected_people);
    set("drStatus", record.status || "Active");
    set("drDescription", record.description || "");

    const title = document.getElementById("disasterFormTitle");
    const subtitle = document.getElementById("disasterFormSubtitle");
    const label = document.getElementById("drSaveBtnLabel");
    if (title) title.textContent = `Edit Record #${record.id}`;
    if (subtitle) subtitle.textContent = record.title;
    if (label) label.textContent = "Update Record";

    document.getElementById("disasterFormModal").classList.remove("hidden");
    if (window.lucide) window.lucide.createIcons();
  },

  closeFormModal() {
    document.getElementById("disasterFormModal").classList.add("hidden");
    this.clearFormErrors();
  },

  collectForm() {
    const value = id => {
      const el = document.getElementById(id);
      return el ? el.value.trim() : "";
    };

    return {
      id: value("drRecordId"),
      title: value("drTitle"),
      disaster_type: value("drDisasterType").toLowerCase(),
      location: value("drLocation"),
      severity: value("drSeverity"),
      latitude: value("drLatitude"),
      longitude: value("drLongitude"),
      event_date: value("drEventDate"),
      affected_people: value("drAffectedPeople"),
      status: value("drStatus") || "Active",
      description: value("drDescription")
    };
  },

  validateForm(form) {
    this.clearFormErrors();
    let valid = true;

    const fail = (fieldId, message) => {
      this.setFieldError(fieldId, message);
      valid = false;
    };

    if (!form.title) {
      fail("drTitle", "Title is required");
    } else if (form.title.length < 3 || form.title.length > 200) {
      fail("drTitle", "Title must be between 3 and 200 characters");
    }

    if (!form.disaster_type) {
      fail("drDisasterType", "Select a disaster type");
    } else if (!this.DISASTER_TYPES.includes(form.disaster_type)) {
      fail("drDisasterType", "Invalid disaster type");
    }

    if (!form.location) {
      fail("drLocation", "Location is required");
    } else if (form.location.length < 2 || form.location.length > 255) {
      fail("drLocation", "Location must be between 2 and 255 characters");
    }

    if (!form.severity) {
      fail("drSeverity", "Select a severity level");
    } else if (!this.SEVERITY_LEVELS.includes(form.severity)) {
      fail("drSeverity", "Invalid severity level");
    }

    if (form.latitude === "") {
      fail("drLatitude", "Latitude is required");
    } else if (Number.isNaN(Number(form.latitude)) || Number(form.latitude) < -90 || Number(form.latitude) > 90) {
      fail("drLatitude", "Latitude must be a number between -90 and 90");
    }

    if (form.longitude === "") {
      fail("drLongitude", "Longitude is required");
    } else if (Number.isNaN(Number(form.longitude)) || Number(form.longitude) < -180 || Number(form.longitude) > 180) {
      fail("drLongitude", "Longitude must be a number between -180 and 180");
    }

    if (form.affected_people !== "") {
      const affected = Number(form.affected_people);
      if (!Number.isInteger(affected) || affected < 0) {
        fail("drAffectedPeople", "Affected people must be a non-negative whole number");
      }
    }

    if (form.description && form.description.length > 5000) {
      fail("drDescription", "Description must not exceed 5000 characters");
    }

    return valid;
  },

  buildPayload(form) {
    const payload = {
      title: form.title,
      disaster_type: form.disaster_type,
      location: form.location,
      severity: form.severity,
      latitude: Number(form.latitude),
      longitude: Number(form.longitude),
      event_date: form.event_date || null,
      affected_people: form.affected_people === "" ? 0 : Number(form.affected_people),
      status: form.status || "Active",
      description: form.description || null
    };
    // NOTE: created_by is intentionally never sent - it is taken from the session.
    return payload;
  },

  async submitForm() {
    const form = this.collectForm();
    if (!this.validateForm(form)) {
      this.showFormError("Please correct the highlighted fields before saving.");
      return;
    }

    const isEdit = Boolean(form.id);
    const saveBtn = document.getElementById("drSaveBtn");
    if (saveBtn) saveBtn.disabled = true;

    try {
      const payload = this.buildPayload(form);
      if (isEdit) {
        await window.API.updateDisaster(form.id, payload);
        window.App.showToast("Disaster record updated successfully", "success");
      } else {
        await window.API.createDisaster(payload);
        window.App.showToast("Disaster record created successfully", "success");
      }
      this.closeFormModal();
      await this.load();
      this.notifyMap();
    } catch (err) {
      const details = Array.isArray(err.details) ? err.details.join(" • ") : "";
      this.showFormError(details ? `${err.message}: ${details}` : err.message);
      window.App.showToast(err.message || "Could not save the record", "danger");
    } finally {
      if (saveBtn) saveBtn.disabled = false;
    }
  },

  // ----------------------------------------------------------------
  // View details
  // ----------------------------------------------------------------
  async openView(id) {
    const record = await this.resolveRecord(id);
    if (!record) {
      window.App.showToast("That disaster record could not be loaded.", "danger");
      return;
    }

    const title = document.getElementById("disasterViewTitle");
    const subtitle = document.getElementById("disasterViewSubtitle");
    const body = document.getElementById("drViewBody");
    const editBtn = document.getElementById("drViewEditBtn");

    if (title) title.textContent = record.title;
    if (subtitle) subtitle.textContent = `Record #${record.id} • ${String(record.disaster_type).toUpperCase()}`;
    if (editBtn) editBtn.onclick = () => this.openEdit(record.id);

    const typeBadge = this.TYPE_BADGES[record.disaster_type] || "badge-neutral";
    const severityBadge = this.SEVERITY_BADGES[record.severity] || "badge-neutral";
    const statusBadge = this.STATUS_BADGES[record.status] || "badge-neutral";
    const creator = record.creator ? record.creator.full_name : "Unknown";

    body.innerHTML = `
      <div class="detail-grid">
        <div class="detail-item"><span class="detail-label">Record ID</span><span class="detail-value font-mono">#${record.id}</span></div>
        <div class="detail-item"><span class="detail-label">Disaster Type</span><span class="detail-value"><span class="badge ${typeBadge}">${this.escape(String(record.disaster_type).toUpperCase())}</span></span></div>
        <div class="detail-item"><span class="detail-label">Severity</span><span class="detail-value"><span class="badge ${severityBadge}">${this.escape(record.severity)}</span></span></div>
        <div class="detail-item"><span class="detail-label">Status</span><span class="detail-value"><span class="badge ${statusBadge}">${this.escape(record.status)}</span></span></div>
        <div class="detail-item"><span class="detail-label">Location</span><span class="detail-value">${this.escape(record.location)}</span></div>
        <div class="detail-item"><span class="detail-label">Event Date</span><span class="detail-value font-mono">${this.escape(record.event_date || "—")}</span></div>
        <div class="detail-item"><span class="detail-label">Latitude</span><span class="detail-value font-mono">${Number(record.latitude).toFixed(4)}</span></div>
        <div class="detail-item"><span class="detail-label">Longitude</span><span class="detail-value font-mono">${Number(record.longitude).toFixed(4)}</span></div>
        <div class="detail-item"><span class="detail-label">Affected People</span><span class="detail-value font-mono">${Number(record.affected_people || 0).toLocaleString()}</span></div>
        <div class="detail-item"><span class="detail-label">Created By</span><span class="detail-value">${this.escape(creator)}</span></div>
        <div class="detail-item"><span class="detail-label">Created At</span><span class="detail-value font-mono text-xs">${this.escape(record.created_at || "—")}</span></div>
        <div class="detail-item"><span class="detail-label">Updated At</span><span class="detail-value font-mono text-xs">${this.escape(record.updated_at || "—")}</span></div>
      </div>
      <div class="form-group mt-4">
        <label>Description</label>
        <div class="detail-description">${this.escape(record.description || "No description provided.")}</div>
      </div>
    `;

    document.getElementById("disasterViewModal").classList.remove("hidden");
    if (window.lucide) window.lucide.createIcons();
  },

  closeViewModal() {
    document.getElementById("disasterViewModal").classList.add("hidden");
  },

  // ----------------------------------------------------------------
  // Delete with confirmation
  // ----------------------------------------------------------------
  askDelete(id) {
    const record = this.findRecord(id);
    if (!record) return;

    this.pendingDeleteId = record.id;
    const name = document.getElementById("drDeleteName");
    const errBox = document.getElementById("disasterDeleteError");
    if (name) name.textContent = `"${record.title}" (Record #${record.id})`;
    if (errBox) {
      errBox.classList.add("hidden");
      errBox.textContent = "";
    }

    document.getElementById("disasterDeleteModal").classList.remove("hidden");
    if (window.lucide) window.lucide.createIcons();
  },

  closeDeleteModal() {
    document.getElementById("disasterDeleteModal").classList.add("hidden");
    this.pendingDeleteId = null;
  },

  async confirmDelete() {
    if (!this.pendingDeleteId) return;

    const id = this.pendingDeleteId;
    const btn = document.getElementById("drConfirmDeleteBtn");
    const errBox = document.getElementById("disasterDeleteError");
    if (btn) btn.disabled = true;

    try {
      await window.API.deleteDisaster(id);
      this.closeDeleteModal();
      window.App.showToast("Disaster record deleted successfully", "success");
      await this.load();
      this.notifyMap();
    } catch (err) {
      if (errBox) {
        errBox.textContent = err.message || "Could not delete the record";
        errBox.classList.remove("hidden");
      }
      window.App.showToast(err.message || "Could not delete the record", "danger");
    } finally {
      if (btn) btn.disabled = false;
    }
  }
};
