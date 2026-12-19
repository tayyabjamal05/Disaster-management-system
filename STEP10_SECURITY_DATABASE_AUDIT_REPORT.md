# DISASTER AI — Step 10: Security & Database Audit Report

**Project:** DISASTER AI — Multi-Disaster Intelligence & Prediction System
**Audit date:** 2026-12-16
**Auditor:** Automated security & database audit (read-only first, then minimal safe fixes)
**Application revision:** Steps 1–9 complete (auth, CRUD, GIS, ML APIs, responsive frontend)
**Scope limitation:** This audit covers the Flask application in the project root (`server.py`, `routes/`, `db_models.py`, `database.py`, `frontend/js/*`, and configuration). It does **not** cover OS hardening, the Cloudflare/CDN edge, model accuracy, or dependencies' upstream CVEs. Passing tests does **not** mean the application is fully secure.

---

## 1. Audit Scope

| Area | What was inspected |
|------|--------------------|
| Authentication & session | Password hashing/verification, session backend/config, cookie flags, expiration, logout invalidation, session fixation, signup/login validation, CSRF posture |
| Authorization & API | Every protected route, ownership checks on disaster records, admin-only paths, IDOR, server-side enforcement of CRUD, prediction & batch input validation, rate-limiting needs |
| Input & application | SQL injection surface, XSS in user content & map popups, file upload / CSV processing, CORS, security headers, debug mode, error handling, secret/log exposure |
| Database | SQLAlchemy models & relationships, FKs, uniqueness, indexes, delete behaviour, transactions/rollback, SQLite config, PostgreSQL compatibility, backup/recovery, JSON-as-DB check |

**Environment:** Windows, Python 3.12, Flask 3.x, SQLAlchemy 2.x, Flask-Session (filesystem), Werkzeug scrypt hashing, SQLite (PostgreSQL-switchable via `DATABASE_URL`).

---

## 2. Executive Summary

The application has a **solid security foundation**: all data/ML APIs are session-protected by a global guard, passwords use Werkzeug scrypt hashing, sessions are server-side with signed HttpOnly `SameSite=Lax` cookies, record ownership is enforced server-side, and all data access goes through the SQLAlchemy ORM (no raw SQL). XSS defenses in the frontend are consistently applied.

However, the audit found **one Critical** and **one High** issue of the same class — **path traversal / arbitrary file read** in three dataset/plot endpoints — which were **fixed** in a safe, backward-compatible way. A **Medium** database-integrity gap (SQLite foreign-key enforcement disabled) was also **fixed**. Several lower-severity hardening items remain (rate limiting, CSRF token, prod cookie flags, verbose errors).

**No user or record was deleted, no database was reset, and no ML model/dataset was modified.** All fixes are additive or confinement-only and do not change any API schema or frontend behaviour. All test suites pass after the fixes, and all Step‑6 invariants hold (17 SAMPLE records, both demo accounts, correct permissions, all 5 disaster categories).

---

## 3. Methodology & Safe-Execution Compliance

- Began with **read-only inspection** (file reads, `sqlite_master`/`PRAGMA` introspection on a read-only connection, source review).
- Non-destructive probes only (traversal probes returned 404; no writes against real data; test suites create and clean up their own temp rows).
- No users/records deleted, no DB reset, no ML model/dataset modified, no API schema or frontend behaviour changed.
- No actual password or secret value is reproduced in this report.
- Every applied change is documented in §5 with before/after intent.

---

## 4. Findings & Severity

### CRITICAL

#### C‑1 — Arbitrary file read via path traversal in `/api/datasets/preview` and `/api/datasets/download`  *(FIXED)*
- **Component:** `server.py` → `preview_dataset()`, `download_dataset()`.
- **Issue:** The `name` query parameter was joined to a dataset directory and resolved **without confinement**. A name such as `../requirements.txt` or `../.env` escaped the dataset root and was read/served to any authenticated user.
- **Evidence (before fix):** `processed_data/../requirements.txt` resolved to the real `requirements.txt`; the preview endpoint returned its contents, and `download` returned the file as an attachment. `/etc/hosts` and `..\..\requirements.txt` were likewise reachable.
- **Impact:** Any authenticated user (see demo user account) could read arbitrary files readable by the server process — including `.env` (the application `SECRET_KEY`, DB URL) and source code — leading to full compromise.
- **Evidence (after fix):** All escape variants now return **404**:

  ```
  preview '../requirements.txt'      -> 404
  preview '../.env'                  -> 404
  preview '..%2F.env'                -> 404
  preview '....//requirements.txt'   -> 404
  preview '/etc/hosts'               -> 404
  preview '..\..\requirements.txt'   -> 404
  preview 'earthquakes_clean.csv'    -> 200   (legitimate dataset still works)
  download '../.env'                 -> 404
  download 'earthquakes_clean.csv'   -> 200   (1,798,410 bytes)
  ```

### HIGH

#### H‑1 — Path traversal in `/api/results/plots/<filename>`  *(FIXED)*
- **Component:** `server.py` → `get_plot()`.
- **Issue:** The `<filename>` route segment was concatenated to the plots directory and served without confinement, allowing read of files outside `results/plots/`.
- **Impact:** Same arbitrary-file-read class as C‑1 (e.g., `../` traversal to project files).
- **Fix & evidence:** Path is now resolved and confined to the plots directory (`PLOTS_DIR.resolve() in plot_file.parents`). Legit plots still serve (`drought_clf_f1.png` → 200, `image/png`). Encoded traversal (`..%2F..%2Frequirements.txt`) no longer reaches the file route — it falls through to the authenticated SPA fallback, which returns the dashboard **HTML** (verified: `text/html`, 122,429 bytes, `<!DOCTYPE html>`, contains no requirements/Flask content), **not** the target file. No file content leaks.

#### H‑2 — No rate limiting on authentication (and other sensitive) endpoints  *(NOT fixed — recommended)*
- **Component:** `routes/auth.py` (`/api/auth/login`, `/api/auth/signup`), plus `/api/predict/*`, `/api/predict/batch`, `/api/datasets/*`.
- **Issue:** There is no throttle, lockout, or backoff. Login can be brute-forced; batch prediction can be used for cheap resource exhaustion.
- **Evidence:** No `flask-limiter` (or equivalent) in `requirements.txt`; no per-IP or per-account counters in the auth blueprint.
- **Impact:** Credential brute-force (High), and abuse/DoS of compute-heavy prediction and dataset-serving endpoints.
- **Remediation:** Add `Flask-Limiter` (per-IP + per-account on login/signup; per-session on predict/batch). Not applied in this step to avoid changing observable behaviour without approval.

### MEDIUM

#### M‑1 — SQLite foreign-key enforcement disabled (FKs inert)  *(FIXED)*
- **Component:** `database.py`.
- **Issue:** SQLite does not enforce foreign keys unless `PRAGMA foreign_keys=ON` is set **per connection**. It was OFF, so the declared FK `disaster_records.created_by → users.id (ON DELETE SET NULL)` and its delete behaviour were not actually enforced.
- **Evidence:** `PRAGMA foreign_keys` returned `0` on a live connection before the fix; `1` after. Existing data is clean (0 orphan rows, 0 NULL-owner rows, `foreign_key_check = []`), so enabling it is safe.
- **Impact:** Orphaned/orphanable records; declared ON DELETE semantics not honoured.

#### M‑2 — CORS is fully open (`CORS(app)` with no origin allow-list)
- **Component:** `server.py`.
- **Issue:** Cross-origin requests are permitted from any origin. Practical risk is **reduced** because authentication is cookie-based with `SameSite=Lax` (cookies are not attached to cross-site state-changing requests) and no `supports_credentials=True` is set, but the policy is broader than necessary.
- **Remediation:** Restrict `origins=[...]` to the known frontend origin(s).

#### M‑3 — No CSRF token on state-changing endpoints
- **Component:** All `POST` routes (signup/login/logout, CRUD create/update/delete).
- **Issue:** Protection relies solely on `SameSite=Lax` (which blocks the cookie on cross-site `POST`). This is a solid baseline but not a defense-in-depth CSRF token.
- **Remediation:** Add a double-submit or synchronizer CSRF token for state-changing requests if the threat model requires it.

#### M‑4 — Verbose error details in 500 responses
- **Component:** e.g. `routes/auth.py` signup `{"error": "Could not create account", "details": str(exc)}`; `server.py` prediction/batch `"details": str(e)`.
- **Issue:** Internal exception strings (paths, parsing internals) can be surfaced to clients.
- **Remediation:** Return a generic message to the client and log details server-side only.

#### M‑5 — Session cookie `Secure` flag defaults to `false`
- **Component:** `server.py` (`SESSION_COOKIE_SECURE` from env, default `false`).
- **Issue:** Fine for local HTTP dev, but a production deployment behind HTTPS must set `SESSION_COOKIE_SECURE=true`, otherwise the cookie could be exposed over plaintext.
- **Remediation:** Enforce `true` in production config.

### LOW

#### L‑1 — Missing application security headers  *(FIXED)*
- **Issue:** No `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`.
- **Evidence (after fix):** `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin` present on responses. No CSP was added (the SPA uses inline handlers and third-party CDNs), to avoid breaking behaviour.

#### L‑2 — `App.showToast()` used `innerHTML` with an interpolated message  *(FIXED)*
- **Component:** `frontend/js/app.js`.
- **Issue:** A string sink (`innerHTML`) received a server-influenced message; a future markup-bearing message could become DOM-XSS.
- **Fix:** Toast is now built with DOM nodes and `textContent` (message inserted as text).

#### L‑3 — `SECRET_KEY` has an insecure development fallback
- **Component:** `server.py` (`os.environ.get("SECRET_KEY", "dev-insecure-change-me")`).
- **Issue:** If `.env` is absent in production, the app silently uses a predictable key (session forgery risk). `.env` currently supplies a strong 64-hex key (value not reproduced here).
- **Remediation:** Fail fast when `SECRET_KEY` is unset in production.

### INFORMATIONAL

- **I‑1 — Sensitive files exist on disk but are NOT version-controlled.** `.env`, `disaster_ai.db`, `.flask_sessions/`, and `debug.log` are present locally. A `git ls-files` check confirmed **none of them are tracked** by git. Ensure `.gitignore` continues to cover them.
- **I‑2 — Unrelated `hack/` directory** exists in the workspace (its own `app.py`/config/agents). It is **not imported** by the main application (`grep "import hack"` → no matches). Recommend removing it from the repository to reduce confusion/attack surface.
- **I‑3 — Test-residue accounts.** The database holds 19 non-demo accounts (`user_*@disaster.ai`, `integration_*@disaster.ai`, all role=`user`) left by prior test runs. They are harmless and were **left intact** per the "do not delete users" rule; they can be pruned manually if desired.
- **I‑4 — Debug mode is off.** `app.run(debug=False)` confirmed — good.
- **I‑5 — Batch CSV upload** is capped at 500 rows but performs no MIME/size/type validation; keep the cap and consider an explicit size limit.

---

## 5. Fixes Applied (exact changes)

> All fixes are **safe and backward-compatible** — confinement/additional headers/DOM-node construction only. No API schema, response shape, or frontend behaviour was changed. No data was modified.

### 5.1 `server.py` — confine plot serving (H‑1)
`get_plot()` now resolves the requested file and serves it **only** if it lies inside `results/plots/`:

```python
@app.route("/api/results/plots/<filename>")
def get_plot(filename):
    """Serve saved matplotlib evaluation plots (confined to the plots directory)."""
    plot_file = (PLOTS_DIR / filename).resolve()
    # Refuse any path that escapes the plots directory (defense-in-depth).
    if PLOTS_DIR.resolve() in plot_file.parents and plot_file.is_file():
        return send_file(str(plot_file), mimetype="image/png")
    return jsonify({"error": "Plot not found"}), 404
```

### 5.2 `server.py` — confine dataset preview/download (C‑1)
Added an approved-roots allow-list and a containment resolver, and rewired both endpoints through it:

```python
DATASET_ROOTS = [PROCESSED_DIR] + [
    BASE_DIR / name for name in ("earthquakes", "landescape", "hatewave", "dragout", "flood")
]

def _safe_dataset_path(filename):
    """Resolve filename to a real file *inside* an approved dataset directory."""
    if not filename or not isinstance(filename, str):
        return None
    for root in DATASET_ROOTS:
        root_resolved = root.resolve()
        candidate = (root / filename).resolve()
        try:
            candidate.relative_to(root_resolved)
        except ValueError:
            continue  # escapes this root -> skip
        if candidate.is_file():
            return candidate
    return None
```

- `preview_dataset()`: `target_path = _safe_dataset_path(filename)` → `404` if `None`.
- `download_dataset()`: `target_path = _safe_dataset_path(filename)` → `404` if `None`.
- Legitimate datasets resolve exactly as before.

### 5.3 `server.py` — additive security headers (L‑1)

```python
@app.after_request
def apply_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response
```

### 5.4 `database.py` — enable SQLite foreign-key enforcement (M‑1)
Added `event` to the SQLAlchemy import and registered a connect-time pragma (no-op for PostgreSQL):

```python
from sqlalchemy import create_engine, event
...
if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):  # noqa: ARG001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
```

### 5.5 `frontend/js/app.js` — XSS-safe toast (L‑2)
Replaced `toast.innerHTML = "..."` string interpolation with DOM-node construction:

```javascript
const icon = document.createElement("i");
icon.setAttribute("data-lucide", iconName);
const span = document.createElement("span");
span.textContent = message;
toast.append(icon, span);
container.appendChild(toast);
```

**Files changed:** `server.py` (3 areas), `database.py` (1 area), `frontend/js/app.js` (1 area). No other files were modified.

---

## 6. Database Audit & Integrity Results

**Read-only inspection (after all fixes and the full test run):**

| Check | Result |
|-------|--------|
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | `[]` (no violations) |
| `PRAGMA journal_mode` | `delete` |
| `PRAGMA foreign_keys` (live engine) | `1` (now enforced — was `0` before the fix) |
| Total `disaster_records` | **17** (all 17 are `SAMPLE:` records) ✅ |
| Orphan records (FK) | 0 |
| NULL-owner records | 0 |
| Duplicate emails | 0 |
| Empty `password_hash` | 0 |
| Password hash prefix | `scrypt:327...` (Werkzeug scrypt) |

**By category (all five work):** drought 4, earthquake 3, flood 4, heatwave 3, landslide 3.
**By severity:** Critical 4, High 5, Low 3, Moderate 5.
**Indexes present:** `ix_users_email`, `ix_disaster_records_created_by`, `ix_disaster_records_disaster_type`, `ix_disaster_records_severity`.
**Demo accounts (present, roles correct, hashes non-empty):** `demo.admin@disaster.ai` (admin), `demo.analyst@disaster.ai` (user).

**Models & constraints (from `db_models.py`):**
- `User`: `email` unique + indexed; `role`; `to_dict()` never exposes the password hash.
- `DisasterRecord`: FK `created_by → users.id` (**ON DELETE SET NULL**), 5 `CheckConstraint`s (valid `disaster_type`, in-range lat/long, valid severity/status), indexes on `disaster_type`, `severity`, `created_by`.

**Transactions/rollback:** All writes use `SessionLocal()` with `commit()` and explicit `rollback()` on `IntegrityError`/exception, with `finally: db.close()` — present in `routes/auth.py` and `routes/disasters.py`.

**SQLite vs PostgreSQL:** Engine switches solely on `DATABASE_URL`; `psycopg2-binary` is already a dependency. The FK pragma is guarded by `DATABASE_URL.startswith("sqlite")`, so PostgreSQL (which enforces FKs natively) is unaffected. `pool_pre_ping=True` is set for connection resilience.

**Backup/recovery:** No automated backup job exists. SQLite uses `journal_mode=delete` (a rollback journal, not WAL); `disaster_ai.db` can be backed up by file copy, but requires quiescing writes. **Recommendation:** scheduled logical dumps (`sqlite3 .backup` / `pg_dump`) + tested restore.

**JSON-as-primary-DB:** Confirmed **no** JSON file is used as the primary datastore — the SQLAlchemy/SQLite database is authoritative. (JSON endpoints serve model results/metadata only.)

---

## 7. Test Results (after the applied fixes)

| Suite | Type | Result |
|-------|------|--------|
| `test_auth.py` | Flask `test_client` | **37 passed, 0 failed** |
| `test_crud.py` | Flask `test_client` | **94 passed, 0 failed** (includes DB constraint checks; cleans up its own rows) |
| `test_map.py` | Flask `test_client` (GIS) | **84 passed, 0 failed** |
| `test_integration.py` | Flask `test_client` | **9/9 suites, 100% success** |
| `test_e2e_browser.py` | Playwright vs live server | **53 passed, 0 failed** (0 unexpected network failures) |
| `test_responsive.py` | Playwright vs live server | **32 passed, 0 failed** |
| ML API verification | `test_integration.py` §7 | All 5 categories return predictions (flood, earthquake, landslide, drought, heatwave) |
| Path-traversal re-verification | in-process probes | All escapes → 404; legit dataset → 200; legit plot → 200 `image/png` |

**Step‑6 invariant confirmation (post-test, read-only):**
- ✅ **17 SAMPLE records** remain intact.
- ✅ **Both demo accounts** remain present (admin + user) with correct roles.
- ✅ **User/admin permissions** correct (ownership enforced server-side; admin cross-user access still works).
- ✅ **All five disaster categories** still function (predictions + map feed + CRUD).

Browser E2E observed expected `401`s only for the deliberate signed-out auth-gating probes; all such cases were classified as expected (0 unexpected failures). The `sklearn` "feature names" warning during prediction is pre-existing and benign.

---

## 8. Remaining Risks & Recommended Remediation

| # | Risk | Severity | Recommendation |
|---|------|----------|----------------|
| 1 | No rate limiting (auth/predict/batch/datasets) | High | Add `Flask-Limiter` with per-IP + per-account limits on login/signup and per-session limits on compute endpoints |
| 2 | No CSRF token (relies on `SameSite=Lax`) | Medium | Add synchronizer/double-submit CSRF token for state-changing routes |
| 3 | Open CORS (`CORS(app)`) | Medium | Restrict `origins` to known frontend host(s) |
| 4 | Verbose `details` in 500 responses | Medium | Return generic client messages; log internals server-side |
| 5 | `SESSION_COOKIE_SECURE=false` by default | Medium | Force `true` in production (HTTPS) |
| 6 | `SECRET_KEY` dev fallback | Low | Fail fast if unset in production |
| 7 | No backup/recovery automation | Medium | Scheduled `sqlite3 .backup` / `pg_dump` + tested restore runbook |
| 8 | Batch CSV: no MIME/size validation | Low | Enforce allowed content types + max upload size |
| 9 | Unrelated `hack/` dir; test-residue users | Informational | Remove `hack/` from repo; optionally prune `user_*`/`integration_*` accounts |
| 10 | Dependency CVEs | Informational | Add `pip-audit`/Dependabot to CI |

---

## 9. Production-Readiness Assessment

**Verdict: Conditional — NOT production-ready as-is; safe for an academic/lab demo.**

**Strengths:** uniform session-gated API surface; scrypt password hashing; server-side sessions with signed HttpOnly `SameSite=Lax` cookies; server-side ownership/authorization enforcement; ORM-only data access (no SQL-injection surface found); consistent frontend XSS escaping; debug mode off; the two Critical/High file-read defects and the Medium FK-integrity gap now fixed.

**Blocking gaps before production:** rate limiting (#1), CSRF token (#2), tightened CORS (#3), non-verbose errors (#4), `Secure` cookie + enforced `SECRET_KEY` in prod (#5, #6), and a tested backup/recovery process (#7).

**Important caveat:** The test suites passing and the fixed findings being closed **do not constitute a guarantee that the application is fully secure**. This was a focused, mostly static audit of the application layer; it does not cover runtime/dependency CVEs, infrastructure, or exhaustive adversarial testing. A dependency scan and, ideally, an external penetration test are recommended before any production deployment.

---

## 10. Stop Point

Step 10 is complete. No documentation or deployment work has been started. Awaiting explicit approval before proceeding beyond Step 10.
