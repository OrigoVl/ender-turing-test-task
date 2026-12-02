import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from app.core.config import settings
from app.core.permissions import Role
from app.models import User
from app.seed_demo import DEMO_USERS, seed
from tests.utils.user import user_authentication_headers


def test_seed_creates_one_user_per_role_and_is_idempotent(
    client: TestClient, db: Session
) -> None:
    first = seed(db)
    second = seed(db)

    assert first == second
    assert {role for _, role in first} == set(Role)

    emails = [email for email, _, _ in DEMO_USERS]
    rows = db.exec(select(User).where(col(User.email).in_(emails))).all()
    assert sorted(u.email for u in rows) == sorted(emails)  # no duplicates
    assert {u.email: u.role for u in rows} == {e: r for e, _, r in DEMO_USERS}

    # the documented login works
    headers = user_authentication_headers(
        client=client,
        email="manager@example.com",
        password=settings.FIRST_SUPERUSER_PASSWORD,
    )
    me = client.get(f"{settings.API_V1_STR}/users/me", headers=headers).json()
    assert me["role"] == "manager"


def test_seed_refuses_outside_development(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "FASTAPI_ENV", None)
    with pytest.raises(SystemExit):
        seed(db)


def test_seed_leaves_existing_users_alone_unless_reset(db: Session) -> None:
    seed(db)
    user = db.exec(select(User).where(User.email == "member@example.com")).one()
    user.full_name = "Edited by a human"
    db.add(user)
    db.commit()

    seed(db)
    db.refresh(user)
    assert user.full_name == "Edited by a human"

    seed(db, reset=True)
    db.refresh(user)
    assert user.full_name == "Demo Member"
