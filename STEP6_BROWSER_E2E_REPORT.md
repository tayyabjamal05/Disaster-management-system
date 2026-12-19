# DISASTER AI — STEP 6: Real Browser End-to-End Test Report

**Project:** DISASTER AI – Multi-Disaster Intelligence & Prediction System
**Path:** `c:\Users\kasvii\Desktop\project ML WEB AND HCI`
**Date:** 2026-12-16
**Tooling:** Playwright 1.58 (sync API) driving a **real headless Chromium** browser
(`chromium.launch(headless=True, args=["--no-sandbox"])`), viewports 1440×900 and 390×844.
**Server:** Flask dev server, `http://127.0.0.1:5000`
**Harness:** [`test_e2e_browser.py`](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/test_e2e_browser.py)
**Raw log:** [e2e_run3.log](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/demo_evidence/e2e_run3.log)
**Screenshots:** [`demo_evidence/`](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/demo_evidence) (17 PNG files)

> This was a **real browser** run — Chromium was launched, navigated, clicked and screenshotted. No result below is fabricated or inferred from static analysis.

---

## 1. Result summary

```
BROWSER E2E RESULTS: 53 passed, 0 failed, 53 total
```

| Section | Checks | Pass | Fail |
|---|---|---|---|
| 1. Authentication | 9 | 9 | 0 |
| 2. Dashboard | 5 | 5 | 0 |
| 3. GIS Map | 12 | 12 | 0 |
| 4. CRUD (browser) | 7 | 7 | 0 |
| 4b. Admin cross-user access | 4 | 4 | 0 |
| 5. ML prediction pages | 7 | 7 | 0 |
| 6. Responsive / theme | 4 | 4 | 0 |
| 7. Error inspection | 5 | 5 | 0 |
| **Total** | **53** | **53** | **0** |

**Demo accounts used (existing):** `demo.analyst@disaster.ai` (USER, id 5) and `demo.admin@disaster.ai` (ADMIN, id 6).
**Baseline data:** 17 seeded `SAMPLE:` records owned by the demo user.
**Post-run DB verification (direct SQLite query):** `total records = 17`, `SAMPLE records = 17`, `E2E TEMP leftovers = 0` — the test's temporary record was removed cleanly.

---

## 2. Every page / feature tested

| Page / View | What was verified | Status |
|---|---|---|
| `/login` | Loads for anonymous visitor; email/password/submit fields render; invalid credentials show error ("Invalid email or password") | PASS |
| Login → Dashboard | Demo USER login, Demo ADMIN login, session persists across navigation + reload, logout returns to login, protected route redirects unauthenticated users | PASS |
| Dashboard | Loads without JS errors; 5 hazard cards; 4 charts render with data (5/5/5/15 points); numeric KPIs; no broken images; all 11 sidebar links navigate | PASS |
| GIS Map | Leaflet container sized (1104×558); OSM base tiles load; layer control present; 17 DB-driven markers; KPI total = 17; all 5 disaster colours; 4 severity rings; marker click opens popup; "View Full Details" opens record modal; type filter (flood→4); reset restores 17; responsive after resize | PASS |
| Disaster Records (CRUD) | List loads (17 rows); **create** temp record → appears in list and on map (18 markers); **edit** persists after refresh; **delete** → removed from list and map (back to 17); no residual temp record | PASS |
| Disaster Records (Admin) | Admin sees cross-user records; includes demo user's SAMPLE records; admin edit form loads an existing record; closed without modifying demo data | PASS |
| Flood Inundation | Form renders (12 inputs); classification + regression returned; validation blocks invalid input | PASS |
| Earthquake Analysis | Form renders (12 inputs); classification ("Low Hazard") + regression | PASS |
| Landslide Hazard | Form renders (10 inputs); classification ("Moderate Scale") + regression | PASS |
| Drought Severity | Form renders (12 inputs); classification ("Normal") + regression | PASS |
| Heatwave Forecast | Form renders (11 inputs); classification ("Normal Status") + regression | PASS |
| Classification Models | Feature-importance chart renders with data | PASS |
| Mobile (390×844) | Sidebar drawer toggles + navigation works; map renders and is responsive (width 360) | PASS |
| Light / Dark theme | Dark theme toggles on; toggles back to light | PASS |

---

## 3. Defects found and fixed

Three genuine defects were found. All were confirmed by real-browser evidence before any change, fixed minimally, and re-verified.

### Defect A — Map view permanently broken after rapid page navigation  *(fixed)*
**Symptom:** After quickly switching away from the GIS Map page and returning, the map was zoomed to maximum (zoom 12) with **every marker off-screen**. `map.getCenter()` = [24.47, 77.66], `zoom = 12`, markers at y ≈ −22380 … +41020 (viewport is 900 px). No re-fit ever occurred.
**Root cause:** `applyPendingFit()` called `fitToMarkers()` even when the map view was hidden (container size 0). Leaflet's `fitBounds()` on a zero-size container clamps to `maxZoom` and produces a degenerate view. Because `_pendingFit` was then consumed and the record signature was unchanged, subsequent visits only called `invalidateSize()` and never re-fitted.
**Reproduction:**
1. Log in as the demo user.
2. Open **Disaster GIS Map**, then within ~180 ms click any other nav item (e.g. Datasets).
3. Wait ~1 s, then return to **Disaster GIS Map**.
4. Before the fix: map is zoomed to max with all markers off-screen. After: markers are fitted in view (zoom 4).

**Fix** — [`frontend/js/map.js`](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/frontend/js/map.js#L202-L229), `applyPendingFit()` now skips fitting while the container has zero size and performs the first fit once the view is visible:
```js
applyPendingFit() {
  if (!this.map) return;
  const el = this.map.getContainer();
  if (!el || el.clientWidth === 0 || el.clientHeight === 0) return;
  this.map.invalidateSize();
  if (this._pendingFit || !this._hasFitted) {
    this.fitToMarkers();
    this._pendingFit = false;
    this._hasFitted = true;
  }
}
```
(plus a new `_hasFitted` flag).

### Defect B — Clicking a map marker never opened the details popup  *(fixed)*
**Symptom:** Left-clicking a marker did nothing; no popup opened, and the page scrolled ~286 px on the press.
**Root cause:** Chromium runs a "scroll the focused element into view" pass on mouse press. Leaflet makes the map container focusable (`tabindex="0"`) and the map (558 px tall, top ≈ y628) exceeds the 900 px viewport, so the browser scrolled the page on `mousedown`. This moved markers out from under the cursor between `mousedown` and `mouseup`, so the click landed on the map background (`down: dm-pin` → `up: map-canvas`) and Leaflet never fired the marker click. Proven with event instrumentation and by confirming that pressing **Enter** on a focused pin *did* open the popup.
**Reproduction:**
1. Log in, open the GIS Map (map taller than the viewport so the page can scroll).
2. Click a marker.
3. Before the fix: no popup + a page jump. After: popup opens with Disaster/Severity/Latitude/Longitude, and the page does not scroll.

**Fix** — [`frontend/js/map.js`](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/frontend/js/map.js#L167-L182), a capture-phase `mousedown` handler that cancels the built-in focus scroll while keeping the container focusable (keyboard panning unaffected):
```js
container.addEventListener("mousedown", (e) => {
  e.preventDefault();
  container.focus({ preventScroll: true });
}, true);
```

### Defect C — Spurious 401s under concurrent authenticated requests  *(fixed earlier this session)*
**Symptom:** Bursts of concurrent authenticated API calls intermittently returned 401.
**Root cause:** `cachelib.FileSystemCache` rewrites the session file on every request, so concurrent requests raced.
**Fix** — [`server.py`](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/server.py): `app.config["SESSION_REFRESH_EACH_REQUEST"] = False` (session file rewritten only on actual change; authentication/authorization unchanged).
**Verified:** harness section 7 regression check — 3 rounds × 30 concurrent `/api/disasters` → `non-200 = 0`.

---

## 4. Files changed

| File | Change | Reason |
|---|---|---|
| [`frontend/js/map.js`](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/frontend/js/map.js) | Added capture-phase `mousedown` handler (focus-scroll cancellation) | Fix Defect B |
| [`frontend/js/map.js`](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/frontend/js/map.js) | `applyPendingFit()` guards on container size + `_hasFitted` flag | Fix Defect A |
| [`server.py`](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/server.py) | `SESSION_REFRESH_EACH_REQUEST = False` | Fix Defect C |
| [`test_e2e_browser.py`](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/test_e2e_browser.py) | Real in-viewport mouse-press marker test; empty-`src` broken-image filter; pristine-form validation check; concurrency regression check | Correlate harness with real behaviour |

No users, records, datasets, models, or database schema were modified or deleted. Authentication/authorization was **not** weakened.

---

## 5. Tests rerun after fixes

* Full suite re-run **after** the `map.js` fixes → **53 passed, 0 failed, 53 total** (previously 51/2 with the two marker tests failing).
* Isolated confirmation of Defect A fix: the exact harness navigation flow now yields `center [24.45, 77.7], zoom 4, 9 markers in viewport` (was `zoom 12, 0 in viewport`).
* Isolated regression check: normal navigation scenarios (enter map and stay; rapid away/back; leave before the deferred fit fires) all still settle at `zoom 4` with markers in view.
* Database re-checked after the run: 17 records, 0 temp leftovers.

---

## 6. Errors inspected

* **Browser console:** 14 errors captured, **14 benign** (expected `401` during login/logout transitions and `net::ERR_ABORTED` from our own navigations). 0 unexpected.
* **Failed network requests:** 40 captured, **0 unexpected** (favicon, aborted OSM tiles on navigation, a decorative external image).
* **HTTP ≥ 400:** 10 responses, all expected `401` (anonymous `/api/auth/me` and the deliberate bad-credentials login). **0 unexpected API errors.**
* **Uncaught page exceptions:** 0.
* **Flask server:** no exceptions during the run; all routes served 200/302 as expected.

---

## 7. Environment limitation (important)

The suite's process exits with code `1` **even though every check passes**. This is **not a test failure** — it is a TRAE sandbox restriction:

```
TRAE Sandbox Error: hit restricted
Not allow operate files: C:\Users\kasvii\AppData\Local\ms-playwright\chromium_headless_shell-1208\...\debug.log
```

Chromium writes `debug.log` next to its binary on close; the sandbox blocks that path. The full test output is still produced and written to `demo_evidence\e2e_run3.log`. To get a clean exit code, run the suite **outside the sandbox** or add that `ms-playwright` path to `resourceAuthorization.filesystem.readWrite` in `c:\Users\kasvii\.trae\permission\global.json`.

---

## 8. Overall readiness assessment

**The application is functionally ready for the university final lab demonstration.** All 53 end-to-end checks pass in a real Chromium browser across authentication, dashboard, GIS map, database CRUD, admin cross-user access, all five ML pages, mobile layout and theming, with no unexpected console/network/server errors and a clean database afterwards. Three real defects were found and fixed (two in the GIS map, one in session handling); the earlier "no browser" gap is now closed with an actual Playwright/Chromium run and screenshot evidence.

**Residual risk / notes**
* The map fixes are UI-only and were re-verified for pan, zoom, layer toggle and keyboard pan; no regression observed.
* The sandbox exit-code caveat above is environmental, not application behaviour.

---

## 9. Remaining manual tasks

1. **Run the suite outside the sandbox** (or authorize the `ms-playwright` path) to obtain a zero exit code for a formal record.
2. **Manually eyeball `demo_evidence\06_map_popup.png`** during the live demo to confirm the popup is visually prominent on the projector (the assertion passed and the popup contains Disaster/Severity/Latitude/Longitude).
3. **Cross-browser spot check** (optional): the automation used Chromium only; Firefox/Safari are untested.
4. **Optional cleanup:** seven leftover auto-created test accounts (`user_*` / `integration_*`) from earlier test runs remain in `users`. They were deliberately **not** deleted (per the no-deletion rule) and do not affect the demo; remove only if you explicitly approve.
5. **ML model quality / UI redesign** are explicitly out of scope for this step and were not touched.
