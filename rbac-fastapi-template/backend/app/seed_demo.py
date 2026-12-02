"""Create demo users for the three roles, for reviewers. Development only.

    python -m app.seed_demo [--reset]

Idempotent: safe to run repeatedly. It ensures:
  - admin@example.com   (FIRST_SUPERUSER, role admin; its password is not touched)
  - manager@example.com (role manager)
  - member@example.com  (role member)

Existing manager/member users are left untouched unless --reset is given, which
restores their demo password, name, role and active flag.

manager/member get the password from DEMO_PASSWORD if set, otherwise
FIRST_SUPERUSER_PASSWORD, so all three demo logins share one password.
"""

import logging
import os
import sys

from sqlmodel import Session

from app import crud
from app.core.config import settings
from app.core.db import engine, init_db
from app.core.permissions import Role
from app.models import UserCreate, UserUpdate

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DEMO_USERS: list[tuple[str, str, Role]] = [
    ("manager@example.com", "Demo Manager", Role.manager),
    ("member@example.com", "Demo Member", Role.member),
]


def seed(session: Session, *, reset: bool = False) -> list[tuple[str, Role]]:
    if settings.FASTAPI_ENV != "development":
        raise SystemExit(
            "seed_demo creates users with a shared password and is for "
            "development only (set FASTAPI_ENV=development)."
        )
    password = os.environ.get("DEMO_PASSWORD") or settings.FIRST_SUPERUSER_PASSWORD

    init_db(session)  # makes sure FIRST_SUPERUSER exists as admin
    seeded: list[tuple[str, Role]] = [(settings.FIRST_SUPERUSER, Role.admin)]

    for email, full_name, role in DEMO_USERS:
        user = crud.get_user_by_email(session=session, email=email)
        if user is None:
            crud.create_user(
                session=session,
                user_create=UserCreate(
                    email=email,
                    password=password,
                    full_name=full_name,
                    role=role,
                    is_active=True,
                ),
            )
        elif not reset:
            logger.warning("%s already exists; left unchanged (use --reset)", email)
            seeded.append((email, user.role))
            continue
        else:
            crud.update_user(
                session=session,
                db_user=user,
                user_in=UserUpdate(
                    password=password, full_name=full_name, role=role, is_active=True
                ),
            )
        seeded.append((email, role))
    return seeded


def main() -> None:
    reset = "--reset" in sys.argv[1:]
    with Session(engine) as session:
        for email, role in seed(session, reset=reset):
            logger.info("demo user ready: %-24s role=%s", email, role.value)
    logger.info("manager/member password: DEMO_PASSWORD or FIRST_SUPERUSER_PASSWORD")


if __name__ == "__main__":
    main()
