"""
DISASTER AI - Disaster Records CRUD Test Suite
==============================================
Exercises the full CRUD lifecycle plus validation, authorization, ownership
and admin privileges against the Flask test client.

Run with:  python test_crud.py
"""

import sys
import uuid

from sqlalchemy.exc import IntegrityError

import server
from database import SessionLocal
from db_models import DisasterRecord, User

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


def unique_email(prefix="crud"):
    return f"{prefix}_{uuid.uuid4().hex[:10]}@disaster.ai"


def signup(client, email, name="CRUD Tester", password="Str0ngPassw0rd!"):
    return client.post(
        "/api/auth/signup",
        json={"full_name": name, "email": email, "password": password},
    )


def valid_payload(**overrides):
    payload = {
        "disaster_type": "flood",
        "title": "Test Flood Incident",
        "description": "River overflow after sustained rainfall.",
        "location": "Sindh, Pakistan",
        "latitude": 24.8607,
        "longitude": 67.0011,
        "severity": "High",
        "event_date": "2024-08-15",
        "affected_people": 1500,
        "status": "Active",
    }
    payload.update(overrides)
    return payload


print("=== DISASTER RECORDS CRUD TEST SUITE ===")

# ---------------------------------------------------------------------
print("\n--- 0. Test accounts ---")
anon = server.app.test_client()
user1_client = server.app.test_client()
user2_client = server.app.test_client()
admin_client = server.app.test_client()

user1_email = unique_email("user1")
user2_email = unique_email("user2")
admin_email = unique_email("admin")

res = signup(user1_client, user1_email, "User One")
check("user1 signup -> 201", res.status_code == 201, f"(got {res.status_code})")
user1_id = (res.get_json() or {}).get("user", {}).get("id")

res = signup(user2_client, user2_email, "User Two")
check("user2 signup -> 201", res.status_code == 201, f"(got {res.status_code})")
user2_id = (res.get_json() or {}).get("user", {}).get("id")

res = signup(admin_client, admin_email, "Admin User")
check("admin signup -> 201", res.status_code == 201, f"(got {res.status_code})")
admin_id = (res.get_json() or {}).get("user", {}).get("id")

# Promote the third account to the admin role (as an operator would do)
db = SessionLocal()
try:
    admin_row = db.query(User).filter(User.email == admin_email).first()
    admin_row.role = "admin"
    db.commit()
finally:
    db.close()

res = admin_client.get("/api/auth/me")
admin_payload = (res.get_json() or {}).get("user", {})
check("promoted account reports is_admin", admin_payload.get("is_admin") is True,
      f"(role={admin_payload.get('role')})")

# ---------------------------------------------------------------------
print("\n--- 1. Unauthenticated access is blocked ---")
check("POST /api/disasters -> 401", anon.post("/api/disasters", json=valid_payload()).status_code == 401)
check("GET /api/disasters -> 401", anon.get("/api/disasters").status_code == 401)
check("GET /api/disasters/1 -> 401", anon.get("/api/disasters/1").status_code == 401)
check("PUT /api/disasters/1 -> 401", anon.put("/api/disasters/1", json=valid_payload()).status_code == 401)
check("PATCH /api/disasters/1 -> 401", anon.patch("/api/disasters/1", json={"severity": "Low"}).status_code == 401)
check("DELETE /api/disasters/1 -> 401", anon.delete("/api/disasters/1").status_code == 401)

# ---------------------------------------------------------------------
print("\n--- 2. Create a disaster record ---")
res = user1_client.post("/api/disasters", json=valid_payload())
body = res.get_json() or {}
record = body.get("record") or {}
record_id = record.get("id")

check("POST valid record -> 201", res.status_code == 201, f"(got {res.status_code})")
check("response returns the created record", bool(record_id))
check("creator info saved (created_by = session user)", record.get("created_by") == user1_id,
      f"(got {record.get('created_by')} expected {user1_id})")
check("creator relationship included", (record.get("creator") or {}).get("id") == user1_id)
check("created_at / updated_at populated",
      bool(record.get("created_at")) and bool(record.get("updated_at")))
check("fields persisted unchanged",
      record.get("disaster_type") == "flood" and record.get("severity") == "High"
      and record.get("affected_people") == 1500 and record.get("location") == "Sindh, Pakistan")

# Defaults + never trusting client-supplied ownership
res = user1_client.post("/api/disasters", json={
    "disaster_type": "drought",
    "title": "Drought Defaults Check",
    "location": "Thar Desert",
    "latitude": 24.5,
    "longitude": 70.0,
    "severity": "Low",
    "created_by": user2_id,
    "id": 999999,
})
defaults_record = (res.get_json() or {}).get("record") or {}
defaults_id = defaults_record.get("id")
check("defaults applied (status=Active, affected_people=0)",
      defaults_record.get("status") == "Active" and defaults_record.get("affected_people") == 0,
      f"(status={defaults_record.get('status')}, affected={defaults_record.get('affected_people')})")
check("client-supplied created_by is ignored", defaults_record.get("created_by") == user1_id,
      f"(got {defaults_record.get('created_by')})")
check("client-supplied id is ignored", defaults_id != 999999, f"(got {defaults_id})")

# A record owned by user2 (used later for ownership checks)
res = user2_client.post("/api/disasters", json=valid_payload(
    title="User2 Landslide Event", disaster_type="landslide", location="Hunza Valley", severity="Critical"))
user2_record = (res.get_json() or {}).get("record") or {}
user2_record_id = user2_record.get("id")
check("user2 can create own record -> 201", res.status_code == 201, f"(got {res.status_code})")

# ---------------------------------------------------------------------
print("\n--- 3. Read all records ---")
res = user1_client.get("/api/disasters")
body = res.get_json() or {}
user1_records = body.get("records") or []
check("GET /api/disasters -> 200", res.status_code == 200, f"(got {res.status_code})")
check("count field matches records length", body.get("count") == len(user1_records))
check("user1 sees own records", all(r.get("created_by") == user1_id for r in user1_records))
check("user1 does NOT see user2 records", all(r.get("id") != user2_record_id for r in user1_records))
check("user1 list contains the created records",
      {record_id, defaults_id}.issubset({r.get("id") for r in user1_records}))

res = admin_client.get("/api/disasters")
admin_records = (res.get_json() or {}).get("records") or []
admin_ids = {r.get("id") for r in admin_records}
check("admin sees records from every user",
      {record_id, user2_record_id}.issubset(admin_ids), f"(admin saw {len(admin_ids)} records)")

# Filters
res = user1_client.get("/api/disasters?search=Thar")
found = (res.get_json() or {}).get("records") or []
check("search by location works", len(found) == 1 and found[0].get("id") == defaults_id,
      f"(got {len(found)})")

res = user1_client.get("/api/disasters?search=Drought%20Defaults")
found = (res.get_json() or {}).get("records") or []
check("search by title works", len(found) == 1 and found[0].get("id") == defaults_id,
      f"(got {len(found)})")

res = user1_client.get("/api/disasters?disaster_type=drought")
found = (res.get_json() or {}).get("records") or []
check("filter by disaster_type works",
      len(found) == 1 and all(r.get("disaster_type") == "drought" for r in found))

res = user1_client.get("/api/disasters?severity=High")
found = (res.get_json() or {}).get("records") or []
check("filter by severity works",
      len(found) == 1 and all(r.get("severity") == "High" for r in found))

check("invalid disaster_type filter -> 400",
      user1_client.get("/api/disasters?disaster_type=volcano").status_code == 400)
check("invalid severity filter -> 400",
      user1_client.get("/api/disasters?severity=Extreme").status_code == 400)

# ---------------------------------------------------------------------
print("\n--- 4. Read a single record ---")
res = user1_client.get(f"/api/disasters/{record_id}")
single = (res.get_json() or {}).get("record") or {}
check("GET own record -> 200", res.status_code == 200, f"(got {res.status_code})")
check("single record matches created record", single.get("id") == record_id)

check("GET another user's record -> 403",
      user1_client.get(f"/api/disasters/{user2_record_id}").status_code == 403)
check("admin GET any record -> 200",
      admin_client.get(f"/api/disasters/{user2_record_id}").status_code == 200)
check("GET missing record -> 404", user1_client.get("/api/disasters/987654").status_code == 404)

# ---------------------------------------------------------------------
print("\n--- 5. Update a record (PUT) ---")
updated = valid_payload(
    title="Updated Flood Incident",
    description="Revised assessment.",
    location="Punjab, Pakistan",
    latitude=31.5204,
    longitude=74.3587,
    severity="Critical",
    affected_people=4200,
    status="Monitoring",
)
res = user1_client.put(f"/api/disasters/{record_id}", json=updated)
body = res.get_json() or {}
after = body.get("record") or {}
check("PUT own record -> 200", res.status_code == 200, f"(got {res.status_code})")
check("PUT replaced every field",
      after.get("title") == "Updated Flood Incident"
      and after.get("location") == "Punjab, Pakistan"
      and after.get("severity") == "Critical"
      and after.get("affected_people") == 4200
      and after.get("status") == "Monitoring"
      and after.get("latitude") == 31.5204)
check("updated_at present after update", bool(after.get("updated_at")))
check("owner unchanged after update", after.get("created_by") == user1_id)
check("server-side change persisted",
      ((user1_client.get(f"/api/disasters/{record_id}").get_json() or {}).get("record") or {}).get("title")
      == "Updated Flood Incident")

check("PUT with missing required field -> 400",
      user1_client.put(f"/api/disasters/{record_id}", json={"title": "Only a title"}).status_code == 400)
check("PUT with out-of-range latitude -> 400",
      user1_client.put(f"/api/disasters/{record_id}", json=valid_payload(latitude=120)).status_code == 400)
check("PUT on missing record -> 404",
      user1_client.put("/api/disasters/987654", json=valid_payload()).status_code == 404)

# ---------------------------------------------------------------------
print("\n--- 6. Partially update a record (PATCH) ---")
res = user1_client.patch(f"/api/disasters/{record_id}", json={"severity": "Moderate"})
after = (res.get_json() or {}).get("record") or {}
check("PATCH own record -> 200", res.status_code == 200, f"(got {res.status_code})")
check("PATCH changed only the supplied field", after.get("severity") == "Moderate")
check("PATCH left other fields untouched",
      after.get("title") == "Updated Flood Incident" and after.get("affected_people") == 4200)

res = user1_client.patch(f"/api/disasters/{record_id}", json={"status": "Resolved", "affected_people": 5000})
after = (res.get_json() or {}).get("record") or {}
check("PATCH multiple fields at once",
      after.get("status") == "Resolved" and after.get("affected_people") == 5000)

check("PATCH with invalid severity -> 400",
      user1_client.patch(f"/api/disasters/{record_id}", json={"severity": "Catastrophic"}).status_code == 400)
check("PATCH with empty body -> 400",
      user1_client.patch(f"/api/disasters/{record_id}", json={}).status_code == 400)
check("PATCH on missing record -> 404",
      user1_client.patch("/api/disasters/987654", json={"severity": "Low"}).status_code == 404)

# ---------------------------------------------------------------------
print("\n--- 7. Invalid input validation (POST) ---")
invalid_cases = [
    ("invalid disaster_type", valid_payload(disaster_type="volcano")),
    ("invalid severity", valid_payload(severity="Extreme")),
    ("missing title", {k: v for k, v in valid_payload().items() if k != "title"}),
    ("missing location", {k: v for k, v in valid_payload().items() if k != "location"}),
    ("missing latitude", {k: v for k, v in valid_payload().items() if k != "latitude"}),
    ("missing severity", {k: v for k, v in valid_payload().items() if k != "severity"}),
    ("latitude above 90", valid_payload(latitude=90.5)),
    ("latitude below -90", valid_payload(latitude=-95)),
    ("longitude above 180", valid_payload(longitude=181)),
    ("longitude below -180", valid_payload(longitude=-200)),
    ("non numeric latitude", valid_payload(latitude="north")),
    ("negative affected_people", valid_payload(affected_people=-10)),
    ("non integer affected_people", valid_payload(affected_people=12.5)),
    ("title too short", valid_payload(title="ab")),
    ("invalid event_date", valid_payload(event_date="15-08-2024")),
    ("invalid status", valid_payload(status="Deleted")),
    ("title of wrong type", valid_payload(title=12345)),
    ("JSON array body", [1, 2, 3]),
]
for label, payload in invalid_cases:
    res = user1_client.post("/api/disasters", json=payload)
    check(f"rejected: {label} -> 400", res.status_code == 400, f"(got {res.status_code})")

check("validation error returns structured details",
      isinstance((user1_client.post("/api/disasters", json={"title": "x"}).get_json() or {}).get("details"), list))

# Case-insensitive coercions that SHOULD succeed
res = user1_client.post("/api/disasters", json=valid_payload(
    disaster_type="EARTHQUAKE", severity="critical", status="archived", title="Case Coercion Check"))
coerced = (res.get_json() or {}).get("record") or {}
coerced_id = coerced.get("id")
check("disaster_type/severity/status are case-normalised",
      res.status_code == 201 and coerced.get("disaster_type") == "earthquake"
      and coerced.get("severity") == "Critical" and coerced.get("status") == "Archived",
      f"(got {coerced.get('disaster_type')}/{coerced.get('severity')}/{coerced.get('status')})")

# ---------------------------------------------------------------------
print("\n--- 8. User ownership restrictions ---")
check("user2 GET user1 record -> 403",
      user2_client.get(f"/api/disasters/{record_id}").status_code == 403)
check("user2 PUT user1 record -> 403",
      user2_client.put(f"/api/disasters/{record_id}", json=valid_payload()).status_code == 403)
check("user2 PATCH user1 record -> 403",
      user2_client.patch(f"/api/disasters/{record_id}", json={"severity": "Low"}).status_code == 403)
check("user2 DELETE user1 record -> 403",
      user2_client.delete(f"/api/disasters/{record_id}").status_code == 403)
check("user1 record untouched after forbidden edits",
      ((user1_client.get(f"/api/disasters/{record_id}").get_json() or {}).get("record") or {}).get("severity")
      == "Moderate")

# ---------------------------------------------------------------------
print("\n--- 9. Admin permissions ---")
res = admin_client.put(f"/api/disasters/{user2_record_id}", json=valid_payload(
    title="Admin corrected landslide", disaster_type="landslide", location="Hunza Valley", severity="High"))
check("admin PUT any record -> 200", res.status_code == 200, f"(got {res.status_code})")
check("admin edit persisted",
      ((admin_client.get(f"/api/disasters/{user2_record_id}").get_json() or {}).get("record") or {}).get("title")
      == "Admin corrected landslide")
check("admin PATCH any record -> 200",
      admin_client.patch(f"/api/disasters/{record_id}", json={"status": "Monitoring"}).status_code == 200)

res = admin_client.post("/api/disasters", json=valid_payload(title="Admin Own Record"))
admin_own_id = ((res.get_json() or {}).get("record") or {}).get("id")
check("admin can create records", res.status_code == 201)
check("admin record is owned by the admin",
      ((admin_client.get(f"/api/disasters/{admin_own_id}").get_json() or {}).get("record") or {}).get("created_by")
      == admin_id)

# ---------------------------------------------------------------------
print("\n--- 10. Delete a record ---")
res = user1_client.delete(f"/api/disasters/{coerced_id}")
check("DELETE own record -> 200", res.status_code == 200, f"(got {res.status_code})")
check("deleted record is gone (404)",
      user1_client.get(f"/api/disasters/{coerced_id}").status_code == 404)
check("DELETE of already deleted record -> 404",
      user1_client.delete(f"/api/disasters/{coerced_id}").status_code == 404)
check("admin DELETE any record -> 200",
      admin_client.delete(f"/api/disasters/{user2_record_id}").status_code == 200)
check("user2 cannot delete after admin deleted -> 404",
      user2_client.delete(f"/api/disasters/{user2_record_id}").status_code == 404)

# ---------------------------------------------------------------------
print("\n--- 11. Database persistence & constraints ---")
db = SessionLocal()
try:
    row = db.query(DisasterRecord).filter(DisasterRecord.id == record_id).first()
    check("record exists as a real DB row", row is not None)
    check("DB row stores correct owner and columns",
          row is not None and row.created_by == user1_id and row.disaster_type == "flood")
    check("DB row stores a real date object",
          row is not None and str(row.event_date) == "2024-08-15", f"(got {row.event_date if row else None})")
    check("record timestamps are set in the DB",
          row is not None and row.created_at is not None and row.updated_at is not None)

    db.query(DisasterRecord).filter(DisasterRecord.title == "Direct Insert Check").delete()
    db.commit()

    bad_type_blocked = False
    try:
        db.add(DisasterRecord(
            disaster_type="volcano", title="Direct Insert Check", location="Nowhere",
            latitude=10.0, longitude=10.0, severity="Low", affected_people=0,
        ))
        db.commit()
    except IntegrityError:
        bad_type_blocked = True
        db.rollback()
    check("DB CheckConstraint blocks an invalid disaster_type", bad_type_blocked)

    db.query(DisasterRecord).filter(DisasterRecord.title == "Direct Insert Check").delete()
    db.commit()

    bad_lat_blocked = False
    try:
        db.add(DisasterRecord(
            disaster_type="flood", title="Direct Insert Check", location="Nowhere",
            latitude=200.0, longitude=10.0, severity="Low", affected_people=0,
        ))
        db.commit()
    except IntegrityError:
        bad_lat_blocked = True
        db.rollback()
    check("DB CheckConstraint blocks an out-of-range latitude", bad_lat_blocked)

    db.query(DisasterRecord).filter(DisasterRecord.title == "Direct Insert Check").delete()
    db.commit()
finally:
    db.close()

check("records survive across independent requests (no client-side storage)",
      user1_client.get("/api/disasters").status_code == 200
      and len((user1_client.get("/api/disasters").get_json() or {}).get("records") or []) >= 2)

# ---------------------------------------------------------------------
print("\n--- 12. Cleanup test data ---")
db = SessionLocal()
try:
    test_emails = [user1_email, user2_email, admin_email]
    user_ids = [u.id for u in db.query(User).filter(User.email.in_(test_emails)).all()]
    removed_records = 0
    if user_ids:
        removed_records = db.query(DisasterRecord).filter(
            DisasterRecord.created_by.in_(user_ids)
        ).delete(synchronize_session=False)
    removed_users = db.query(User).filter(User.email.in_(test_emails)).delete(synchronize_session=False)
    db.commit()
    print(f"  [INFO] removed {removed_records} test records and {removed_users} test users")
finally:
    db.close()

# ---------------------------------------------------------------------
print("\n" + "=" * 60)
print(f"CRUD TEST RESULTS: {PASS} passed, {FAIL} failed, {PASS + FAIL} total")
print("=" * 60)

sys.exit(1 if FAIL else 0)
