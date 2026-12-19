"""
DISASTER AI - Relational ORM Models
===================================
Database models for the application:
  * User           - authentication / authorization (roles: user, admin)
  * DisasterRecord - CRUD-managed disaster incident records (owned by a User)
  * LoginLog       - audit trail of authentication attempts (success/failure)
"""

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import relationship

from database import Base

# Controlled vocabularies (kept in sync with routes/disasters.py validation)
DISASTER_TYPES = ("earthquake", "landslide", "heatwave", "drought", "flood")
SEVERITY_LEVELS = ("Low", "Moderate", "High", "Critical")
STATUS_OPTIONS = ("Active", "Monitoring", "Resolved", "Archived")


class User(Base):
    """Registered application user. Passwords are stored as secure hashes."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    full_name = Column(String(120), nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="user")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Records created by this user (created_by -> users.id)
    disaster_records = relationship("DisasterRecord", back_populates="creator")

    @property
    def is_admin(self):
        """True for users with the elevated 'admin' role."""
        return (self.role or "").strip().lower() == "admin"

    def to_dict(self):
        """Serializable representation (never exposes the password hash)."""
        return {
            "id": self.id,
            "full_name": self.full_name,
            "email": self.email,
            "role": self.role,
            "is_admin": self.is_admin,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self):
        return f"<User id={self.id} email={self.email!r} role={self.role!r}>"


class DisasterRecord(Base):
    """A single disaster incident record managed through the CRUD APIs."""

    __tablename__ = "disaster_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    disaster_type = Column(String(32), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    location = Column(String(255), nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    severity = Column(String(20), nullable=False, index=True)
    event_date = Column(Date, nullable=True)
    affected_people = Column(Integer, nullable=False, default=0)
    status = Column(String(30), nullable=False, default="Active")

    # Ownership - the authenticated user who created the record.
    created_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    creator = relationship("User", back_populates="disaster_records")

    __table_args__ = (
        CheckConstraint(
            "disaster_type IN ('earthquake','landslide','heatwave','drought','flood')",
            name="ck_disaster_type_valid",
        ),
        CheckConstraint(
            "severity IN ('Low','Moderate','High','Critical')",
            name="ck_severity_valid",
        ),
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_latitude_range"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_longitude_range"),
        CheckConstraint("affected_people >= 0", name="ck_affected_people_non_negative"),
    )

    def to_dict(self, include_creator=True):
        """Clean JSON representation of the record."""
        payload = {
            "id": self.id,
            "disaster_type": self.disaster_type,
            "title": self.title,
            "description": self.description,
            "location": self.location,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "severity": self.severity,
            "event_date": self.event_date.isoformat() if self.event_date else None,
            "affected_people": self.affected_people,
            "status": self.status,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_creator:
            payload["creator"] = (
                {"id": self.creator.id, "full_name": self.creator.full_name}
                if self.creator
                else None
            )
        return payload

    def __repr__(self):
        return f"<DisasterRecord id={self.id} type={self.disaster_type!r} title={self.title!r}>"


class LoginLog(Base):
    """Audit trail entry for a single authentication attempt.

    One row is written for every ``/api/auth/login`` call - both successful and
    failed. It is linked to the ``users`` table through ``user_id``:

      * successful login        -> user_id points at the matching user
      * failed password attempt -> user_id points at the (known) user
      * unknown email           -> user_id is NULL
      * user later deleted      -> user_id becomes NULL (ON DELETE SET NULL)
    """

    __tablename__ = "login_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    email = Column(String(255), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="success")
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(512), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User")

    __table_args__ = (
        CheckConstraint("status IN ('success','failed')", name="ck_login_status_valid"),
    )

    def to_dict(self):
        """Serializable representation (joins the user's name when available)."""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "email": self.email,
            "status": self.status,
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
            "user_name": self.user.full_name if self.user else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self):
        return f"<LoginLog id={self.id} email={self.email!r} status={self.status!r}>"
