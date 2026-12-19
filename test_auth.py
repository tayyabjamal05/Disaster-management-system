"""
DISASTER AI - Authentication & Access-Control Test Suite
========================================================
Exercises the full auth flow plus route protection against the Flask test
client. Run with:  python test_auth.py
"""

import uuid

import server
from database import SessionLocal
from db_models import User

client = server.app.test_client()

PASS = 0
FAIL = 0


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  [PASS] {name} {extra}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name} {extra}")


def unique_email():
    return f"user_{uuid.uuid4().hex[:10]}@disaster.ai"


print("=== AUTH + ACCESS CONTROL TEST SUITE ===")

# ---------------------------------------------------------------------
print("\n--- 1. Unauthenticated access is blocked ---")
for path in ["/api/dashboard", "/api/models", "/api/results", "/api/datasets"]:
    res = client.get(path)
    check(f"GET {path} -> 401", res.status_code == 401, f"(got {res.status_code})")

res = client.post("/api/predict/flood", json={"features": {}})
check("POST /api/predict/flood -> 401", res.status_code == 401, f"(got {res.status_code})")

res = client.get("/")
check("GET / -> redirect to /login", res.status_code in (301, 302) and "/login" in res.headers.get("Location", ""),
      f"(got {res.status_code} -> {res.headers.get('Location')})")

res = client.get("/api/health")
check("GET /api/health public -> 200", res.status_code == 200, f"(got {res.status_code})")

res = client.get("/api/auth/me")
check("GET /api/auth/me signed out -> 401", res.status_code == 401, f"(got {res.status_code})")

# ---------------------------------------------------------------------
print("\n--- 2. Signup validation (negative cases) ---")
bad = [
    ({"email": "not-an-email", "password": "longenough1", "full_name": "Test User"}, 400, "invalid email"),
    ({"email": unique_email(), "password": "short", "full_name": "Test User"}, 400, "weak password"),
    ({"email": unique_email(), "password": "longenough1", "full_name": "X"}, 400, "short name"),
]
for payload, expected, label in bad:
    res = client.post("/api/auth/signup", json=payload)
    check(f"signup rejected ({label})", res.status_code == expected, f"(got {res.status_code})")

# ---------------------------------------------------------------------
print("\n--- 3. Successful signup ---")
email = unique_email()
password = "Str0ngPassw0rd!"
res = client.post("/api/auth/signup", json={"email": email, "password": password, "full_name": "Test Operator"})
data = res.get_json()
check("signup -> 201", res.status_code == 201, f"(got {res.status_code})")
check("signup returns user (no hash)", data and "user" in data and "password_hash" not in (data.get("user") or {}))
check("signup auto-logs in (session set)", res.status_code == 201)

res = client.get("/api/auth/me")
check("GET /api/auth/me -> 200 after signup", res.status_code == 200, f"(got {res.status_code})")

# ---------------------------------------------------------------------
print("\n--- 4. Password is stored hashed (never plaintext) ---")
db = SessionLocal()
try:
    row = db.query(User).filter(User.email == email).first()
    check("user row exists", row is not None)
    check("password stored as hash", row is not None and row.password_hash != password)
    check("hash looks like werkzeug/scrypt", bool(row and row.password_hash and row.password_hash.split(":")[0] in ("scrypt", "pbkdf2")))
finally:
    db.close()

# ---------------------------------------------------------------------
print("\n--- 5. Duplicate signup rejected ---")
res = client.post("/api/auth/signup", json={"email": email, "password": password, "full_name": "Test Operator"})
check("duplicate email -> 409", res.status_code == 409, f"(got {res.status_code})")

# ---------------------------------------------------------------------
print("\n--- 6. Protected API works while authenticated ---")
res = client.get("/api/dashboard")
check("GET /api/dashboard -> 200 (authed)", res.status_code == 200, f"(got {res.status_code})")

res = client.post("/api/predict/flood", json={"features": {}})
check("POST /api/predict/flood -> 200 (authed)", res.status_code == 200, f"(got {res.status_code})")

res = client.get("/")
check("GET / while authed -> dashboard 200", res.status_code == 200, f"(got {res.status_code})")

res = client.get("/login")
check("GET /login while authed -> redirect to /", res.status_code in (301, 302) and res.headers.get("Location", "").endswith("/"),
      f"(got {res.status_code} -> {res.headers.get('Location')})")

# ---------------------------------------------------------------------
print("\n--- 7. Logout destroys the session ---")
res = client.post("/api/auth/logout")
check("logout -> 200", res.status_code == 200, f"(got {res.status_code})")
res = client.get("/api/auth/me")
check("me after logout -> 401", res.status_code == 401, f"(got {res.status_code})")
res = client.get("/api/dashboard")
check("dashboard after logout -> 401", res.status_code == 401, f"(got {res.status_code})")

# ---------------------------------------------------------------------
print("\n--- 8. Login flow ---")
res = client.post("/api/auth/login", json={"email": email, "password": "WrongPassword!!"})
check("login wrong password -> 401", res.status_code == 401, f"(got {res.status_code})")
res = client.post("/api/auth/login", json={"email": "nobody@disaster.ai", "password": password})
check("login unknown email -> 401", res.status_code == 401, f"(got {res.status_code})")
res = client.post("/api/auth/login", json={"email": email.upper(), "password": password})
check("login (case-insensitive email) -> 200", res.status_code == 200, f"(got {res.status_code})")

# ---------------------------------------------------------------------
print("\n--- 9. Session cookie hardening ---")
res = client.post("/api/auth/login", json={"email": email, "password": password})
cookie_header = res.headers.get("Set-Cookie", "")
check("session cookie is HttpOnly", "HttpOnly" in cookie_header, f"({cookie_header})")
check("session cookie is SameSite=Lax", "SameSite=Lax" in cookie_header, f"({cookie_header})")

# ---------------------------------------------------------------------
print("\n--- 10. Page & static asset serving ---")
res = client.get("/")
check("dashboard shell served when authed", res.status_code == 200 and b"user-menu" in res.data,
      f"(got {res.status_code})")

for asset, needle in [("/css/login.css", b"auth-tabs"), ("/js/auth.js", b"window.Auth"), ("/js/api.js", b"window.API")]:
    res = client.get(asset)
    check(f"GET {asset} -> 200", res.status_code == 200 and needle in res.data, f"(got {res.status_code})")

client.post("/api/auth/logout")
res = client.get("/login")
check("GET /login (signed out) -> 200 login page", res.status_code == 200 and b"auth-tabs" in res.data,
      f"(got {res.status_code})")
res = client.get("/")
check("GET / (signed out) -> redirect", res.status_code in (301, 302), f"(got {res.status_code})")

print("\n=== SUMMARY ===")
print(f"  Passed: {PASS}")
print(f"  Failed: {FAIL}")
print("=== " + ("ALL TESTS PASSED" if FAIL == 0 else "SOME TESTS FAILED") + " ===")

raise SystemExit(1 if FAIL else 0)
