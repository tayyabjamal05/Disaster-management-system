"""
DISASTER AI - Admin Role Bootstrap
==================================
Promotes an existing account to the 'admin' role (or revokes it) without
touching the authentication tables. Admin users may manage every disaster
record, while normal users only manage their own.

Usage
-----
    python make_admin.py --list                  # show all accounts and roles
    python make_admin.py user@example.com        # promote to admin
    python make_admin.py user@example.com --revoke   # back to a normal user
"""

import sys

from database import SessionLocal, init_db
from db_models import User


def _list_users(db):
    users = db.query(User).order_by(User.id).all()
    if not users:
        print("[Info] No accounts exist yet. Sign up through the login page first.")
        return
    print(f"{'ID':<5}{'ROLE':<10}EMAIL")
    print("-" * 60)
    for user in users:
        print(f"{user.id:<5}{user.role:<10}{user.email}")


def main(argv):
    init_db()

    db = SessionLocal()
    try:
        if not argv or argv[0] in ("-l", "--list"):
            _list_users(db)
            return 0

        email = argv[0].strip().lower()
        revoke = "--revoke" in argv

        user = db.query(User).filter(User.email == email).first()
        if not user:
            print(f"[Error] No account found for '{email}'")
            return 1

        new_role = "user" if revoke else "admin"
        if user.role == new_role:
            print(f"[Info] '{email}' already has role '{new_role}'")
            return 0

        user.role = new_role
        db.commit()
        print(f"[OK] '{email}' role changed to '{new_role}'")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
