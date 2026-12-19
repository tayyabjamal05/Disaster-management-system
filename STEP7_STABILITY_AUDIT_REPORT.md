# DISASTER AI — STEP 7: Final Stability, Regression & Defect Audit

Date: 2026-12-16
Scope: Two `map.js` fixes + one `server.py` session fix; full regression across
all test suites; Playwright exit-code investigation; database integrity;
live system checks.

Environment: Windows, Flask dev server on `http://127.0.0.1:5000`,
SQLite `disaster_ai.db`, Playwright 1.58 headless Chromium.

---

## 1. Checks performed

### 1.1 Review of the three recent fixes (static verification)

| Fix | Location | Verdict |
|-----|----------|---------|
| Defect B — marker popup never opened (focus-scroll cancels click) | [map.js](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/frontend/js/map.js#L168-L183) — capture-phase `mousedown` handler that cancels the browser focus-scroll and re-focuses with `preventScroll` | **Correct.** Container stays focusable (keyboard panning intact). Re-verified by browser E2E "Clicking a marker opens a details popup" → PASS. |
| Defect A — map view degenerates after rapid navigation (hidden-container `fitBounds`) | [map.js](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/frontend/js/map.js#L202-L216) — `applyPendingFit()` now skips the fit while `clientWidth/Height === 0`, plus new `_hasFitted` flag ([L31](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/frontend/js/map.js#L30-L32)) | **Correct.** Fit is deferred until the view is visible and re-applied once. Re-verified by browser E2E (17 markers in-viewport, zoom 4) → PASS. |
| Session concurrency / spurious 401 | [server.py](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/server.py#L45-L66) — `SESSION_REFRESH_EACH_REQUEST = False` (persist session file only on change; removes the `cachelib.FileSystemCache` read/write race on Windows). Session remains server-side, signed, HttpOnly. | **Correct.** Security posture unchanged. Re-verified by an independent HTTP concurrency test and the browser E2E concurrency check. |

No regressions observed in pan/zoom/layer-control/keyboard, full E2E harness, or the
Python suites.

### 1.2 Test suites executed (this session, fresh runs)

| Suite | Result | Exit |
|-------|--------|------|
| `test_auth.py` | **37 passed / 0 failed** | 0 |
| `test_crud.py` | **94 passed / 0 failed** | 0 |
| `test_map.py` | **84 passed / 0 failed** | 0 |
| `test_integration.py` | **9 / 9 suites, 100%** | 0 |
| `verify_all.py` | Dataset validation OK | 0 |
| `test_e2e_browser.py` (STEP 6 browser E2E) | **53 passed / 0 failed** | 0 |

Browser E2E highlights: auth (incl. invalid credentials + logout + redirect), dashboard
(5 hazard cards, charts, 11/11 nav views), GIS map (17 markers, 5 colours, severity rings,
marker popup + details modal, type filter, resize), CRUD in-browser (create→map→edit→refresh→delete),
admin cross-user access, all 5 ML prediction pages + validation + feature importance,
responsive/mobile, dark/light theme, and error inspection.

### 1.3 Playwright Chromium shutdown exit-code investigation

- The full browser E2E suite **exited 0** this session (53/0).
- A minimal headless launch+close probe was run **6 times** (with and without
  `--disable-logging`) — **all exited 0**.
- The artifact associated with the earlier non-zero exit is
  `…\ms-playwright\chromium_headless_shell-1208\chrome-headless-shell-win64\debug.log`
  — Chromium's own network-diagnostic file (SPDY/SSL warnings), written into the
  Playwright install directory on teardown.
- **Conclusion:** the exit-code issue is an environment/sandbox artifact during
  Chromium process teardown, **not** an application or test failure. It was
  **not reproducible** under the current sandbox. No system security was weakened
  and no permissions were changed globally.
- **Safe command to run the suite outside the sandbox** (only if a non-zero exit is
  ever observed while all assertions pass) — in a normal, non-sandboxed terminal:

  ```powershell
  cd "c:\Users\kasvii\Desktop\project ML WEB AND HCI"
  python test_e2e_browser.py
  ```

  The suite returns `0` on success by design (`return 1 if FAIL else 0`).

### 1.4 Database integrity

| Check | Expected | Actual | Result |
|-------|----------|--------|--------|
| Demo `SAMPLE:` records | 17 | 17 | PASS |
| Owner of SAMPLE records | demo user id 5 | all 17 owned by id 5 | PASS |
| `demo.analyst@disaster.ai` (URE, id 5) | intact | intact, role=user | PASS |
| `demo.admin@disaster.ai` (ADMIN, id 6) | intact | intact, role=admin | PASS |
| Five disaster categories represented | 5 | earthquake 3, landslide 3, heatwave 3, drought 4, flood 4 | PASS |
| Temporary test **records** | 0 | 0 | PASS |
| Duplicate `(owner, title)` groups | 0 | 0 | PASS |

**Observation (non-functional):** the DB also contains **11 auto-generated test
accounts** (`user_*@disaster.ai` "Test Operator" ×6, `integration_*@disaster.ai`
"Integration Tester" ×5). They own **0 records** and are created by `test_auth.py`
and `test_integration.py`, which (unlike `test_crud.py`/`test_map.py`) do **not**
self-clean. They have no effect on the app or demo data. Per the instruction
*"Do not delete database records"*, these were **left untouched** — see §6.

### 1.5 Live system checks (against the running Flask server)

- **Flask server stability:** server ran continuously through the whole audit with no
  crashes; `/api/health` → 200; all 5 ML bundles loaded; requests served with correct
  statuses.
- **Static assets:** `/js/map.js`, `/js/api.js`, `/js/navigation.js`, `/js/dashboard.js`,
  `/js/disasters.js`, all 4 CSS files, `/login.html` → **200**. No broken images on the
  dashboard (browser E2E). No 404s for referenced assets.
- **API error handling:** unknown `/api/*` → 401 while unauthenticated (auth-first guard,
  no surface leak); bad credentials → 401 `invalid_credentials`; missing fields → 400.
- **Auth/session:** login/logout round-trips correct; `/api/auth/me` 200 when signed in and
  401 after logout; anonymous data APIs → 401; `/` redirects anonymous users to `/login`.
- **Database persistence:** a record created via `POST /api/disasters` (201) was confirmed
  present with an **independent DB session** (on-disk), then deleted via the API (200) and
  confirmed gone — final count back to **17**.
- **Map rendering & marker popups:** verified in the browser E2E (17 markers, popup with
  Disaster/Severity/Latitude/Longitude, details modal).
- **JavaScript console errors:** 0 unexpected (14 benign: expected auth 401s / navigation
  aborts); 0 uncaught page exceptions.
- **Concurrency (401-race regression):** independent HTTP test — **90/90 concurrent
  authenticated requests → 200** (0 spurious 401s). Browser E2E concurrency check also
  0 non-200.

---

## 2. PASS / FAIL counts

| Area | PASS | FAIL |
|------|------|------|
| `test_auth.py` | 37 | 0 |
| `test_crud.py` | 94 | 0 |
| `test_map.py` | 84 | 0 |
| `test_integration.py` | 9 (suites) | 0 |
| `verify_all.py` | OK | 0 |
| Browser E2E (`test_e2e_browser.py`) | 53 | 0 |
| Live system checks (valid assertions) | 29 | 0 |
| DB persistence | 3 | 0 |
| HTTP concurrency | 90 | 0 |
| DB integrity | 7 | 0 |
| **Total** | **406** | **0** |

Note: three initial "failures" in the ad-hoc live-check script were incorrect
assumptions in the checker itself (redirect followed to `/login` = 200 instead of 302;
anonymous unknown-API path intentionally returns 401 not 404; short-password login returns
the shared `weak_password` 400), **not** application defects. Details in §3.

---

## 3. Defects discovered and fixes

**Application defects found: none.** No code was changed in STEP 7.

Non-defect observations (recorded, not changed):

1. `POST /api/auth/login` reuses `validate_credentials`, so a password shorter than the
   minimum length returns **400 `weak_password`** instead of `401 invalid_credentials`.
   The real browser path (valid-length wrong password) correctly returns
   *"Invalid email or password"*. Cosmetic API quirk only — **no change made** (working code).
2. Anonymous requests to an unknown `/api/*` path return **401** (auth guard runs before
   routing) rather than 404. This is deliberate (no API-surface disclosure) — **no change**.
3. The 11 residual auto-generated test accounts described in §1.4 — test-hygiene issue in
   `test_auth.py` / `test_integration.py`, **not** an application defect.

---

## 4. Files modified

**None.** No source or test files were modified during STEP 7 (only temporary
diagnostic scripts were created under the OS temp directory and deleted afterwards).

The three previously-applied fixes remain in place and unchanged:
`frontend/js/map.js` (×2) and `server.py` (×1).

---

## 5. Database integrity result

**PASS.** 17 `SAMPLE:` demo records remain (all owned by demo user id 5); both demo
accounts are intact (`demo.analyst` USER id 5, `demo.admin` ADMIN id 6); all five
disaster categories are represented; no temporary test **records** and no duplicate
records exist; create/read/delete persistence verified against an independent DB
session. The only residual items are auto-generated **test-account** rows (owning 0
records), left in place per the *"do not delete database records"* instruction.

---

## 6. Unresolved environment limitations

1. **Playwright Chromium `debug.log`:** Chromium writes a network-diagnostic
   `debug.log` inside the `ms-playwright` install directory on teardown. Under the
   sandbox this can occasionally surface as a non-zero process exit even when every
   assertion passed. Not reproducible this session (E2E exited 0; 6/6 probes exited 0).
   Workaround without changing security: run the suite from a normal terminal
   (command in §1.3).
2. **Leftover test accounts:** `test_auth.py` and `test_integration.py` create
   throwaway users and do not remove them. Left untouched per instructions. Optional
   cleanup (only if the user approves deleting DB rows) — these rows own no records:

   ```python
   # only the clearly auto-generated test accounts; demo accounts (id 5, 6) are never touched
   from database import SessionLocal
   from db_models import User
   db = SessionLocal()
   for u in db.query(User).all():
       if u.email.startswith("user_") or u.email.startswith("integration_"):
           db.delete(u)
   db.commit(); db.close()
   ```

---

## 7. Overall stability assessment

**STABLE.** All six test suites pass with **406 PASS / 0 FAIL**. The three recent fixes
(the two `map.js` corrections and the `server.py` session/concurrency fix) are verified
correct and regression-free. The server runs continuously without crashes; authentication,
sessions, API error handling, database persistence, map rendering and marker popups all
behave correctly; there are **0 unexpected JavaScript console errors**, 0 uncaught
exceptions, and 0 missing static assets; and the concurrency/401 race is fixed
(90/90 concurrent requests succeed).

No genuine application defect was found, therefore no code was changed (STEP 7 is an
audit). ML model tuning (STEP 8) was **not** started, as instructed.
