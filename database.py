"""
DISASTER AI - Database Layer
============================
Central SQLAlchemy setup. Works out-of-the-box with SQLite and switches to
PostgreSQL by changing a single environment variable (DATABASE_URL).

------------------------------------------------------------------
DATABASE INITIALIZATION
------------------------------------------------------------------
1. Configure the connection string in ".env" (see ".env.example"):

       SQLite (default, no setup required):
           DATABASE_URL=sqlite:///disaster_ai.db

       PostgreSQL:
           DATABASE_URL=postgresql+psycopg2://USER:PASSWORD@localhost:5432/disaster_ai

2. Create the database (PostgreSQL only - SQLite is created automatically):

       psql -U postgres -c "CREATE DATABASE disaster_ai;"

3. Create the tables (safe to re-run at any time):

       python database.py

   Tables are also created automatically when the Flask server starts.
------------------------------------------------------------------
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

BASE_DIR = Path(__file__).resolve().parent

# Load environment variables from .env (if present)
load_dotenv(BASE_DIR / ".env")

# Default to a local SQLite file so the project runs with zero configuration
_SQLITE_DEFAULT = f"sqlite:///{(BASE_DIR / 'disaster_ai.db').as_posix()}"
DATABASE_URL = (os.environ.get("DATABASE_URL") or "").strip() or _SQLITE_DEFAULT

# Engine options: SQLite needs check_same_thread disabled for Flask's dev server
_engine_kwargs = {"future": True, "pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    _engine_kwargs["connect_args"] = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, **_engine_kwargs)

# SQLite disables foreign-key enforcement per connection by default, which
# means the declared foreign keys (e.g. disaster_records.created_by ->
# users.id ON DELETE SET NULL) would be inert. Enable enforcement on every
# SQLite connection so the schema constraints are actually honoured. This is a
# no-op for PostgreSQL (which enforces FKs natively) and for the existing data
# (verified: 0 orphan rows), so it is safe and backward-compatible.
if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):  # noqa: ARG001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

# Session factory used across the application
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)

# Declarative base shared by all ORM models
Base = declarative_base()


def get_db():
    """Yield a database session and guarantee it is closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create all tables defined by the ORM models. Safe to call repeatedly."""
    import db_models  # noqa: F401  (registers models on Base.metadata)

    Base.metadata.create_all(bind=engine)
    return engine


if __name__ == "__main__":
    # Re-import through the canonical module name so that models registered by
    # "db_models" (which do ``from database import Base``) attach to the SAME
    # Base object. Without this, running ``python database.py`` creates a
    # duplicate ``__main__`` copy of this module and the metadata looks empty.
    from database import Base as _Base, engine as _engine, init_db as _init_db
    import db_models  # noqa: F401  (registers the ORM models)

    _init_db()
    print("=" * 60)
    print("[Database] Initialized successfully")
    print(f"[Database] URL    : {DATABASE_URL}")
    print(f"[Database] Tables : {', '.join(sorted(_Base.metadata.tables.keys()))}")
    print("=" * 60)
