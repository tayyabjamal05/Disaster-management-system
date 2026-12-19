"""
DISASTER AI - Authentication Blueprint
======================================
Signup, login, logout and session introspection for the dashboard.

Security highlights
-------------------
* Passwords are hashed with Werkzeug's scrypt-based hashing (never stored plain).
* Sessions are server-side (Flask-Session) - the cookie only holds a signed id.
* Session cookies are HttpOnly + SameSite=Lax to mitigate XSS/CSRF.
* All failures return generic messages so account existence is not leaked on login.
"""

import re
from functools import wraps

from flask import Blueprint, jsonify, redirect, request, session
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from database import SessionLocal
from db_models import LoginLog, User

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
MIN_NAME_LENGTH = 2
MAX_NAME_LENGTH = 120


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------
def normalize_email(value: str) -> str:
    return (value or "").strip().lower()


def current_user():
    """Return the logged-in User instance, or None if not authenticated."""
    user_id = session.get("user_id")
    if not user_id:
        return None

    db = SessionLocal()
    try:
        return db.get(User, user_id)
    finally:
        db.close()


def login_required(view):
    """Protect JSON API views: return 401 for unauthenticated callers."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"error": "Authentication required", "code": "unauthenticated"}), 401
        return view(*args, **kwargs)

    return wrapper


def page_login_required(view):
    """Protect HTML pages: redirect browsers to the login page when signed out."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return redirect("/login")
        return view(*args, **kwargs)

    return wrapper


def admin_required(view):
    """Protect admin-only JSON views: 401 when signed out, 403 for non-admins."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            return jsonify({"error": "Authentication required", "code": "unauthenticated"}), 401
        if not user.is_admin:
            return jsonify({"error": "Administrator privileges required", "code": "forbidden"}), 403
        return view(*args, **kwargs)

    return wrapper


def record_login_attempt(db, user, email: str, status: str):
    """Persist one authentication attempt (``success`` or ``failed``).

    The entry is linked to ``user`` when the account is known (successful login
    or a wrong-password attempt on an existing account); ``user`` is ``None``
    for an unknown email. Logging never breaks the login flow - any failure
    while writing the audit row is swallowed.
    """
    try:
        db.add(LoginLog(
            user_id=user.id if user else None,
            email=(email or "")[:255],
            status=status,
            ip_address=(request.remote_addr or "")[:64] or None,
            user_agent=(request.headers.get("User-Agent") or "")[:512] or None,
        ))
        db.commit()
    except Exception:  # pragma: no cover - auditing must not block authentication
        db.rollback()


def validate_credentials(payload: dict, require_name: bool):
    """Validate and normalize signup/login payloads. Returns (data, error_response)."""
    email = normalize_email(payload.get("email"))
    password = payload.get("password") or ""
    full_name = (payload.get("full_name") or "").strip()

    if require_name:
        if len(full_name) < MIN_NAME_LENGTH or len(full_name) > MAX_NAME_LENGTH:
            return None, (jsonify({
                "error": f"Full name must be between {MIN_NAME_LENGTH} and {MAX_NAME_LENGTH} characters",
                "code": "invalid_name",
            }), 400)

    if not email or not EMAIL_RE.match(email):
        return None, (jsonify({"error": "A valid email address is required", "code": "invalid_email"}), 400)

    if len(password) < MIN_PASSWORD_LENGTH:
        return None, (jsonify({
            "error": f"Password must be at least {MIN_PASSWORD_LENGTH} characters long",
            "code": "weak_password",
        }), 400)

    return {"email": email, "password": password, "full_name": full_name}, None


# ---------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------
@auth_bp.route("/signup", methods=["POST"])
def signup():
    """Create a new account and start a session."""
    payload = request.get_json(silent=True) or {}
    data, error = validate_credentials(payload, require_name=True)
    if error:
        return error

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == data["email"]).first()
        if existing:
            return jsonify({"error": "An account with that email already exists", "code": "email_taken"}), 409

        user = User(
            full_name=data["full_name"],
            email=data["email"],
            password_hash=generate_password_hash(data["password"]),
            role="user",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_payload = user.to_dict()
    except IntegrityError:
        db.rollback()
        return jsonify({"error": "An account with that email already exists", "code": "email_taken"}), 409
    except Exception as exc:  # pragma: no cover - defensive
        db.rollback()
        return jsonify({"error": "Could not create account", "details": str(exc)}), 500
    finally:
        db.close()

    # Log the new user in
    session.clear()
    session["user_id"] = user_payload["id"]
    session["email"] = user_payload["email"]

    return jsonify({"message": "Account created successfully", "user": user_payload}), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    """Authenticate an existing user and start a session."""
    payload = request.get_json(silent=True) or {}
    data, error = validate_credentials(payload, require_name=False)
    if error:
        return error

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == data["email"]).first()
        authenticated = bool(user and check_password_hash(user.password_hash, data["password"]))

        # Audit every attempt (successful and failed) in the login_logs table.
        record_login_attempt(db, user, data["email"], "success" if authenticated else "failed")

        if not authenticated:
            return jsonify({"error": "Invalid email or password", "code": "invalid_credentials"}), 401
        user_payload = user.to_dict()
    finally:
        db.close()

    session.clear()
    session["user_id"] = user_payload["id"]
    session["email"] = user_payload["email"]

    return jsonify({"message": "Signed in successfully", "user": user_payload}), 200


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Destroy the current session."""
    session.clear()
    return jsonify({"message": "Signed out successfully"}), 200


@auth_bp.route("/me", methods=["GET"])
def me():
    """Return the currently authenticated user (401 when signed out)."""
    user = current_user()
    if not user:
        return jsonify({"authenticated": False, "user": None, "code": "unauthenticated"}), 401
    return jsonify({"authenticated": True, "user": user.to_dict()}), 200


@auth_bp.route("/login-history", methods=["GET"])
@admin_required
def login_history():
    """Return recent authentication attempts from ``login_logs`` (admin only)."""
    try:
        limit = int(request.args.get("limit", 100))
    except (TypeError, ValueError):
        limit = 100
    limit = max(1, min(limit, 500))

    db = SessionLocal()
    try:
        logs = (
            db.query(LoginLog)
            .order_by(LoginLog.created_at.desc(), LoginLog.id.desc())
            .limit(limit)
            .all()
        )
        entries = [log.to_dict() for log in logs]
    finally:
        db.close()

    return jsonify({"logs": entries, "count": len(entries)}), 200
