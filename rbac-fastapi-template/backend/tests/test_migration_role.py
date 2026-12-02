"""The role migration backfills correctly on a populated database and reverses.

Runs the real Alembic migrations against a throwaway database so the app's
own DB is never touched.
"""

import os
import subprocess
import sys
import uuid
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.core.db import engine as app_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
BEFORE_ROLES = "fe56fa70289e"  # last revision without User.role
ROLE_REVISION = "7e8c7613fa7e"  # adds User.role + backfill


@pytest.fixture
def scratch_db() -> Generator[tuple[Engine, str]]:
    name = f"rbac_migration_{uuid.uuid4().hex[:8]}"
    admin = app_engine.url.set(database="postgres")
    admin_engine = create_engine(admin, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    except Exception as e:  # no CREATE DATABASE privilege
        admin_engine.dispose()
        if os.environ.get("CI"):  # never let CI go green without this test
            pytest.fail(f"cannot create a scratch database: {e}")
        pytest.skip(f"cannot create a scratch database: {e}")
    scratch_url = app_engine.url.set(database=name)
    engine = create_engine(scratch_url)
    try:
        yield engine, scratch_url.render_as_string(hide_password=False)
    finally:
        engine.dispose()
        with admin_engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_engine.dispose()


def alembic(url: str, *args: str) -> None:
    env = {**os.environ, "DATABASE_URL": url, "PYTHONPATH": str(BACKEND_DIR)}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def roles(engine: Engine) -> dict[str, str]:
    with engine.connect() as conn:
        rows = conn.execute(text('SELECT email, role::text FROM "user"')).all()
    return {row[0]: row[1] for row in rows}


def test_role_backfill_and_downgrade_on_populated_db(
    scratch_db: tuple[Engine, str],
) -> None:
    engine, url = scratch_db
    alembic(url, "upgrade", BEFORE_ROLES)

    # Users created under the old schema, including an *inactive* superuser:
    # the backfill must depend on is_superuser only.
    with engine.begin() as conn:
        conn.execute(
            text(
                'INSERT INTO "user" (id, email, hashed_password, is_active, '
                "is_superuser) VALUES "
                "(gen_random_uuid(), 'super@x.com', 'h', true, true), "
                "(gen_random_uuid(), 'inactive-super@x.com', 'h', false, true), "
                "(gen_random_uuid(), 'member@x.com', 'h', true, false), "
                "(gen_random_uuid(), 'inactive-member@x.com', 'h', false, false)"
            )
        )

    alembic(url, "upgrade", ROLE_REVISION)
    expected = {
        "super@x.com": "admin",
        "inactive-super@x.com": "admin",
        "member@x.com": "member",
        "inactive-member@x.com": "member",
    }
    assert roles(engine) == expected
    assert "manager" not in roles(engine).values()  # nobody auto-promoted

    # Later revisions (the is_superuser/role CHECK) must accept the backfilled data.
    alembic(url, "upgrade", "head")
    assert roles(engine) == expected

    # Downgrade removes the column and the enum type but keeps every user.
    alembic(url, "downgrade", BEFORE_ROLES)
    with engine.connect() as conn:
        has_role = conn.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = 'user' AND column_name = 'role'"
            )
        ).scalar_one()
        has_enum = conn.execute(
            text("SELECT count(*) FROM pg_type WHERE typname = 'userrole'")
        ).scalar_one()
        users = conn.execute(text('SELECT count(*) FROM "user"')).scalar_one()
    assert (has_role, has_enum, users) == (0, 0, 4)

    # And it can be applied again afterwards.
    alembic(url, "upgrade", "head")
    assert roles(engine) == expected


def test_superuser_role_consistency_is_enforced_for_legacy_writers(
    scratch_db: tuple[Engine, str],
) -> None:
    """After the migrations, writers that only know `is_superuser` (old app
    versions during a rolling deploy / after a rollback) cannot create drift,
    and a row that disagrees is rejected by the CHECK constraint."""
    engine, url = scratch_db
    alembic(url, "upgrade", "head")

    with engine.begin() as conn:
        conn.execute(
            text(
                'INSERT INTO "user" (id, email, hashed_password, is_active, '
                "is_superuser) VALUES "
                "(gen_random_uuid(), 'legacy-admin@x.com', 'h', true, true), "
                "(gen_random_uuid(), 'legacy-member@x.com', 'h', true, false)"
            )
        )
    assert roles(engine) == {
        "legacy-admin@x.com": "admin",
        "legacy-member@x.com": "member",
    }

    with engine.begin() as conn:  # legacy toggles of the flag move the role
        conn.execute(
            text('UPDATE "user" SET is_superuser = true WHERE email = :e'),
            {"e": "legacy-member@x.com"},
        )
        conn.execute(
            text('UPDATE "user" SET is_superuser = false WHERE email = :e'),
            {"e": "legacy-admin@x.com"},
        )
    assert roles(engine) == {
        "legacy-admin@x.com": "member",
        "legacy-member@x.com": "admin",
    }

    with engine.begin() as conn:  # new code sets the role; the flag follows
        conn.execute(
            text("UPDATE \"user\" SET role = 'manager' WHERE email = :e"),
            {"e": "legacy-member@x.com"},
        )
        flag = conn.execute(
            text('SELECT is_superuser FROM "user" WHERE email = :e'),
            {"e": "legacy-member@x.com"},
        ).scalar_one()
    assert flag is False

    # With the trigger disabled the CHECK constraint is the last line of defence.
    with pytest.raises(IntegrityError, match="ck_user_superuser_matches_role"):
        with engine.begin() as conn:
            conn.execute(text('ALTER TABLE "user" DISABLE TRIGGER USER'))
            conn.execute(
                text("UPDATE \"user\" SET is_superuser = true WHERE role = 'member'")
            )
