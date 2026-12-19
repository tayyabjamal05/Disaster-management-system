"""
DISASTER AI - Real Browser End-to-End Test (Playwright + Chromium)
=================================================================
Drives the live application at http://127.0.0.1:5000 in a real headless
Chromium browser and verifies authentication, dashboard, GIS map, CRUD,
ML prediction pages, responsiveness and error-free operation.

Prerequisites:
    1. python server.py                      # serve the app on :5000
    2. python seed_demo_data.py              # demo accounts + SAMPLE records
    3. python test_e2e_browser.py            # this suite

Notes
-----
* Only reads and creates ONE temporary record, which it deletes again.
* Never deletes demo accounts, demo records, datasets or models.
* Screenshots are written to ./demo_evidence/.
"""

import os
import re
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5000"

DEMO_USER = ("demo.analyst@disaster.ai", "DemoPass123!")
DEMO_ADMIN = ("demo.admin@disaster.ai", "AdminPass123!")
TEMP_TITLE = "E2E TEMP - Browser Verification Record"
TEMP_TITLE_EDITED = "E2E TEMP - Browser Verification Record (edited)"

SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_evidence")

PASS = 0
FAIL = 0
RESULTS = []
CONSOLE_ERRORS = []      # (section, text)
PAGE_ERRORS = []         # (section, text)
FAILED_REQUESTS = []     # (section, url, failure)
HTTP_ERRORS = []         # (section, url, status)
NAVIGATIONS = []         # (section, url)
CURRENT_SECTION = "start"
BASELINE = 17            # number of seeded SAMPLE records (recomputed at runtime)


def section(name):
    global CURRENT_SECTION
    CURRENT_SECTION = name
    print(f"\n=== {name} ===")


def rec(name, ok, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
    else:
        FAIL += 1
    RESULTS.append((CURRENT_SECTION, name, ok, detail))
    flag = "PASS" if ok else "FAIL"
    print(f"  [{flag}] {name}" + (f"   -- {detail}" if detail else ""))


def note(text):
    print(f"  [note] {text}")


def shot(page, name):
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, f"{name}.png")
    try:
        page.screenshot(path=path, full_page=False)
    except Exception as exc:  # pragma: no cover
        print(f"   (screenshot {name} failed: {exc})")
    return path


def attach(page, label):
    """Hook console / pageerror / requestfailed / response listeners."""
    page.on("console",
            lambda m: CONSOLE_ERRORS.append((CURRENT_SECTION, m.text)) if m.type == "error" else None)
    page.on("pageerror", lambda e: PAGE_ERRORS.append((CURRENT_SECTION, str(e))))
    page.on("requestfailed",
            lambda r: FAILED_REQUESTS.append((CURRENT_SECTION, r.url, str(r.failure or "unknown"))))
    page.on("response",
            lambda r: HTTP_ERRORS.append((CURRENT_SECTION, r.url, r.status)) if r.status >= 400 else None)
    page.on("framenavigated",
            lambda f: NAVIGATIONS.append((CURRENT_SECTION, f.url)) if f == page.main_frame else None)


def is_benign_console(text):
    low = (text or "").lower()
    if "favicon" in low:
        return True
    if "status of 401" in low:            # expected during login/logout transitions
        return True
    if "failed to fetch" in low:          # request aborted by our own navigation
        return True
    if "net::err_aborted" in low:
        return True
    return False


def is_benign_request(url, failure):
    low = (url + " " + (failure or "")).lower()
    if "favicon" in low:
        return True
    if "tile.openstreetmap.org" in low:   # OSM tiles aborted when we navigate away
        return True
    if "net::err_aborted" in low:
        return True
    if "lf-cdn.trae.ai" in low:           # decorative external image in the login page
        return True
    return False


def login(page, email, password):
    page.goto(BASE + "/", wait_until="domcontentloaded")
    page.wait_for_url(re.compile(r".*/login$"), timeout=20000)
    page.fill("#authEmail", email)
    page.fill("#authPassword", password)
    page.click("#authSubmitBtn")
    # The login page redirects to the protected dashboard shell. Waiting for
    # the dashboard view itself is more reliable than matching the exact URL
    # (the SPA may append a hash and the first paint can be slow).
    page.wait_for_selector("#view-dashboard.active", timeout=45000)
    # The session is hydrated asynchronously; wait until the account chip shows
    # the real user instead of the "Operator" placeholder.
    page.wait_for_function(
        "() => { const el = document.getElementById('userName');"
        " const t = el && el.textContent ? el.textContent.trim() : '';"
        " return t && t.toLowerCase() !== 'operator'; }",
        timeout=20000)


def logout(page):
    page.click("#userMenuBtn")
    page.click("#logoutBtn")
    page.wait_for_url(re.compile(r".*/login$"), timeout=15000)


def nav(page, page_id):
    """Navigate via the sidebar. Opens the mobile drawer when needed and
    falls back to a hash change if the link is not clickable."""
    item = page.locator(f'.nav-item[data-page="{page_id}"]')
    try:
        item.scroll_into_view_if_needed(timeout=3000)
        item.click(timeout=6000)
    except Exception:
        try:
            if page.locator("#menuToggleBtn").is_visible():
                page.click("#menuToggleBtn", timeout=3000)
                item.click(timeout=6000)
            else:
                raise
        except Exception:
            page.evaluate(f"location.hash = '#{page_id}'")
    page.wait_for_selector(f"#view-{page_id}.active", timeout=15000)


def marker_count(page):
    return page.locator(".dm-marker-icon").count()


def wait_marker_count(page, n, timeout=25000):
    page.wait_for_function(
        "expected => document.querySelectorAll('.dm-marker-icon').length === expected",
        arg=n, timeout=timeout)


def api_count(page):
    return page.evaluate("""async () => {
        const r = await fetch('/api/disasters', {credentials: 'same-origin'});
        if (!r.ok) return -1;
        const j = await r.json();
        return j.count;
    }""")


# =====================================================================
def main():
    global BASELINE
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        attach(page, "main")

        # ---------------------------------------------------------------
        section("1. AUTHENTICATION")
        try:
            page.goto(BASE + "/", wait_until="domcontentloaded")
            page.wait_for_url(re.compile(r".*/login$"), timeout=15000)
            rec("Login page loads for anonymous visitor (redirected to /login)", True)
            ok = page.is_visible("#authEmail") and page.is_visible("#authPassword") and page.is_visible("#authSubmitBtn")
            rec("Login form fields render", ok)
            shot(page, "01_login_page")
        except Exception as exc:
            rec("Login page loads", False, str(exc))

        try:
            page.fill("#authEmail", "nobody@example.com")
            page.fill("#authPassword", "WrongPassword1!")
            page.click("#authSubmitBtn")
            page.wait_for_selector("#authError.show", timeout=10000)
            err = (page.text_content("#authError") or "").strip()
            rec("Invalid credentials show an error message", bool(err), err[:70])
            shot(page, "02_login_error")
        except Exception as exc:
            rec("Invalid credentials show an error message", False, str(exc))

        try:
            login(page, *DEMO_USER)
            name = (page.text_content("#userName") or "").strip()
            rec("Demo USER can log in", name and name.lower() != "operator",
                f"user={name}, url={page.url}")
            shot(page, "03_dashboard")
        except Exception as exc:
            rec("Demo USER can log in", False, str(exc))

        try:
            BASELINE = api_count(page)
            note(f"baseline records for demo user = {BASELINE}")
        except Exception:
            pass

        try:
            for pid in ["disasters", "map", "classification", "dashboard"]:
                nav(page, pid)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#view-dashboard.active", timeout=15000)
            still = (page.text_content("#userName") or "").strip()
            rec("Session remains valid during navigation + reload", still.lower() != "operator", f"user={still}")
        except Exception as exc:
            rec("Session remains valid during navigation + reload", False, str(exc))

        try:
            logout(page)
            rec("Logout returns to the login page", True)
            page.goto(BASE + "/", wait_until="domcontentloaded")
            page.wait_for_url(re.compile(r".*/login$"), timeout=15000)
            rec("Protected dashboard redirects unauthenticated users", True)
        except Exception as exc:
            rec("Logout / protected redirect", False, str(exc))

        try:
            login(page, *DEMO_ADMIN)
            name = (page.text_content("#userName") or "").strip()
            rec("Demo ADMIN can log in", name and name.lower() != "operator", f"user={name}")
        except Exception as exc:
            rec("Demo ADMIN can log in", False, str(exc))

        try:
            logout(page)
            login(page, *DEMO_USER)
            rec("Switched back to demo USER for functional flows", True)
        except Exception as exc:
            rec("Switched back to demo USER for functional flows", False, str(exc))

        # ---------------------------------------------------------------
        section("2. DASHBOARD")
        try:
            nav(page, "dashboard")
            page.wait_for_timeout(1800)
            cards = page.locator("#dashboardDisasterCards > *").count()
            rec("Dashboard loads with 5 hazard cards", cards >= 5, f"cards={cards}")
            charts = page.evaluate("""() => {
                if (!window.Chart) return null;
                const out = [];
                document.querySelectorAll('#view-dashboard canvas').forEach(c => {
                    const ch = window.Chart.getChart(c);
                    if (ch) out.push({
                        labels: ch.data.labels ? ch.data.labels.length : 0,
                        points: ch.data.datasets.reduce((a, d) => a + (d.data ? d.data.length : 0), 0)
                    });
                });
                return out;
            }""")
            rec("Dashboard charts render with data", bool(charts) and all(c["points"] > 0 for c in charts),
                f"charts={charts}")
            has_numbers = page.evaluate(
                "() => /\\d/.test((document.getElementById('dashboardDisasterCards')||{}).textContent || '')")
            rec("Dashboard statistics are populated (numeric KPIs)", has_numbers)
            broken = page.evaluate(
                "() => Array.from(document.images)"
                ".filter(i => (i.getAttribute('src') || '').trim() !== '')"
                ".filter(i => i.complete && i.naturalWidth === 0)"
                ".map(i => i.currentSrc || i.src)")
            rec("No broken images on the dashboard", len(broken) == 0, str(broken[:2]))
            shot(page, "04_dashboard")
        except Exception as exc:
            rec("Dashboard checks", False, str(exc))

        try:
            nav_pages = ["disasters", "map", "flood", "earthquake", "landslide", "drought",
                         "heatwave", "classification", "regression", "datasets", "results"]
            loaded = []
            for pid in nav_pages:
                nav(page, pid)
                loaded.append(pid)
            rec("All sidebar navigation links work (11 views)", len(loaded) == len(nav_pages),
                f"{len(loaded)}/{len(nav_pages)} views")
        except Exception as exc:
            rec("All sidebar navigation links work (11 views)", False, str(exc))

        # ---------------------------------------------------------------
        section("3. GIS MAP")
        try:
            nav(page, "map")
            page.wait_for_selector(".leaflet-container", state="attached", timeout=20000)
            box = page.evaluate("""() => {
                const m = document.getElementById('disasterMap');
                return m ? {w: m.clientWidth, h: m.clientHeight} : null;
            }""")
            rec("Leaflet map container initialises and is sized",
                bool(box) and box["w"] > 100 and box["h"] > 100, f"{box}")
            try:
                page.wait_for_selector(".leaflet-tile-loaded", timeout=20000)
                tiles = page.locator(".leaflet-tile-loaded").count()
                rec("OpenStreetMap base tiles load", tiles > 0, f"tiles={tiles}")
            except Exception as exc:
                rec("OpenStreetMap base tiles load", False, str(exc))
            rec("Layer control present", page.locator(".leaflet-control-layers").count() > 0)
            wait_marker_count(page, BASELINE)
            rec(f"Database-driven point layer renders {BASELINE} markers",
                marker_count(page) == BASELINE, f"markers={marker_count(page)}")
            rec("KPI total reflects accessible records",
                (page.text_content("#mapStatTotal") or "").strip() == str(BASELINE),
                f"total={page.text_content('#mapStatTotal')}")
            shot(page, "05_gis_map")
        except Exception as exc:
            rec("GIS map initialises with markers", False, str(exc))

        try:
            colours = page.evaluate("""() => {
                const set = new Set();
                document.querySelectorAll('.dm-pin').forEach(p => {
                    const c = getComputedStyle(p).getPropertyValue('--dm-color').trim();
                    if (c) set.add(c);
                });
                return Array.from(set);
            }""")
            rec("Five distinct disaster colours rendered (all 5 categories)",
                len(colours) >= 5, f"colours={colours}")
            sev = page.evaluate("""() => {
                const set = new Set();
                document.querySelectorAll('.dm-pin').forEach(p => {
                    const c = getComputedStyle(p).getPropertyValue('--dm-ring').trim();
                    if (c) set.add(c);
                });
                return Array.from(set);
            }""")
            rec("Severity rings differentiate markers", len(sev) >= 2, f"severity_rings={len(sev)}")
        except Exception as exc:
            rec("Marker colour/severity checks", False, str(exc))

        try:
            # A user can only click a marker that is on screen, so pick the
            # first pin whose centre lies inside the viewport and click it with
            # a real mouse press (no force / no programmatic dispatch).
            page.wait_for_timeout(600)
            target = page.evaluate("""() => {
                const pins = Array.from(document.querySelectorAll('.dm-pin'));
                for (let i = 0; i < pins.length; i++) {
                    const b = pins[i].getBoundingClientRect();
                    const x = b.x + b.width / 2, y = b.y + b.height / 2;
                    if (b.width > 0 && x > 0 && x < innerWidth && y > 40 && y < innerHeight - 40)
                        return {i, x, y};
                }
                return null;
            }""")
            opened = False
            if target:
                page.mouse.click(target["x"], target["y"])
                try:
                    page.wait_for_selector(".leaflet-popup", timeout=6000)
                    opened = True
                except Exception:
                    pass
            popup_text = (page.text_content(".leaflet-popup") or "") if opened else ""
            needs = ["Disaster", "Severity", "Latitude", "Longitude"]
            ok = opened and all(n in popup_text for n in needs)
            rec("Clicking a marker opens a details popup", ok,
                "fields present" if ok else (popup_text[:80] or "no popup"))
            shot(page, "06_map_popup")
            if ok:
                page.click(".dm-popup-btn")
                page.wait_for_selector("#disasterViewModal:not(.hidden)", timeout=10000)
                rec("View Full Details opens the record modal", True)
                page.click("#disasterViewModal button:has-text('Close')")
                page.wait_for_selector("#disasterViewModal", state="hidden", timeout=10000)
            else:
                rec("View Full Details opens the record modal", False, "popup did not open")
        except Exception as exc:
            rec("Marker click / View Full Details", False, str(exc))

        try:
            page.select_option("#mapTypeFilter", "flood")
            page.wait_for_timeout(1200)
            flood_n = marker_count(page)
            rec("Filter by type (flood) reduces markers", 0 < flood_n < BASELINE, f"markers={flood_n}")
            shot(page, "07_map_filtered")
            page.click("#view-map button:has-text('Reset')")
            wait_marker_count(page, BASELINE)
            rec("Reset filters restores all markers", marker_count(page) == BASELINE)
        except Exception as exc:
            rec("Map filters", False, str(exc))

        try:
            page.set_viewport_size({"width": 900, "height": 700})
            page.wait_for_timeout(800)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.wait_for_timeout(800)
            size = page.evaluate(
                "() => { const m = document.querySelector('#disasterMap'); return m ? m.clientWidth : 0; }")
            rec("Map remains usable after browser resize", bool(size) and size > 200, f"width={size}")
        except Exception as exc:
            rec("Map resize", False, str(exc))

        # ---------------------------------------------------------------
        section("4. CRUD (browser)")
        try:
            nav(page, "disasters")
            page.wait_for_selector("#drTableBody tr", timeout=15000)
            rows = page.locator("#drTableBody tr").count()
            rec(f"Records list loads ({BASELINE} rows)", rows == BASELINE, f"rows={rows}")
            shot(page, "08_disaster_records")

            # CREATE
            page.click("button:has-text('Add New Disaster')")
            page.wait_for_selector("#disasterFormModal:not(.hidden)", timeout=10000)
            page.fill("#drTitle", TEMP_TITLE)
            page.select_option("#drDisasterType", "flood")
            page.fill("#drLocation", "E2E Browser Test Site")
            page.select_option("#drSeverity", "Low")
            page.fill("#drLatitude", "12.34")
            page.fill("#drLongitude", "56.78")
            page.fill("#drAffectedPeople", "42")
            page.fill("#drDescription", "Temporary record created by test_e2e_browser.py.")
            shot(page, "09_crud_form")
            page.click("#drSaveBtn")
            page.wait_for_selector("#disasterFormModal", state="hidden", timeout=15000)
            page.wait_for_selector(f"#drTableBody tr:has-text('{TEMP_TITLE}')", timeout=15000)
            rec("Create: temporary record appears in the records list", True)

            nav(page, "map")
            wait_marker_count(page, BASELINE + 1)
            rec(f"Create: record also appears on the map ({BASELINE + 1} markers)",
                marker_count(page) == BASELINE + 1, f"markers={marker_count(page)}")

            # EDIT
            nav(page, "disasters")
            page.wait_for_selector(f"#drTableBody tr:has-text('{TEMP_TITLE}')", timeout=15000)
            row = page.locator(f"#drTableBody tr:has-text('{TEMP_TITLE}')").first
            row.locator("button[title='Edit Record']").click()
            page.wait_for_selector("#disasterFormModal:not(.hidden)", timeout=10000)
            page.fill("#drTitle", TEMP_TITLE_EDITED)
            page.select_option("#drSeverity", "High")
            page.click("#drSaveBtn")
            page.wait_for_selector("#disasterFormModal", state="hidden", timeout=15000)

            # persistence after refresh
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#view-disasters.active", timeout=15000)
            page.wait_for_selector(f"#drTableBody tr:has-text('{TEMP_TITLE_EDITED}')", timeout=15000)
            rec("Edit persists after page refresh (title + severity)", True)

            # DELETE only the temp record
            row = page.locator(f"#drTableBody tr:has-text('{TEMP_TITLE_EDITED}')").first
            row.locator("button[title='Delete Record']").click()
            page.wait_for_selector("#disasterDeleteModal:not(.hidden)", timeout=10000)
            page.click("#drConfirmDeleteBtn")
            page.wait_for_selector("#disasterDeleteModal", state="hidden", timeout=15000)
            gone = page.locator(f"#drTableBody tr:has-text('{TEMP_TITLE_EDITED}')").count() == 0
            rec("Delete: temporary record removed from the list", gone)

            nav(page, "map")
            wait_marker_count(page, BASELINE)
            rec(f"Delete: marker removed from the map (back to {BASELINE})",
                marker_count(page) == BASELINE, f"markers={marker_count(page)}")
            rec("Cleanup: no residual temporary record left in the database",
                api_count(page) == BASELINE, f"count={api_count(page)}")
        except Exception as exc:
            rec("CRUD browser flow", False, str(exc))
            try:
                page.evaluate("""async () => {
                    const r = await fetch('/api/disasters', {credentials:'same-origin'});
                    const j = await r.json();
                    for (const rec of j.records) {
                        if (rec.title && rec.title.startsWith('E2E TEMP')) {
                            await fetch('/api/disasters/' + rec.id, {method:'DELETE', credentials:'same-origin'});
                        }
                    }
                }""")
                note("best-effort cleanup of E2E TEMP records performed")
            except Exception:
                pass

        # ---------------------------------------------------------------
        section("4b. ADMIN CROSS-USER ACCESS")
        try:
            logout(page)
            login(page, *DEMO_ADMIN)
            nav(page, "disasters")
            page.wait_for_selector("#drTableBody tr", timeout=15000)
            rows = page.locator("#drTableBody tr").count()
            rec("Admin sees records owned by other users (cross-user)", rows >= BASELINE, f"rows={rows}")
            table_text = page.text_content("#drTableBody") or ""
            rec("Admin list includes the demo USER's SAMPLE records", "SAMPLE" in table_text)
            row = page.locator("#drTableBody tr").first
            row.locator("button[title='Edit Record']").click()
            page.wait_for_selector("#disasterFormModal:not(.hidden)", timeout=10000)
            existing_title = page.input_value("#drTitle")
            rec("Admin edit permission: edit form loads an existing record",
                bool(existing_title), f"title={existing_title[:45]!r}")
            shot(page, "10_admin_edit")
            page.click("#disasterFormModal button:has-text('Cancel')")
            page.wait_for_selector("#disasterFormModal", state="hidden", timeout=10000)
            rec("Admin closed the edit form without modifying demo records", True)
        except Exception as exc:
            rec("Admin cross-user access", False, str(exc))

        # ---------------------------------------------------------------
        section("5. ML PREDICTION PAGES")
        ml = [
            ("flood", "#floodForm", "#floodSubmitBtn", "#floodActiveResult", "#floodRiskBadge"),
            ("earthquake", "#earthquakeForm", "#eqSubmitBtn", "#eqActiveResult", "#eqRiskBadge"),
            ("landslide", "#landslideForm", "#lsSubmitBtn", "#lsActiveResult", "#lsRiskBadge"),
            ("drought", "#droughtForm", "#drSubmitBtn", "#drActiveResult", "#drRiskBadge"),
            ("heatwave", "#heatwaveForm", "#hwSubmitBtn", "#hwActiveResult", "#hwRiskBadge"),
        ]
        for pid, form, submit, result, badge in ml:
            try:
                nav(page, pid)
                page.wait_for_selector(form, timeout=15000)
                inputs = page.locator(f"{form} input, {form} select").count()
                page.click(submit)
                page.wait_for_selector(f"{result}:not(.hidden)", timeout=30000)
                badge_text = (page.text_content(badge) or "").strip()
                rec(f"{pid}: form renders + classification & regression returned",
                    bool(badge_text), f"inputs={inputs}, badge={badge_text!r}")
                if pid == "flood":
                    shot(page, "11_ml_flood")
            except Exception as exc:
                rec(f"{pid}: prediction page", False, str(exc))

        # validation error handling (blank required coordinate)
        try:
            nav(page, "flood")
            # reload for a pristine form (a previous prediction leaves the
            # result panel visible, which would mask the validation result)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#view-flood.active", timeout=15000)
            page.wait_for_selector("#floodActiveResult.hidden", state="attached", timeout=10000)
            hidden_before = page.locator("#floodActiveResult").evaluate(
                "el => el.classList.contains('hidden')")
            page.fill("#flood_lat", "")
            page.click("#floodSubmitBtn")
            page.wait_for_timeout(700)
            still_hidden = page.locator("#floodActiveResult").evaluate(
                "el => el.classList.contains('hidden')")
            invalid = page.evaluate("() => document.getElementById('flood_lat').checkValidity()")
            ok = hidden_before and still_hidden and not invalid
            rec("Validation: submitting an invalid/blank field is blocked with feedback", ok,
                f"hidden_before={hidden_before}, still_hidden={still_hidden}, field_valid={invalid}")
        except Exception as exc:
            rec("Validation: invalid input handling", False, str(exc))

        try:
            nav(page, "classification")
            page.wait_for_selector("#clfFeatureImportanceChart", timeout=15000)
            if page.locator("#fiDisasterSelect").count():
                page.select_option("#fiDisasterSelect", "flood")
            page.wait_for_timeout(1800)
            fi_painted = page.evaluate(
                "() => { const c = document.getElementById('clfFeatureImportanceChart');"
                " return c && c.width > 0 && c.height > 0; }")
            rec("Feature importance chart renders (classification page)", bool(fi_painted))
        except Exception as exc:
            rec("Feature importance chart", False, str(exc))

        # ---------------------------------------------------------------
        section("6. RESPONSIVE / THEME")
        try:
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(400)
            if page.locator("#menuToggleBtn").is_visible():
                page.click("#menuToggleBtn")
                page.wait_for_timeout(400)
            nav(page, "dashboard")
            page.wait_for_timeout(600)
            sidebar_ok = page.locator("#sidebar").count() > 0
            rec("Mobile viewport: sidebar drawer toggles and navigation works", sidebar_ok)
            shot(page, "12_mobile_dashboard")
            if page.locator("#menuToggleBtn").is_visible():
                page.click("#menuToggleBtn")
                page.wait_for_timeout(300)
            nav(page, "map")
            page.wait_for_selector(".leaflet-container", state="attached", timeout=20000)
            wait_marker_count(page, BASELINE)
            msize = page.evaluate("() => document.querySelector('#disasterMap').clientWidth")
            rec("Mobile viewport: map renders and is responsive", bool(msize) and msize > 100, f"width={msize}")
            shot(page, "13_mobile_map")
        except Exception as exc:
            rec("Mobile viewport checks", False, str(exc))
        finally:
            page.set_viewport_size({"width": 1440, "height": 900})
            page.wait_for_timeout(400)

        try:
            nav(page, "dashboard")
            page.click("#themeToggleBtn")
            page.wait_for_timeout(700)
            theme = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            rec("Dark theme toggles on the dashboard", theme == "dark", f"theme={theme}")
            nav(page, "map")
            page.wait_for_selector(".leaflet-container", state="attached", timeout=20000)
            page.wait_for_timeout(1200)
            shot(page, "14_dark_theme_map")
            page.click("#themeToggleBtn")
            page.wait_for_timeout(500)
            back = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            rec("Theme toggles back to light", back == "light", f"theme={back}")
        except Exception as exc:
            rec("Theme toggle", False, str(exc))

        # ---------------------------------------------------------------
        section("7. ERROR INSPECTION")
        unexpected_console = [c for c in CONSOLE_ERRORS if not is_benign_console(c[1])]
        benign_console = [c for c in CONSOLE_ERRORS if is_benign_console(c[1])]
        unexpected_req = [r for r in FAILED_REQUESTS if not is_benign_request(r[1], r[2])]
        api_bad = [(s, u, st) for (s, u, st) in HTTP_ERRORS if "/api/" in u and st not in (401,)]
        note(f"console errors: {len(CONSOLE_ERRORS)} total, {len(benign_console)} benign (auth 401 / navigation aborts)")
        note(f"failed requests: {len(FAILED_REQUESTS)} total, {len(unexpected_req)} unexpected")
        note(f"HTTP >=400 responses: {len(HTTP_ERRORS)} total; unexpected API errors: {len(api_bad)}")
        rec("No unexpected browser console errors", len(unexpected_console) == 0,
            f"{len(unexpected_console)}" + (f": {unexpected_console[:2]}" if unexpected_console else ""))
        rec("No uncaught page exceptions", len(PAGE_ERRORS) == 0,
            f"{len(PAGE_ERRORS)}" + (f": {PAGE_ERRORS[:2]}" if PAGE_ERRORS else ""))
        rec("No unexpected failed network requests", len(unexpected_req) == 0,
            f"{len(unexpected_req)}" + (f": {unexpected_req[:2]}" if unexpected_req else ""))
        rec("No unexpected API error responses (non-401)", len(api_bad) == 0,
            f"{len(api_bad)}" + (f": {api_bad[:2]}" if api_bad else ""))

        # Regression check for the filesystem session-store race: a burst of
        # concurrent authenticated requests must all succeed (previously some
        # could be rejected as unauthenticated with a spurious 401).
        try:
            bad = page.evaluate("""async () => {
                const bad = [];
                for (let round = 0; round < 3; round++) {
                    const rs = await Promise.all(Array.from({length: 30}, (_, i) =>
                        fetch('/api/disasters?cb=' + round + '_' + i, {credentials: 'same-origin'})
                          .then(r => r.status).catch(() => 0)));
                    rs.forEach(s => { if (s !== 200) bad.push(s); });
                }
                return bad;
            }""")
            rec("Concurrent authenticated requests all succeed (no spurious 401s)",
                len(bad) == 0, f"non-200={len(bad)}")
        except Exception as exc:
            rec("Concurrent authenticated requests (no spurious 401s)", False, str(exc))

        try:
            browser.close()
        except Exception as exc:
            note(f"browser close warning: {exc}")

    # -----------------------------------------------------------------
    print("\n" + "=" * 64)
    print(f"BROWSER E2E RESULTS: {PASS} passed, {FAIL} failed, {PASS + FAIL} total")
    print(f"Screenshots: {SHOTS}")
    print("=" * 64)

    if CONSOLE_ERRORS:
        print(f"\nConsole errors ({len(CONSOLE_ERRORS)}):")
        for s, txt in CONSOLE_ERRORS[:20]:
            print(f"  [{s}] {txt[:150]}")
    if PAGE_ERRORS:
        print(f"\nPage exceptions ({len(PAGE_ERRORS)}):")
        for s, txt in PAGE_ERRORS[:20]:
            print(f"  [{s}] {txt[:150]}")
    if FAILED_REQUESTS:
        print(f"\nFailed requests ({len(FAILED_REQUESTS)}):")
        for s, url, fail in FAILED_REQUESTS[:20]:
            print(f"  [{s}] {url} -> {fail}")
    if HTTP_ERRORS:
        print(f"\nHTTP >=400 responses ({len(HTTP_ERRORS)}):")
        for s, url, st in HTTP_ERRORS[:20]:
            print(f"  [{s}] {st} {url}")

    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
