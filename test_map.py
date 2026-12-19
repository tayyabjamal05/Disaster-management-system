"""
DISASTER AI - Interactive GIS Map Test Suite
============================================
Verifies the Interactive GIS Disaster Map feature end to end against the
Flask test client and the real relational database.

The map has two layers:
  1. BASE MAP          - OpenStreetMap tiles rendered by Leaflet (client side).
  2. DISASTER POINTS   - one marker per accessible DisasterRecord, served
                         live by the existing authenticated /api/disasters API.

Because Leaflet runs in the browser, this suite verifies:
  * the map page + static assets are served and login-protected (auth),
  * the point data really comes from the database (never hardcoded),
  * coordinates are returned correctly and invalid coordinates are excluded,
  * all five disaster categories are supported,
  * ownership / admin authorization rules are respected,
  * filters return the correct records,
  * created / updated / deleted records are reflected in the map feed.

Run with:  python test_map.py
"""

import re
import sys
import uuid

import server
from database import SessionLocal
from db_models import DISASTER_TYPES, DisasterRecord, User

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


def unique_email(prefix="map"):
    return f"{prefix}_{uuid.uuid4().hex[:10]}@disaster.ai"


def signup(client, email, name="Map Tester", password="Str0ngPassw0rd!"):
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


print("=== DISASTER AI - INTERACTIVE GIS MAP TEST SUITE ===")

# ---------------------------------------------------------------------
print("\n--- 0. Test accounts (user1, user2, admin) ---")
anon = server.app.test_client()
user1_client = server.app.test_client()
user2_client = server.app.test_client()
admin_client = server.app.test_client()

user1_email = unique_email("mapuser1")
user2_email = unique_email("mapuser2")
admin_email = unique_email("mapadmin")

res = signup(user1_client, user1_email, "Map User One")
check("user1 signup -> 201", res.status_code == 201, f"(got {res.status_code})")
user1_id = (res.get_json() or {}).get("user", {}).get("id")

res = signup(user2_client, user2_email, "Map User Two")
check("user2 signup -> 201", res.status_code == 201, f"(got {res.status_code})")
user2_id = (res.get_json() or {}).get("user", {}).get("id")

res = signup(admin_client, admin_email, "Map Admin")
check("admin signup -> 201", res.status_code == 201, f"(got {res.status_code})")
admin_id = (res.get_json() or {}).get("user", {}).get("id")

# Promote the third account to admin (as an operator would with make_admin.py)
db = SessionLocal()
try:
    admin_row = db.query(User).filter(User.email == admin_email).first()
    admin_row.role = "admin"
    db.commit()
finally:
    db.close()

check("promoted account reports is_admin",
      ((admin_client.get("/api/auth/me").get_json() or {}).get("user", {}) or {}).get("is_admin") is True)

# ---------------------------------------------------------------------
print("\n--- 1. Map page requires authentication ---")
res = anon.get("/")
check("GET / without a session redirects to /login",
      res.status_code in (301, 302) and "/login" in (res.headers.get("Location") or ""),
      f"(status={res.status_code}, location={res.headers.get('Location')})")

res = anon.get("/js/map.js")
check("map.js static asset is reachable", res.status_code == 200, f"(got {res.status_code})")

# The dashboard shell (which hosts #view-map) must not leak to anonymous callers
check("dashboard shell is NOT served to anonymous callers",
      b'id="view-map"' not in res.data and b'id="disasterMap"' not in res.data)

res = user1_client.get("/")
html = res.data.decode("utf-8", errors="ignore")
check("authenticated GET / serves the dashboard shell -> 200", res.status_code == 200, f"(got {res.status_code})")
check("shell contains the map view section (#view-map)", 'id="view-map"' in html)
check("shell contains the map canvas (#disasterMap)", 'id="disasterMap"' in html)
check("shell wires the map module script (js/map.js)", "js/map.js" in html)
check("shell includes a nav item for the GIS map (data-page=\"map\")", 'data-page="map"' in html)
check("shell embeds the Leaflet library (Leaflet.js)", "leaflet" in html.lower())

# Legend + KPI containers required by the spec must exist in the markup
for element_id in ["mapLegend", "mapStatTotal", "mapStatEarthquake", "mapStatFlood",
                   "mapStatLandslide", "mapStatWeather", "mapStateOverlay"]:
    check(f"shell contains #{element_id}", f'id="{element_id}"' in html)

res = user1_client.get("/js/map.js")
map_js = res.data.decode("utf-8", errors="ignore")
check("map.js is served with JS content-type",
      "javascript" in (res.headers.get("Content-Type") or "").lower(), f"(got {res.headers.get('Content-Type')})")
check("map.js creates an OpenStreetMap base tile layer",
      "tile.openstreetmap.org" in map_js and "L.tileLayer" in map_js)
check("map.js creates a separate disaster point layer (featureGroup)",
      "featureGroup" in map_js)
check("map.js exposes an independent layer control",
      "control" in map_js and "layers" in map_js)
check("map.js fetches point data from the authenticated API (no hardcoding)",
      "API.listDisasters" in map_js)
check("map.js validates coordinates before drawing markers",
      "isValidCoordinate" in map_js and "Number.isFinite" in map_js)
check("map.js guards against duplicate map initialisation",
      "if (this.map)" in map_js and "ensureMap" in map_js)
check("map popup offers a View Full Details action",
      "View Full Details" in map_js and "DisasterRecords.openView" in map_js)

# ---------------------------------------------------------------------
print("\n--- 2. Point data comes from the database (not hardcoded) ---")
res = user1_client.post("/api/disasters", json=valid_payload(
    title="Karachi Flood Watch", disaster_type="flood", location="Karachi, Pakistan",
    latitude=24.8607, longitude=67.0011, severity="High"))
db_record = (res.get_json() or {}).get("record") or {}
record_id = db_record.get("id")
check("create a map record -> 201", res.status_code == 201, f"(got {res.status_code})")

db = SessionLocal()
try:
    row = db.query(DisasterRecord).filter(DisasterRecord.id == record_id).first()
    check("record exists as a real database row", row is not None)
    check("database row stores the exact coordinates",
          row is not None and abs(row.latitude - 24.8607) < 1e-9 and abs(row.longitude - 67.0011) < 1e-9)
finally:
    db.close()

res = user1_client.get("/api/disasters")
feed = (res.get_json() or {}).get("records") or []
feed_ids = {r.get("id") for r in feed}
check("map feed (/api/disasters) returns the database record", record_id in feed_ids,
      f"({len(feed)} records returned)")
check("map feed record carries latitude & longitude",
      all(r.get("latitude") is not None and r.get("longitude") is not None for r in feed))
check("map.js declares no hardcoded sample coordinates",
      not re.search(r"\[\s*-?\d+\.\d+\s*,\s*-?\d+\.\d+\s*\]", map_js))

# ---------------------------------------------------------------------
print("\n--- 3. Latitude and longitude are correctly returned ---")
single = (user1_client.get(f"/api/disasters/{record_id}").get_json() or {}).get("record") or {}
check("single record latitude is returned exactly",
      isinstance(single.get("latitude"), (int, float)) and abs(single["latitude"] - 24.8607) < 1e-9,
      f"(got {single.get('latitude')})")
check("single record longitude is returned exactly",
      isinstance(single.get("longitude"), (int, float)) and abs(single["longitude"] - 67.0011) < 1e-9,
      f"(got {single.get('longitude')})")
check("coordinates are JSON numbers (not strings)",
      isinstance(single.get("latitude"), (int, float)) and isinstance(single.get("longitude"), (int, float)))

# Negative + boundary coordinates should round-trip
res = user2_client.post("/api/disasters", json=valid_payload(
    title="Southern Ocean Tremor", disaster_type="earthquake", location="Southern Ocean",
    latitude=-45.5, longitude=-120.25, severity="Moderate"))
neg = (res.get_json() or {}).get("record") or {}
check("negative coordinates are accepted and returned",
      neg.get("latitude") == -45.5 and neg.get("longitude") == -120.25,
      f"(got {neg.get('latitude')}, {neg.get('longitude')})")

# ---------------------------------------------------------------------
print("\n--- 4. All five disaster categories are supported ---")
category_coords = {
    "earthquake": (35.0, 70.0),
    "landslide": (36.3, 74.6),
    "heatwave": (31.5, 74.3),
    "drought": (24.5, 70.0),
    "flood": (24.86, 67.0),
}
created_by_type = {}
for i, dtype in enumerate(DISASTER_TYPES):
    lat, lng = category_coords[dtype]
    res = user1_client.post("/api/disasters", json=valid_payload(
        title=f"Map Category {dtype.title()} {i}", disaster_type=dtype, location=f"Zone {dtype}",
        latitude=lat, longitude=lng, severity="Moderate"))
    created_by_type[dtype] = ((res.get_json() or {}).get("record") or {}).get("id")
    check(f"can create a '{dtype}' disaster record", res.status_code == 201, f"(got {res.status_code})")

feed = (user1_client.get("/api/disasters").get_json() or {}).get("records") or []
feed_types = {r.get("disaster_type") for r in feed}
check("map feed contains all five disaster categories",
      set(DISASTER_TYPES).issubset(feed_types), f"(saw {sorted(feed_types)})")

for dtype in DISASTER_TYPES:
    res = user1_client.get(f"/api/disasters?disaster_type={dtype}")
    found = (res.get_json() or {}).get("records") or []
    check(f"filterable by '{dtype}'",
          len(found) >= 1 and all(r.get("disaster_type") == dtype for r in found),
          f"({len(found)} matches)")

# ---------------------------------------------------------------------
print("\n--- 5. Invalid coordinates are rejected or safely excluded ---")
check("latitude above 90 -> 400",
      user1_client.post("/api/disasters", json=valid_payload(latitude=120)).status_code == 400)
check("latitude below -90 -> 400",
      user1_client.post("/api/disasters", json=valid_payload(latitude=-95)).status_code == 400)
check("longitude above 180 -> 400",
      user1_client.post("/api/disasters", json=valid_payload(longitude=181)).status_code == 400)
check("longitude below -180 -> 400",
      user1_client.post("/api/disasters", json=valid_payload(longitude=-200)).status_code == 400)
check("non-numeric latitude -> 400",
      user1_client.post("/api/disasters", json=valid_payload(latitude="north")).status_code == 400)
check("NaN latitude -> 400",
      user1_client.post("/api/disasters", json=valid_payload(latitude="NaN")).status_code == 400)

# The DB CHECK constraints are the final safety net for invalid coordinates
db = SessionLocal()
try:
    blocked = False
    try:
        db.add(DisasterRecord(
            disaster_type="flood", title="Bad Coord Row", location="Nowhere",
            latitude=200.0, longitude=10.0, severity="Low", affected_people=0,
            created_by=user1_id))
        db.commit()
    except Exception:
        blocked = True
        db.rollback()
    check("DB CheckConstraint blocks an out-of-range latitude (final safety net)", blocked)
finally:
    db.close()

check("client-side renderer excludes invalid coordinates defensively",
      "lat >= -90" in map_js and "lng <= 180" in map_js and "skipped" in map_js)

# ---------------------------------------------------------------------
print("\n--- 6. User ownership restrictions are respected ---")
user1_feed = (user1_client.get("/api/disasters").get_json() or {}).get("records") or []
user2_feed = (user2_client.get("/api/disasters").get_json() or {}).get("records") or []

check("user1 map feed only contains user1 records",
      all(r.get("created_by") == user1_id for r in user1_feed))
check("user2 map feed only contains user2 records",
      all(r.get("created_by") == user2_id for r in user2_feed))
check("user1 does NOT see user2's mappable record",
      all(r.get("id") != neg.get("id") for r in user1_feed))
check("user2 does NOT see user1's mappable records",
      all(r.get("id") not in feed_ids for r in user2_feed))
check("user2 cannot fetch user1's record directly -> 403",
      user2_client.get(f"/api/disasters/{record_id}").status_code == 403)

# ---------------------------------------------------------------------
print("\n--- 7. Admin can view all authorized records ---")
admin_feed = (admin_client.get("/api/disasters").get_json() or {}).get("records") or []
admin_ids = {r.get("id") for r in admin_feed}
check("admin map feed spans every user",
      {record_id, neg.get("id")}.issubset(admin_ids), f"(admin saw {len(admin_ids)} records)")
check("admin feed contains records owned by more than one user",
      len({r.get("created_by") for r in admin_feed}) >= 2)
check("admin can fetch any single record -> 200",
      admin_client.get(f"/api/disasters/{record_id}").status_code == 200)

# ---------------------------------------------------------------------
print("\n--- 8. Filters return correct results ---")
check("filter by disaster_type returns only that type",
      all(r.get("disaster_type") == "flood"
          for r in (user1_client.get("/api/disasters?disaster_type=flood").get_json() or {}).get("records") or []))

check("filter by severity returns only that severity",
      all(r.get("severity") == "Moderate"
          for r in (user1_client.get("/api/disasters?severity=Moderate").get_json() or {}).get("records") or []))

check("filter by status returns only that status",
      all(r.get("status") == "Active"
          for r in (user1_client.get("/api/disasters?status=Active").get_json() or {}).get("records") or []))

res = user1_client.get("/api/disasters?search=Karachi")
search_hits = (res.get_json() or {}).get("records") or []
check("search by location returns the matching record",
      len(search_hits) == 1 and search_hits[0].get("id") == record_id, f"(got {len(search_hits)})")

check("combined filters intersect correctly",
      all(r.get("disaster_type") == "flood" and r.get("severity") == "High"
          for r in (user1_client.get("/api/disasters?disaster_type=flood&severity=High").get_json() or {}).get("records") or []))

check("invalid disaster_type filter -> 400",
      user1_client.get("/api/disasters?disaster_type=volcano").status_code == 400)
check("invalid severity filter -> 400",
      user1_client.get("/api/disasters?severity=Extreme").status_code == 400)
check("invalid status filter -> 400",
      user1_client.get("/api/disasters?status=Deleted").status_code == 400)
check("filters never leak another user's records",
      all(r.get("created_by") == user1_id
          for r in (user1_client.get("/api/disasters?disaster_type=earthquake").get_json() or {}).get("records") or []))

# ---------------------------------------------------------------------
print("\n--- 9. Newly created records become available to the map ---")
res = user1_client.post("/api/disasters", json=valid_payload(
    title="Freshly Mapped Wildfire Drought", disaster_type="drought", location="Cholistan",
    latitude=28.3, longitude=71.6, severity="Critical", status="Monitoring"))
fresh = (res.get_json() or {}).get("record") or {}
fresh_id = fresh.get("id")
check("create a new record -> 201", res.status_code == 201, f"(got {res.status_code})")

feed_ids_after = {r.get("id") for r in (user1_client.get("/api/disasters").get_json() or {}).get("records") or []}
check("new record appears in the map feed immediately", fresh_id in feed_ids_after)
check("new record is a valid mappable point",
      fresh.get("latitude") == 28.3 and fresh.get("longitude") == 71.6
      and fresh.get("disaster_type") == "drought")

# ---------------------------------------------------------------------
print("\n--- 10. Updated and deleted records are reflected in the map feed ---")
res = user1_client.patch(f"/api/disasters/{fresh_id}",
                         json={"latitude": 29.0, "longitude": 72.0, "severity": "High"})
updated = (res.get_json() or {}).get("record") or {}
check("PATCH updates the mapped coordinates -> 200", res.status_code == 200, f"(got {res.status_code})")
check("updated coordinates are reflected in the response",
      updated.get("latitude") == 29.0 and updated.get("longitude") == 72.0 and updated.get("severity") == "High")

refetched = (user1_client.get(f"/api/disasters/{fresh_id}").get_json() or {}).get("record") or {}
check("updated coordinates persist server-side (survive the next map load)",
      refetched.get("latitude") == 29.0 and refetched.get("longitude") == 72.0)

res = user1_client.delete(f"/api/disasters/{fresh_id}")
check("DELETE the record -> 200", res.status_code == 200, f"(got {res.status_code})")
feed_ids_final = {r.get("id") for r in (user1_client.get("/api/disasters").get_json() or {}).get("records") or []}
check("deleted record disappears from the map feed", fresh_id not in feed_ids_final)
check("deleted record is gone (404 on direct fetch)",
      user1_client.get(f"/api/disasters/{fresh_id}").status_code == 404)

# ---------------------------------------------------------------------
print("\n--- 11. End-to-end: map feed survives independent requests (no client storage) ---")
check("map feed is reproducible across fresh requests (server-side source of truth)",
      user1_client.get("/api/disasters").status_code == 200
      and (user1_client.get("/api/disasters").get_json() or {}).get("count")
      == len((user1_client.get("/api/disasters").get_json() or {}).get("records") or []))

# ---------------------------------------------------------------------
print("\n--- 12. Cleanup test data ---")
db = SessionLocal()
try:
    test_emails = [user1_email, user2_email, admin_email]
    user_ids = [u.id for u in db.query(User).filter(User.email.in_(test_emails)).all()]
    removed_records = 0
    if user_ids:
        removed_records = db.query(DisasterRecord).filter(
            DisasterRecord.created_by.in_(user_ids)).delete(synchronize_session=False)
    removed_users = db.query(User).filter(User.email.in_(test_emails)).delete(synchronize_session=False)
    db.commit()
    print(f"  [INFO] removed {removed_records} test records and {removed_users} test users")
finally:
    db.close()

# ---------------------------------------------------------------------
print("\n" + "=" * 60)
print(f"GIS MAP TEST RESULTS: {PASS} passed, {FAIL} failed, {PASS + FAIL} total")
print("=" * 60)

sys.exit(1 if FAIL else 0)
