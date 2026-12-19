"""
DISASTER AI - Safe Demo Data Seeder
===================================
Prepares the live SQLAlchemy database for the university final lab demo.

Guarantees (SAFE / NON-DESTRUCTIVE)
-----------------------------------
* Uses the existing SQLAlchemy database and models only.
* NEVER deletes existing users or disaster records.
* NEVER overwrites an existing account's password, name or role
  (unless you explicitly pass --promote-existing-admin).
* NEVER inserts duplicate SAMPLE records (matched by title).
* NEVER hardcodes passwords - they are entered at runtime.
* Reuses the existing Werkzeug password hashing used by /api/auth.

What it does
------------
1. Creates a clean demo *user* account (runtime email + password).
2. Creates a demo *admin* account (runtime email + password, role='admin'),
   reusing the same role system as make_admin.py.
3. Inserts 17 clearly labelled "SAMPLE:" disaster records covering all five
   categories, all four severities, valid coordinates and varied statuses,
   owned by the demo user.
4. Verifies the data against the real database AND the live map API.

Usage
-----
    python seed_demo_data.py                                  # fully interactive
    python seed_demo_data.py --demo-email a@x.com --admin-email b@x.com
    python seed_demo_data.py --verify-only
    python seed_demo_data.py --skip-users --verify-only

Any credential not supplied as a flag is asked for at runtime. Passwords are
read with getpass (never echoed, never stored in this file).
"""

import argparse
import getpass
import sys
from datetime import date

from werkzeug.security import generate_password_hash

from database import SessionLocal, init_db
from db_models import (
    DISASTER_TYPES,
    SEVERITY_LEVELS,
    STATUS_OPTIONS,
    DisasterRecord,
    User,
)

SAMPLE_PREFIX = "SAMPLE: "
MIN_PASSWORD_LENGTH = 8


# ---------------------------------------------------------------------
# Curated, geographically valid demo dataset (17 records)
# ---------------------------------------------------------------------
SAMPLE_RECORDS = [
    # --- Earthquakes ---
    dict(disaster_type="earthquake", title="M6.1 Offshore Earthquake - Makran Coast",
         description="Shallow offshore rupture recorded along the Makran subduction zone. Coastal "
                     "communities reported strong shaking; structural damage to older masonry buildings.",
         location="Makran Coast, Balochistan, Pakistan", latitude=25.28, longitude=63.45,
         severity="High", event_date=date(2024, 11, 3), affected_people=4200, status="Active"),
    dict(disaster_type="earthquake", title="Aftershock Cluster - Muzaffarabad Valley",
         description="Sequence of moderate aftershocks following the main event. Monitoring stations "
                     "recorded continuous micro-seismicity across the valley.",
         location="Muzaffarabad, Azad Kashmir", latitude=34.37, longitude=73.47,
         severity="Moderate", event_date=date(2024, 11, 5), affected_people=800, status="Monitoring"),
    dict(disaster_type="earthquake", title="Deep-Focus Tremor - Hindu Kush",
         description="Deep-focus seismic event with limited surface impact. No casualties reported; "
                     "tremors felt across northern districts.",
         location="Hindu Kush, Afghanistan", latitude=36.30, longitude=70.90,
         severity="Low", event_date=date(2024, 10, 12), affected_people=150, status="Resolved"),

    # --- Landslides ---
    dict(disaster_type="landslide", title="Hillside Collapse - Murree Expressway",
         description="Torrential rainfall triggered a large hillside collapse that buried a section of "
                     "the expressway. Emergency crews cleared the route over several days.",
         location="Murree, Punjab, Pakistan", latitude=33.90, longitude=73.39,
         severity="Critical", event_date=date(2024, 7, 28), affected_people=2600, status="Active"),
    dict(disaster_type="landslide", title="Debris Flow - Hunza Valley",
         description="Saturated slopes released a debris flow across the valley road, isolating several "
                     "villages. Slope stability remains under continuous monitoring.",
         location="Hunza Valley, Gilgit-Baltistan", latitude=36.32, longitude=74.65,
         severity="High", event_date=date(2024, 8, 9), affected_people=1100, status="Monitoring"),
    dict(disaster_type="landslide", title="Slope Failure - Nilgiri Range",
         description="Localised slope failure on a steep cut section after sustained monsoon rainfall. "
                     "Road traffic restored after stabilisation works.",
         location="Nilgiri Range, Tamil Nadu, India", latitude=11.40, longitude=76.70,
         severity="Moderate", event_date=date(2024, 9, 18), affected_people=300, status="Resolved"),

    # --- Heatwaves ---
    dict(disaster_type="heatwave", title="Severe Heatwave - Jacobabad",
         description="Extreme daytime temperatures exceeded 50C for consecutive days. Heat-stress "
                     "emergencies surged; cooling centres opened across the district.",
         location="Jacobabad, Sindh, Pakistan", latitude=28.28, longitude=68.44,
         severity="Critical", event_date=date(2024, 5, 22), affected_people=5200, status="Active"),
    dict(disaster_type="heatwave", title="Prolonged Heat Spell - Delhi NCR",
         description="Multi-day heat spell with persistent night-time warmth. Utility demand spiked and "
                     "public heat advisories were issued.",
         location="Delhi NCR, India", latitude=28.61, longitude=77.21,
         severity="High", event_date=date(2024, 6, 1), affected_people=6800, status="Monitoring"),
    dict(disaster_type="heatwave", title="Coastal Heat Advisory - Karachi",
         description="Elevated coastal temperatures with high humidity raised the apparent heat index. "
                     "Advisory lifted as sea breezes returned.",
         location="Karachi, Sindh, Pakistan", latitude=24.86, longitude=67.01,
         severity="Moderate", event_date=date(2024, 5, 30), affected_people=2100, status="Resolved"),

    # --- Droughts ---
    dict(disaster_type="drought", title="Severe Drought - Tharparkar",
         description="Failure of consecutive monsoon seasons left reservoirs critically low. Livestock "
                     "losses and water rationing reported across the desert district.",
         location="Tharparkar, Sindh, Pakistan", latitude=24.75, longitude=69.80,
         severity="Critical", event_date=date(2024, 4, 10), affected_people=3400, status="Active"),
    dict(disaster_type="drought", title="Soil Moisture Deficit - Cholistan",
         description="Persistent soil-moisture deficit reduced rangeland productivity. Pastoral "
                     "communities migrated in search of grazing and water.",
         location="Cholistan, Punjab, Pakistan", latitude=28.30, longitude=71.60,
         severity="High", event_date=date(2024, 3, 25), affected_people=1900, status="Monitoring"),
    dict(disaster_type="drought", title="Meteorological Drought - Balochistan Plateau",
         description="Below-normal seasonal rainfall classified the plateau under meteorological "
                     "drought. Conditions eased after late-season precipitation.",
         location="Balochistan Plateau, Pakistan", latitude=29.00, longitude=66.00,
         severity="Moderate", event_date=date(2024, 2, 14), affected_people=700, status="Resolved"),
    dict(disaster_type="drought", title="Agricultural Drought - Jaisalmer",
         description="Delayed sowing rains and depleted soil moisture stressed rain-fed cropland. "
                     "Archived after seasonal recovery.",
         location="Jaisalmer, Rajasthan, India", latitude=26.91, longitude=70.92,
         severity="Low", event_date=date(2024, 1, 30), affected_people=250, status="Archived"),

    # --- Floods ---
    dict(disaster_type="flood", title="Riverine Flood - Indus at Sukkur",
         description="Monsoon runoff pushed the Indus to a record level at Sukkur barrage. Large-scale "
                     "evacuations and embankment reinforcement carried out.",
         location="Sukkur, Sindh, Pakistan", latitude=27.70, longitude=68.86,
         severity="Critical", event_date=date(2024, 8, 20), affected_people=12500, status="Active"),
    dict(disaster_type="flood", title="Urban Flash Flood - Lahore",
         description="Intense cloudburst overwhelmed the urban drainage network. Low-lying districts were "
                     "inundated; pumping operations are ongoing.",
         location="Lahore, Punjab, Pakistan", latitude=31.52, longitude=74.35,
         severity="High", event_date=date(2024, 7, 15), affected_people=4600, status="Monitoring"),
    dict(disaster_type="flood", title="Coastal Storm Surge - Thatta",
         description="Cyclonic storm surge inundated coastal settlements and farmland. Waters receded and "
                     "rehabilitation completed.",
         location="Thatta, Sindh, Pakistan", latitude=24.75, longitude=68.10,
         severity="Moderate", event_date=date(2024, 6, 11), affected_people=1800, status="Resolved"),
    dict(disaster_type="flood", title="Seasonal Flood - Sylhet Lowlands",
         description="Seasonal monsoon flooding of low-lying wetland areas. No significant casualties "
                     "reported; conditions returned to normal.",
         location="Sylhet, Bangladesh", latitude=24.90, longitude=91.87,
         severity="Low", event_date=date(2024, 9, 5), affected_people=900, status="Resolved"),
]


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------
def _resolve(label, provided, secret=False, default=None, required=True):
    """Return `provided` if given, otherwise prompt for it at runtime."""
    if provided:
        return provided
    if not sys.stdin or not sys.stdin.isatty():
        if required and default is None:
            print(f"[Error] No value for '{label}' and no interactive terminal available.")
            sys.exit(2)
        return default
    suffix = f" [{default}]" if default else ""
    while True:
        if secret:
            value = getpass.getpass(f"{label}{suffix}: ")
        else:
            value = input(f"{label}{suffix}: ").strip()
        value = value or default
        if value or not required:
            return value
        print(f"  '{label}' is required. Please enter a value.")


def _ensure_password(email, password):
    if len(password or "") < MIN_PASSWORD_LENGTH:
        print(f"[Error] Password for '{email}' must be at least {MIN_PASSWORD_LENGTH} characters.")
        sys.exit(2)
    return password


def upsert_user(db, email, full_name, password, role):
    """Create the account if missing. Never modifies an existing account.

    Returns (user, status) where status is 'created' or 'existed'.
    """
    email = (email or "").strip().lower()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        return existing, "existed"

    user = User(
        full_name=(full_name or "").strip() or email.split("@")[0],
        email=email,
        password_hash=generate_password_hash(_ensure_password(email, password)),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user, "created"


def seed_records(db, owner):
    """Insert only the SAMPLE records whose titles are not already present."""
    existing_titles = {
        title for (title,) in
        db.query(DisasterRecord.title).filter(DisasterRecord.title.like(f"{SAMPLE_PREFIX}%")).all()
    }
    inserted = 0
    skipped = 0
    for spec in SAMPLE_RECORDS:
        title = SAMPLE_PREFIX + spec["title"]
        if title in existing_titles:
            skipped += 1
            continue
        db.add(DisasterRecord(
            disaster_type=spec["disaster_type"],
            title=title,
            description=spec["description"],
            location=spec["location"],
            latitude=spec["latitude"],
            longitude=spec["longitude"],
            severity=spec["severity"],
            event_date=spec["event_date"],
            affected_people=spec["affected_people"],
            status=spec["status"],
            created_by=owner.id,
        ))
        inserted += 1
    db.commit()
    return inserted, skipped


# ---------------------------------------------------------------------
# Verification (against the real DB + the live map API)
# ---------------------------------------------------------------------
def verify_demo_data(db, demo_email, demo_password, admin_email, admin_password, baseline_count):
    print("\n" + "=" * 64)
    print("DEMO DATA VERIFICATION")
    print("=" * 64)

    samples = db.query(DisasterRecord).filter(DisasterRecord.title.like(f"{SAMPLE_PREFIX}%")).all()
    total = db.query(DisasterRecord).count()
    print(f"  Total disaster records in DB ....... {total}")
    print(f"  SAMPLE records in DB ............... {len(samples)}")

    types_present = {r.disaster_type for r in samples}
    sev_present = {r.severity for r in samples}
    status_present = {r.status for r in samples}
    invalid_coords = [r.id for r in samples if not (
        r.latitude is not None and r.longitude is not None
        and -90 <= r.latitude <= 90 and -180 <= r.longitude <= 180)]
    missing_owner = [r.id for r in samples if not r.created_by]

    print(f"  Categories present ................. {', '.join(sorted(types_present))}")
    print(f"  All five categories covered ........ {'YES' if set(DISASTER_TYPES).issubset(types_present) else 'NO'}")
    print(f"  Severities present ................. {', '.join(sorted(sev_present, key=SEVERITY_LEVELS.index))}")
    print(f"  All four severities covered ........ {'YES' if set(SEVERITY_LEVELS).issubset(sev_present) else 'NO'}")
    print(f"  Statuses present ................... {', '.join(sorted(status_present))}")
    print(f"  Records with invalid coordinates ... {len(invalid_coords)}")
    print(f"  Records missing created_by ......... {len(missing_owner)}")
    unchecked_statuses = [s for s in ("Active", "Monitoring", "Resolved") if s not in status_present]
    print(f"  Active/Monitoring/Resolved covered . {'YES' if not unchecked_statuses else 'NO ' + str(unchecked_statuses)}")

    # Existing (non-sample) records must be untouched.
    non_sample_now = total - len(samples)
    print(f"  Pre-existing records preserved ..... "
          f"{'YES' if non_sample_now >= baseline_count else 'CHECK'} "
          f"(before={baseline_count}, now={non_sample_now})")

    # --- Live API / map feed checks ---
    api_ok = False
    try:
        import server
        if demo_email and demo_password:
            client = server.app.test_client()
            r = client.post("/api/auth/login", json={"email": demo_email, "password": demo_password})
            if r.status_code == 200:
                feed = (client.get("/api/disasters").get_json() or {}).get("records") or []
                feed_samples = [x for x in feed if str(x.get("title", "")).startswith(SAMPLE_PREFIX)]
                with_coords = [x for x in feed_samples if x.get("latitude") is not None and x.get("longitude") is not None]
                print(f"  Map API /api/disasters (user) ...... {len(feed)} records, {len(feed_samples)} SAMPLE, "
                      f"{len(with_coords)} with coordinates")
                api_ok = len(with_coords) == len(feed_samples) and len(feed_samples) > 0
            else:
                print(f"  Map API login failed ............... HTTP {r.status_code}")

        if admin_email and admin_password:
            admin_client = server.app.test_client()
            r = admin_client.post("/api/auth/login", json={"email": admin_email, "password": admin_password})
            if r.status_code == 200:
                me = (admin_client.get("/api/auth/me").get_json() or {}).get("user", {})
                feed = (admin_client.get("/api/disasters").get_json() or {}).get("records") or []
                owners = {x.get("created_by") for x in feed}
                print(f"  Admin login ........................ OK (is_admin={me.get('is_admin')})")
                print(f"  Admin sees all records ............. {len(feed)} across {len(owners)} owner(s)")
            else:
                print(f"  Admin login failed ................. HTTP {r.status_code}")
    except Exception as exc:  # pragma: no cover - defensive
        print(f"  [Warn] Live API verification skipped: {exc}")

    checks = [
        ("At least 15 SAMPLE records exist", len(samples) >= 15),
        ("All five disaster categories present", set(DISASTER_TYPES).issubset(types_present)),
        ("All four severity levels present", set(SEVERITY_LEVELS).issubset(sev_present)),
        ("No invalid coordinates", len(invalid_coords) == 0),
        ("Every SAMPLE record has an owner", len(missing_owner) == 0),
        ("Map API returns mappable SAMPLE records", api_ok),
    ]
    print("-" * 64)
    passed = sum(1 for _, ok in checks if ok)
    for label, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    print("-" * 64)
    print(f"  VERIFICATION: {passed}/{len(checks)} checks passed")
    return passed == len(checks)


# ---------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------
def main(argv=None):
    parser = argparse.ArgumentParser(description="Safe DISASTER AI demo data seeder")
    parser.add_argument("--demo-email")
    parser.add_argument("--demo-password")
    parser.add_argument("--demo-name")
    parser.add_argument("--admin-email")
    parser.add_argument("--admin-password")
    parser.add_argument("--admin-name")
    parser.add_argument("--skip-users", action="store_true",
                        help="Do not create/ask for demo accounts (records only)")
    parser.add_argument("--promote-existing-admin", action="store_true",
                        help="If the admin email exists as a normal user, promote it (opt-in)")
    parser.add_argument("--verify-only", action="store_true",
                        help="Skip seeding; only run verification")
    args = parser.parse_args(argv)

    init_db()
    db = SessionLocal()
    try:
        baseline_count = db.query(DisasterRecord).count()

        demo_email = demo_password = admin_email = admin_password = None

        if not args.skip_users:
            print("=" * 64)
            print("DEMO ACCOUNT SETUP (passwords are entered at runtime)")
            print("=" * 64)

            demo_email = _resolve("Demo user email", args.demo_email)
            demo_password = _define_password("Demo user password", args.demo_password)
            demo_name = _resolve("Demo user full name", args.demo_name, default="Demo Analyst")

            admin_email = _resolve("Demo admin email", args.admin_email)
            admin_password = _define_password("Demo admin password", args.admin_password)
            admin_name = _resolve("Demo admin full name", args.admin_name, default="Demo Administrator")

        if not args.verify_only:
            demo_user = None
            if not args.skip_users:
                demo_user, status = upsert_user(db, demo_email, demo_name, demo_password, "user")
                print(f"  [{'OK' if status == 'created' else 'Info'}] Demo user '{demo_user.email}' "
                      f"-> {status} (role={demo_user.role})")

                admin_user, status = upsert_user(db, admin_email, admin_name, admin_password, "admin")
                if status == "created":
                    print(f"  [OK] Demo admin '{admin_user.email}' -> created (role={admin_user.role})")
                else:
                    print(f"  [Info] Demo admin '{admin_user.email}' -> already existed (role={admin_user.role})")
                    if not admin_user.is_admin:
                        if args.promote_existing_admin:
                            from make_admin import main as make_admin_main
                            make_admin_main([admin_user.email])
                        else:
                            print(f"         NOTE: existing account is not an admin. Promote it with:")
                            print(f"               python make_admin.py {admin_user.email}")
            else:
                # Records still need an owner: reuse the first existing user.
                demo_user = db.query(User).order_by(User.id).first()
                if demo_user is None:
                    print("[Error] --skip-users given but no user exists to own the records.")
                    return 1
                demo_email = demo_user.email
                print(f"  [Info] Using existing account '{demo_user.email}' as record owner.")

            print("\n" + "=" * 64)
            print("SEEDING SAMPLE DISASTER RECORDS")
            print("=" * 64)
            inserted, skipped = seed_records(db, demo_user)
            print(f"  Inserted {inserted} new SAMPLE record(s); skipped {skipped} already present.")
        else:
            # Verify-only still needs credentials when supplied/asked for API checks.
            if not args.skip_users and not demo_email:
                pass

        ok = verify_demo_data(db, demo_email, demo_password, admin_email, admin_password, baseline_count)
        print("\n" + ("[SUCCESS] Demo data is ready for the lab demonstration."
                       if ok else "[WARNING] Some verification checks failed - review the output above."))
        return 0 if ok else 1
    finally:
        db.close()


def _define_password(label, provided):
    """Prompt twice when interactive, to avoid typos; validate length."""
    if provided:
        return _ensure_password("(provided)", provided)
    if not sys.stdin or not sys.stdin.isatty():
        print(f"[Error] No value for '{label}' and no interactive terminal available.")
        sys.exit(2)
    while True:
        first = getpass.getpass(f"{label}: ")
        if len(first) < MIN_PASSWORD_LENGTH:
            print(f"  Password must be at least {MIN_PASSWORD_LENGTH} characters. Try again.")
            continue
        second = getpass.getpass(f"{label} (confirm): ")
        if first != second:
            print("  Passwords did not match. Try again.")
            continue
        return first


if __name__ == "__main__":
    sys.exit(main())
