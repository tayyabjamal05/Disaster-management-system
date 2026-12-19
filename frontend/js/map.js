/**
 * DISASTER AI - Interactive GIS Disaster Map Controller
 * =====================================================
 * A Leaflet + OpenStreetMap interactive map that visualises the disaster
 * records stored in the relational database.
 *
 * The map is composed of exactly two main layers:
 *   1. BASE MAP LAYER       - OpenStreetMap raster tiles (roads, cities,
 *                             boundaries, full zoom/pan controls).
 *   2. DISASTER POINT LAYER - one marker per accessible DisasterRecord,
 *                             fetched live from /api/disasters (never
 *                             hardcoded, never persisted client-side).
 *
 * Data always comes from the authenticated API, so ownership and admin
 * permissions are enforced server-side before a marker is ever drawn.
 */

window.DisasterMap = {
  map: null,
  markerLayer: null,
  baseLayer: null,
  layerControl: null,
  resizeObserver: null,
  records: [],
  validCount: 0,
  skippedCount: 0,
  loading: false,
  error: null,
  searchTimer: null,
  _pendingFit: false,
  _hasFitted: false,
  _lastSignature: null,
  _fixTimer: null,

  // ----------------------------------------------------------------
  // Visual vocabulary (kept in sync with the legend in index.html)
  // ----------------------------------------------------------------
  TYPE_COLORS: {
    earthquake: "#7c3aed",
    landslide: "#d97706",
    heatwave: "#e11d48",
    drought: "#0891b2",
    flood: "#2563eb"
  },

  TYPE_GLYPHS: {
    earthquake: "EQ",
    landslide: "LS",
    heatwave: "HW",
    drought: "DR",
    flood: "FL"
  },

  SEVERITY_RINGS: {
    Low: "#22c55e",
    Moderate: "#eab308",
    High: "#f97316",
    Critical: "#dc2626"
  },

  SEVERITY_SIZES: {
    Low: 26,
    Moderate: 30,
    High: 34,
    Critical: 38
  },

  DEFAULT_CENTER: [22, 15],
  DEFAULT_ZOOM: 2,

  // ----------------------------------------------------------------
  // Lifecycle
  // ----------------------------------------------------------------
  async init() {
    this.wireFilters();
    this.wireLegend();

    const created = this.ensureMap();
    if (!created) {
      // Leaflet unavailable - surface the error and stop.
      this.showState("error", "The mapping library (Leaflet) could not be loaded. Check your internet connection and reload the page.");
      return;
    }

    await this.load();
  },

  wireFilters() {
    const search = document.getElementById("mapSearchInput");
    if (search && !search.dataset.wired) {
      search.dataset.wired = "1";
      search.addEventListener("input", () => {
        clearTimeout(this.searchTimer);
        this.searchTimer = setTimeout(() => this.load(), 320);
      });
    }

    ["mapTypeFilter", "mapSeverityFilter", "mapStatusFilter"].forEach(id => {
      const el = document.getElementById(id);
      if (el && !el.dataset.wired) {
        el.dataset.wired = "1";
        el.addEventListener("change", () => this.load());
      }
    });
  },

  wireLegend() {
    const toggle = document.getElementById("mapLegendToggle");
    const legend = document.getElementById("mapLegend");
    if (toggle && legend && !toggle.dataset.wired) {
      toggle.dataset.wired = "1";
      toggle.addEventListener("click", () => legend.classList.toggle("collapsed"));
    }
  },

  // ----------------------------------------------------------------
  // Map construction (created exactly once)
  // ----------------------------------------------------------------
  ensureMap() {
    if (typeof L === "undefined") {
      this.error = "Leaflet is not available";
      return false;
    }

    const container = document.getElementById("disasterMap");
    if (!container) return false;

    if (this.map) {
      // Already initialised - just make sure the layout is correct.
      this.scheduleViewportFix();
      return true;
    }

    this.map = L.map(container, {
      center: this.DEFAULT_CENTER,
      zoom: this.DEFAULT_ZOOM,
      minZoom: 2,
      maxZoom: 19,
      zoomControl: true,
      attributionControl: true,
      worldCopyJump: true,
      preferCanvas: true
    });

    // ---- Layer 1: BASE MAP (OpenStreetMap) ----
    this.baseLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      crossOrigin: true,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'
    }).addTo(this.map);

    // ---- Layer 2: DISASTER POINT DATA (from the database) ----
    this.markerLayer = L.featureGroup().addTo(this.map);

    // Layer control: toggle the disaster point layer independently
    this.layerControl = L.control
      .layers(
        { "OpenStreetMap (Base Map)": this.baseLayer },
        { "Disaster Records (Points)": this.markerLayer },
        { position: "topright", collapsed: false }
      )
      .addTo(this.map);

    // Extras: scale bar + full screen style zoom/home handling
    L.control.scale({ imperial: false, position: "bottomleft" }).addTo(this.map);

    // Browsers run a "scroll the focused element into view" pass when a
    // focusable element is focused by a mouse press. Leaflet makes the map
    // container focusable (tabindex) and the map is taller than the viewport,
    // so that pass scrolls the page on a press - moving the markers out from
    // under the cursor between mousedown and mouseup, so the click lands on
    // the map background and the marker popup never opens. Cancel the built-in
    // focus scroll and re-apply focus without scrolling (the container stays
    // focusable, so keyboard panning is unaffected).
    container.addEventListener(
      "mousedown",
      (e) => {
        e.preventDefault();
        container.focus({ preventScroll: true });
      },
      true
    );

    // Keep the canvas in sync with SPA layout changes / window resizes
    const shell = container.parentElement;
    if (window.ResizeObserver && shell) {
      this.resizeObserver = new ResizeObserver(() => this.applyPendingFit());
      this.resizeObserver.observe(shell);
    }
    window.addEventListener("resize", () => this.applyPendingFit());

    this.scheduleViewportFix();
    return true;
  },

  scheduleViewportFix() {
    clearTimeout(this._fixTimer);
    this._fixTimer = setTimeout(() => this.applyPendingFit(), 180);
  },

  applyPendingFit() {
    if (!this.map) return;
    // Leaflet cannot compute a valid view for a hidden container (size 0):
    // fitBounds would clamp to maxZoom and leave every marker off-screen.
    // Skip the fit while the map view is not visible and retry once the
    // view (and therefore the container) has a real size again.
    const el = this.map.getContainer();
    if (!el || el.clientWidth === 0 || el.clientHeight === 0) return;
    this.map.invalidateSize();
    if (this._pendingFit || !this._hasFitted) {
      this.fitToMarkers();
      this._pendingFit = false;
      this._hasFitted = true;
    }
  },

  fitToMarkers() {
    if (!this.map || !this.markerLayer) return;
    if (this.markerLayer.getLayers().length === 0) {
      this.map.setView(this.DEFAULT_CENTER, this.DEFAULT_ZOOM);
      return;
    }
    this.map.invalidateSize();
    this.map.fitBounds(this.markerLayer.getBounds(), {
      padding: [45, 45],
      maxZoom: 12
    });
  },

  // ----------------------------------------------------------------
  // Filters
  // ----------------------------------------------------------------
  currentFilters() {
    const search = document.getElementById("mapSearchInput");
    const type = document.getElementById("mapTypeFilter");
    const severity = document.getElementById("mapSeverityFilter");
    const status = document.getElementById("mapStatusFilter");
    return {
      search: search ? search.value.trim() : "",
      disaster_type: type ? type.value : "",
      severity: severity ? severity.value : "",
      status: status ? status.value : ""
    };
  },

  resetFilters() {
    const ids = ["mapSearchInput", "mapTypeFilter", "mapSeverityFilter", "mapStatusFilter"];
    ids.forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = "";
    });
    this.load();
  },

  // ----------------------------------------------------------------
  // Data loading (live from the authenticated REST API)
  // ----------------------------------------------------------------
  async load() {
    if (!this.map && !this.ensureMap()) return;

    this.loading = true;
    this.error = null;
    this.showState("loading", "Loading disaster records from the database...");

    try {
      const res = await window.API.listDisasters(this.currentFilters());
      this.records = (res && res.records) || [];
      this.error = null;
      this.renderMarkers(this.records);
      this.renderSummary();
      this.updateStates();
    } catch (err) {
      this.records = [];
      this.error = err.message || "Failed to load disaster records";
      if (this.markerLayer) this.markerLayer.clearLayers();
      this.validCount = 0;
      this.skippedCount = 0;
      this.updateBadge();
      this.renderSummary();
      this.showState("error", this.error);
      window.App.showToast(this.error, "danger");
    } finally {
      this.loading = false;
      if (window.lucide) window.lucide.createIcons();
      this.scheduleViewportFix();
    }
  },

  /** Re-draw markers after a record was created / updated / deleted. */
  async refresh() {
    if (!this.map) return;
    await this.load();
  },

  // ----------------------------------------------------------------
  // Marker layer rendering
  // ----------------------------------------------------------------
  isValidCoordinate(lat, lng) {
    return (
      Number.isFinite(lat) &&
      Number.isFinite(lng) &&
      lat >= -90 &&
      lat <= 90 &&
      lng >= -180 &&
      lng <= 180
    );
  },

  escape(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  },

  buildIcon(record) {
    const type = record.disaster_type;
    const severity = record.severity;

    const color = this.TYPE_COLORS[type] || "#64748b";
    const ring = this.SEVERITY_RINGS[severity] || "#94a3b8";
    const size = this.SEVERITY_SIZES[severity] || 28;
    const glyph = this.TYPE_GLYPHS[type] || "??";
    const pulse = severity === "Critical" ? " dm-critical" : "";

    const html = `
      <div class="dm-pin${pulse}"
           style="--dm-color:${color};--dm-ring:${ring};--dm-size:${size}px;--dm-font:${(size * 0.34).toFixed(1)}px">
        <span>${glyph}</span>
      </div>`;

    return L.divIcon({
      html,
      className: "dm-marker-icon",
      iconSize: [size, size],
      iconAnchor: [size / 2, size / 2],
      popupAnchor: [0, -(size / 2) - 2],
      tooltipAnchor: [0, -(size / 2)]
    });
  },

  renderMarkers(records) {
    if (!this.markerLayer) return 0;

    this.markerLayer.clearLayers();
    let valid = 0;
    let skipped = 0;

    records.forEach(record => {
      const lat = Number(record.latitude);
      const lng = Number(record.longitude);

      // Validate coordinates before drawing (defensive - the API and the
      // DB CHECK constraints already guarantee the range).
      if (!this.isValidCoordinate(lat, lng)) {
        skipped += 1;
        console.warn("DisasterMap: skipped record with invalid coordinates", record.id, lat, lng);
        return;
      }

      valid += 1;

      const marker = L.marker([lat, lng], {
        icon: this.buildIcon(record),
        title: record.title,
        alt: `${record.disaster_type} - ${record.title}`,
        riseOnHover: true,
        keyboard: true
      });

      const glyph = this.TYPE_GLYPHS[record.disaster_type] || "";
      marker.bindTooltip(
        `<strong>${glyph} ${this.escape(record.title)}</strong><br>${this.escape(record.severity)} · ${this.escape(record.location)}`,
        { direction: "top", offset: [0, -6], className: "dm-tooltip" }
      );

      marker.bindPopup(this.popupHtml(record, lat, lng), {
        maxWidth: 340,
        minWidth: 288,
        className: "dm-popup-wrapper",
        autoPanPadding: [28, 28]
      });

      marker.addTo(this.markerLayer);
    });

    this.validCount = valid;
    this.skippedCount = skipped;
    this.updateBadge();

    const signature = records
      .filter(r => this.isValidCoordinate(Number(r.latitude), Number(r.longitude)))
      .map(r => r.id)
      .sort((a, b) => a - b)
      .join(",");

    this._pendingFit = signature !== this._lastSignature;
    this._lastSignature = signature;

    return valid;
  },

  updateBadge() {
    const badge = document.getElementById("mapCountBadge");
    if (!badge) return;
    let text = `${this.validCount} Marker${this.validCount === 1 ? "" : "s"}`;
    if (this.skippedCount > 0) {
      text += ` · ${this.skippedCount} skipped (invalid coordinates)`;
    }
    badge.textContent = text;
  },

  popupHtml(record, lat, lng) {
    const e = value => this.escape(value);
    const color = this.TYPE_COLORS[record.disaster_type] || "#64748b";
    const typeLabel = String(record.disaster_type || "").toUpperCase();
    const affected = Number(record.affected_people || 0).toLocaleString();
    const description = record.description
      ? `<div class="dm-popup-desc">${e(record.description)}</div>`
      : `<div class="dm-popup-desc dm-muted">No description provided.</div>`;

    return `
      <div class="dm-popup">
        <div class="dm-popup-head" style="--dm-color:${color}">
          <span class="dm-popup-eyebrow">${e(typeLabel)} · Disaster ID #${e(record.id)}</span>
          <h4 class="dm-popup-title">${e(record.title)}</h4>
          <div class="dm-popup-chips">
            <span class="dm-chip dm-chip-sev">${e(record.severity)}</span>
            <span class="dm-chip">${e(record.status)}</span>
          </div>
        </div>

        <div class="dm-popup-body">
          <div class="dm-row"><span>Disaster Type</span><b>${e(typeLabel)}</b></div>
          <div class="dm-row"><span>Severity</span><b>${e(record.severity)}</b></div>
          <div class="dm-row"><span>Location</span><b>${e(record.location)}</b></div>
          <div class="dm-row"><span>Latitude</span><b class="dm-mono">${lat.toFixed(5)}</b></div>
          <div class="dm-row"><span>Longitude</span><b class="dm-mono">${lng.toFixed(5)}</b></div>
          <div class="dm-row"><span>Event Date</span><b class="dm-mono">${e(record.event_date || "Not recorded")}</b></div>
          <div class="dm-row"><span>Affected People</span><b class="dm-mono">${affected}</b></div>
          <div class="dm-row"><span>Status</span><b>${e(record.status)}</b></div>
          <div class="dm-row"><span>Created</span><b class="dm-mono">${e(record.created_at || "—")}</b></div>
          ${description}
        </div>

        <div class="dm-popup-foot">
          <button type="button" class="dm-popup-btn"
                  onclick="window.DisasterRecords.openView(${Number(record.id)})">
            View Full Details
          </button>
        </div>
      </div>`;
  },

  // ----------------------------------------------------------------
  // Statistics (from the actual accessible database records)
  // ----------------------------------------------------------------
  renderSummary() {
    const count = type => this.records.filter(r => r.disaster_type === type).length;

    const set = (id, value) => {
      const el = document.getElementById(id);
      if (el) el.textContent = Number(value).toLocaleString();
    };

    set("mapStatTotal", this.records.length);
    set("mapStatEarthquake", count("earthquake"));
    set("mapStatFlood", count("flood"));
    set("mapStatLandslide", count("landslide"));
    set("mapStatWeather", count("heatwave") + count("drought"));
  },

  // ----------------------------------------------------------------
  // Loading / empty / error states
  // ----------------------------------------------------------------
  updateStates() {
    if (this.error) {
      this.showState("error", this.error);
      return;
    }
    if (this.records.length === 0) {
      const hasFilters = Object.values(this.currentFilters()).some(Boolean);
      this.showState(
        "empty",
        hasFilters
          ? "No disaster records match the current filters."
          : "No disaster records yet. Add a record in Disaster Records to see it mapped here."
      );
      return;
    }
    if (this.validCount === 0) {
      this.showState("empty", "No mappable records: every matching record has invalid coordinates.");
      return;
    }
    this.hideState();
  },

  showState(kind, message) {
    const overlay = document.getElementById("mapStateOverlay");
    const box = document.getElementById("mapStateBox");
    const text = document.getElementById("mapStateText");
    const spinner = document.getElementById("mapStateSpinner");
    if (!overlay || !box || !text) return;

    overlay.classList.remove("hidden");
    // The stylesheet keys the translucent backdrop off [data-state] so that
    // loading shows a blur overlay while empty/error float the box only.
    overlay.dataset.state = kind;
    box.classList.toggle("map-state-error", kind === "error");
    box.classList.toggle("map-state-empty", kind === "empty");

    if (spinner) spinner.classList.toggle("hidden", kind !== "loading");

    if (kind === "loading") {
      text.textContent = message || "Loading...";
    } else {
      const icon = kind === "error" ? "alert-circle" : "inbox";
      text.innerHTML = `<i data-lucide="${icon}"></i> ${this.escape(message)}`;
    }

    if (window.lucide) window.lucide.createIcons();
  },

  hideState() {
    const overlay = document.getElementById("mapStateOverlay");
    if (overlay) overlay.classList.add("hidden");
  }
};
