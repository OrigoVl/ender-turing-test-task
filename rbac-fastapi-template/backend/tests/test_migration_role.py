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
