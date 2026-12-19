"""
DISASTER AI - Disaster Records CRUD Blueprint
=============================================
Authenticated REST CRUD for disaster incident records stored in the relational
database (SQLAlchemy). Never uses JSON files or client-side storage.

Endpoints (all require an authenticated session)
-----------------------------------------------
POST   /api/disasters            create a record
GET    /api/disasters            list records (search / filter supported)
GET    /api/disasters/<id>       fetch a single record
PUT    /api/disasters/<id>       full update
PATCH  /api/disasters/<id>       partial update
DELETE /api/disasters/<id>       delete a record

Authorization model
-------------------
* Every request must belong to a signed-in user (the global API guard in
  server.py already rejects anonymous callers with 401).
* A record's owner is ALWAYS taken from the server-side session - the
  ``created_by`` value supplied by a client is ignored.
* Normal users may only read/modify their own records.
* Admins (``role == "admin"``) may read/modify every record.
"""

from datetime import date, datetime

from flask import Blueprint, jsonify, request, session
from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError

from database import SessionLocal
from db_models import (
    DISASTER_TYPES,
    SEVERITY_LEVELS,
    STATUS_OPTIONS,
    DisasterRecord,
    User,
)

disasters_bp = Blueprint("disasters", __name__, url_prefix="/api/disasters")

# ---------------------------------------------------------------------
# Validation limits
# ---------------------------------------------------------------------
MIN_TITLE_LENGTH = 3
MAX_TITLE_LENGTH = 200
MIN_LOCATION_LENGTH = 2
MAX_LOCATION_LENGTH = 255
MAX_DESCRIPTION_LENGTH = 5000
MAX_AFFECTED_PEOPLE = 2_000_000_000

LATITUDE_MIN, LATITUDE_MAX = -90.0, 90.0
LONGITUDE_MIN, LONGITUDE_MAX = -180.0, 180.0

DEFAULT_STATUS = "Active"

# Columns the API will ever persist (everything else is ignored, in particular
# any client-supplied created_by / id / created_at / updated_at)
REQUIRED_FIELDS = ("disaster_type", "title", "location", "latitude", "longitude", "severity")


# ---------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------
def _error(message, status, code=None, details=None):
    payload = {"error": message}
    if code:
        payload["code"] = code
    if details:
        payload["details"] = details
    return jsonify(payload), status


def _validation_error(details):
    return _error(
        "Validation failed",
        400,
        code="validation_error",
        details=details if isinstance(details, list) else [details],
    )


def _current_actor():
    """Return ``{"id", "is_admin"}`` for the signed-in user, else None."""
    user_id = session.get("user_id")
    if not user_id:
        return None

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if not user:
            return None
        return {"id": user.id, "is_admin": bool(user.is_admin)}
    finally:
        db.close()


def _require_actor():
    actor = _current_actor()
    if not actor:
        return None, _error("Authentication required", 401, code="unauthenticated")
    return actor, None


def _canonical(value, options):
    """Case-insensitively match ``value`` against a controlled vocabulary."""
    if value is None:
        return None
    text = str(value).strip()
    for option in options:
        if option.lower() == text.lower():
            return option
    return None


def _to_float(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str) and value.strip():
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None

    # Reject NaN / infinity
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _to_int(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            return int(text)
        except ValueError:
            try:
                number = float(text)
            except ValueError:
                return None
            return int(number) if number.is_integer() else None
    return None


def _to_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------------
# Payload validation
# ---------------------------------------------------------------------
def _validate_record(payload, partial=False, apply_defaults=False):
    """Validate/normalize an incoming payload.

    Returns ``(clean_data, errors)``. ``clean_data`` only ever contains
    allow-listed columns - client supplied ``created_by`` / ``id`` /
    timestamps are silently discarded (ownership comes from the session).
    """
    if not isinstance(payload, dict):
        return {}, ["Request body must be a JSON object"]

    errors = []
    clean = {}

    def has(field):
        return field in payload

    def blank(field):
        value = payload.get(field)
        return value is None or (isinstance(value, str) and value.strip() == "")

    # ---------------- required fields ----------------
    if not partial:
        for field in REQUIRED_FIELDS:
            if not has(field) or blank(field):
                errors.append(f"'{field}' is required")

    # ---------------- disaster_type ----------------
    if has("disaster_type") and not blank("disaster_type"):
        value = _canonical(payload["disaster_type"], DISASTER_TYPES)
        if value is None:
            errors.append("'disaster_type' must be one of: " + ", ".join(DISASTER_TYPES))
        else:
            clean["disaster_type"] = value

    # ---------------- title ----------------
    if has("title"):
        value = payload["title"]
        if blank("title"):
            errors.append("'title' must not be empty")
        elif not isinstance(value, str):
            errors.append("'title' must be a string")
        else:
            title = value.strip()
            if len(title) < MIN_TITLE_LENGTH or len(title) > MAX_TITLE_LENGTH:
                errors.append(
                    f"'title' must be between {MIN_TITLE_LENGTH} and {MAX_TITLE_LENGTH} characters"
                )
            else:
                clean["title"] = title

    # ---------------- description ----------------
    if has("description"):
        value = payload["description"]
        if value is None or (isinstance(value, str) and value.strip() == ""):
            clean["description"] = None
        elif not isinstance(value, str):
            errors.append("'description' must be a string")
        elif len(value) > MAX_DESCRIPTION_LENGTH:
            errors.append(f"'description' must not exceed {MAX_DESCRIPTION_LENGTH} characters")
        else:
            clean["description"] = value.strip()

    # ---------------- location ----------------
    if has("location"):
        value = payload["location"]
        if blank("location"):
            errors.append("'location' must not be empty")
        elif not isinstance(value, str):
            errors.append("'location' must be a string")
        else:
            location = value.strip()
            if len(location) < MIN_LOCATION_LENGTH or len(location) > MAX_LOCATION_LENGTH:
                errors.append(
                    f"'location' must be between {MIN_LOCATION_LENGTH} and {MAX_LOCATION_LENGTH} characters"
                )
            else:
                clean["location"] = location

    # ---------------- latitude / longitude ----------------
    if has("latitude") and not blank("latitude"):
        latitude = _to_float(payload["latitude"])
        if latitude is None or not (LATITUDE_MIN <= latitude <= LATITUDE_MAX):
            errors.append(f"'latitude' must be a number between {LATITUDE_MIN:g} and {LATITUDE_MAX:g}")
        else:
            clean["latitude"] = latitude

    if has("longitude") and not blank("longitude"):
        longitude = _to_float(payload["longitude"])
        if longitude is None or not (LONGITUDE_MIN <= longitude <= LONGITUDE_MAX):
            errors.append(
                f"'longitude' must be a number between {LONGITUDE_MIN:g} and {LONGITUDE_MAX:g}"
            )
        else:
            clean["longitude"] = longitude

    # ---------------- severity ----------------
    if has("severity") and not blank("severity"):
        value = _canonical(payload["severity"], SEVERITY_LEVELS)
        if value is None:
            errors.append("'severity' must be one of: " + ", ".join(SEVERITY_LEVELS))
        else:
            clean["severity"] = value

    # ---------------- status ----------------
    if has("status") and not blank("status"):
        value = _canonical(payload["status"], STATUS_OPTIONS)
        if value is None:
            errors.append("'status' must be one of: " + ", ".join(STATUS_OPTIONS))
        else:
            clean["status"] = value

    # ---------------- event_date ----------------
    if has("event_date"):
        value = payload["event_date"]
        if value is None or (isinstance(value, str) and value.strip() == ""):
            clean["event_date"] = None
        else:
            parsed = _to_date(value)
            if parsed is None:
                errors.append("'event_date' must be a valid date (YYYY-MM-DD)")
            else:
                clean["event_date"] = parsed

    # ---------------- affected_people ----------------
    if has("affected_people") and not blank("affected_people"):
        value = _to_int(payload["affected_people"])
        if value is None or value < 0:
            errors.append("'affected_people' must be a non-negative integer")
        elif value > MAX_AFFECTED_PEOPLE:
            errors.append(f"'affected_people' must not exceed {MAX_AFFECTED_PEOPLE}")
        else:
            clean["affected_people"] = value

    # ---------------- defaults (create only) ----------------
    if apply_defaults and not errors:
        clean.setdefault("description", None)
        clean.setdefault("event_date", None)
        clean.setdefault("affected_people", 0)
        clean.setdefault("status", DEFAULT_STATUS)

    return clean, errors


# ---------------------------------------------------------------------
# Record lookup + authorization
# ---------------------------------------------------------------------
def _load_record(db, record_id, actor):
    """Fetch a record and enforce ownership. Returns (record, error_response)."""
    record = db.get(DisasterRecord, record_id)
    if not record:
        return None, _error(f"Disaster record {record_id} not found", 404, code="not_found")
    if not actor["is_admin"] and record.created_by != actor["id"]:
        return None, _error(
            "You do not have permission to access this disaster record",
            403,
            code="forbidden",
        )
    return record, None


# ---------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------
@disasters_bp.route("", methods=["POST"])
def create_disaster():
    """Create a new disaster record owned by the signed-in user."""
    actor, error = _require_actor()
    if error:
        return error

    payload = request.get_json(silent=True)
    data, errors = _validate_record(payload, partial=False, apply_defaults=True)
    if errors:
        return _validation_error(errors)

    db = SessionLocal()
    try:
        # created_by comes from the session - never from the client payload.
        record = DisasterRecord(created_by=actor["id"], **data)
        db.add(record)
        db.commit()
        db.refresh(record)
        result = record.to_dict()
    except SQLAlchemyError as exc:
        db.rollback()
        return _error("Could not create disaster record", 500, details=str(exc))
    finally:
        db.close()

    return jsonify({"message": "Disaster record created successfully", "record": result}), 201


@disasters_bp.route("", methods=["GET"])
def list_disasters():
    """List disaster records (admins see all, users see their own)."""
    actor, error = _require_actor()
    if error:
        return error

    search = (request.args.get("search") or request.args.get("q") or "").strip()
    type_filter = (request.args.get("disaster_type") or "").strip()
    severity_filter = (request.args.get("severity") or "").strip()
    status_filter = (request.args.get("status") or "").strip()

    db = SessionLocal()
    try:
        query = db.query(DisasterRecord)

        if not actor["is_admin"]:
            query = query.filter(DisasterRecord.created_by == actor["id"])

        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(DisasterRecord.title.ilike(like), DisasterRecord.location.ilike(like))
            )

        if type_filter:
            value = _canonical(type_filter, DISASTER_TYPES)
            if value is None:
                return _validation_error(
                    "'disaster_type' filter must be one of: " + ", ".join(DISASTER_TYPES)
                )
            query = query.filter(DisasterRecord.disaster_type == value)

        if severity_filter:
            value = _canonical(severity_filter, SEVERITY_LEVELS)
            if value is None:
                return _validation_error(
                    "'severity' filter must be one of: " + ", ".join(SEVERITY_LEVELS)
                )
            query = query.filter(DisasterRecord.severity == value)

        if status_filter:
            value = _canonical(status_filter, STATUS_OPTIONS)
            if value is None:
                return _validation_error(
                    "'status' filter must be one of: " + ", ".join(STATUS_OPTIONS)
                )
            query = query.filter(DisasterRecord.status == value)

        records = query.order_by(DisasterRecord.created_at.desc(), DisasterRecord.id.desc()).all()
        items = [record.to_dict() for record in records]
    finally:
        db.close()

    return jsonify({"count": len(items), "records": items}), 200


@disasters_bp.route("/<int:record_id>", methods=["GET"])
def get_disaster(record_id):
    """Fetch a single disaster record."""
    actor, error = _require_actor()
    if error:
        return error

    db = SessionLocal()
    try:
        record, error = _load_record(db, record_id, actor)
        if error:
            return error
        result = record.to_dict()
    finally:
        db.close()

    return jsonify({"record": result}), 200


def _apply_update(record_id, partial):
    """Shared implementation for PUT (full) and PATCH (partial) updates."""
    actor, error = _require_actor()
    if error:
        return error

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _error("Request body must be a JSON object", 400, code="invalid_body")

    data, errors = _validate_record(payload, partial=partial)
    if errors:
        return _validation_error(errors)
    if not data:
        return _error("No valid fields were supplied for the update", 400, code="empty_update")

    db = SessionLocal()
    try:
        record, error = _load_record(db, record_id, actor)
        if error:
            return error

        for field, value in data.items():
            setattr(record, field, value)

        db.commit()
        db.refresh(record)
        result = record.to_dict()
    except SQLAlchemyError as exc:
        db.rollback()
        return _error("Could not update disaster record", 500, details=str(exc))
    finally:
        db.close()

    return jsonify({"message": "Disaster record updated successfully", "record": result}), 200


@disasters_bp.route("/<int:record_id>", methods=["PUT"])
def update_disaster(record_id):
    """Full update of a disaster record."""
    return _apply_update(record_id, partial=False)


@disasters_bp.route("/<int:record_id>", methods=["PATCH"])
def patch_disaster(record_id):
    """Partial update of a disaster record."""
    return _apply_update(record_id, partial=True)


@disasters_bp.route("/<int:record_id>", methods=["DELETE"])
def delete_disaster(record_id):
    """Delete a disaster record."""
    actor, error = _require_actor()
    if error:
        return error

    db = SessionLocal()
    try:
        record, error = _load_record(db, record_id, actor)
        if error:
            return error

        db.delete(record)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        return _error("Could not delete disaster record", 500, details=str(exc))
    finally:
        db.close()

    return jsonify({"message": "Disaster record deleted successfully", "id": record_id}), 200
