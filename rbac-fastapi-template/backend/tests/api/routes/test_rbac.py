"""Security tests for role-based access control."""

from collections.abc import Callable, Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from app import crud
from app.core.config import settings
from app.core.permissions import Role
from app.models import User, UserCreate, UserUpdateMe
from tests.utils.user import create_user_with_role
from tests.utils.utils import random_email, random_lower_string

API = settings.API_V1_STR

# ---------------------------------------------------------------------------
# Permission matrix: role x action -> status code
# ---------------------------------------------------------------------------
# Each action builds (method, url, json) against a fresh `target` member.
ACTIONS: dict[str, Callable[[User], tuple[str, str, dict[str, Any] | None]]] = {
    "list_users": lambda t: ("GET", f"{API}/users/", None),
    "read_user": lambda t: ("GET", f"{API}/users/{t.id}", None),
    "create_user": lambda t: (
        "POST",
        f"{API}/users/",
        {"email": random_email(), "password": random_lower_string()},
    ),
    "update_user_role": lambda t: (
        "PATCH",
        f"{API}/users/{t.id}",
        {"role": "manager"},
    ),
    "deactivate_user": lambda t: (
        "PATCH",
        f"{API}/users/{t.id}",
        {"is_active": False},
    ),
    "delete_user": lambda t: ("DELETE", f"{API}/users/{t.id}", None),
    "metrics": lambda t: ("GET", f"{API}/metrics", None),
    "update_me": lambda t: ("PATCH", f"{API}/users/me", {"full_name": "New Name"}),
}

EXPECTED: dict[Role, dict[str, int]] = {
    Role.admin: dict.fromkeys(ACTIONS, 200),
    Role.manager: {
        "list_users": 200,
        "read_user": 200,
        "create_user": 403,
        "update_user_role": 403,
        "deactivate_user": 403,
        "delete_user": 403,
        "metrics": 200,
        "update_me": 200,
    },
    Role.member: {
        "list_users": 403,
        "read_user": 403,
        "create_user": 403,
        "update_user_role": 403,
        "deactivate_user": 403,
        "delete_user": 403,
        "metrics": 403,
        "update_me": 200,
    },
}


@pytest.mark.parametrize(
    ("role", "action"),
    [
        pytest.param(role, action, id=f"{role.value}-{action}")
        for role in Role
        for action in ACTIONS
    ],
)
def test_permission_matrix(
    client: TestClient, db: Session, role: Role, action: str
) -> None:
    _, headers = create_user_with_role(client, db, role)
    target, _ = create_user_with_role(client, db, Role.member)
    method, url, body = ACTIONS[action](target)

    r = client.request(method, url, headers=headers, json=body)

    assert r.status_code == EXPECTED[role][action], r.text


def test_unauthenticated_and_garbage_token_are_401(client: TestClient) -> None:
    assert client.get(f"{API}/users/me").status_code == 401
    bad = {"Authorization": "Bearer not-a-jwt"}
    assert client.get(f"{API}/users/me", headers=bad).status_code == 401


# ---------------------------------------------------------------------------
# Privilege escalation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "body",
    [
        {"role": "admin"},
        {"is_superuser": True},
        {"is_active": False},
        {"full_name": "ok", "role": "admin"},
    ],
    ids=["role", "is_superuser", "is_active", "mixed-with-valid-field"],
)
def test_member_cannot_escalate_via_users_me(
    client: TestClient, db: Session, body: dict[str, Any]
) -> None:
    user, headers = create_user_with_role(client, db, Role.member)

    r = client.patch(f"{API}/users/me", headers=headers, json=body)

    assert r.status_code == 422
    db.refresh(user)
    assert (user.role, user.is_superuser, user.is_active, user.full_name) == (
        Role.member,
        False,
        True,
        None,
    )


def test_users_me_schema_only_accepts_profile_fields() -> None:
    # The request model is what FastAPI validates against and publishes.
    schema = UserUpdateMe.model_json_schema()
    assert set(schema["properties"]) == {"full_name", "email"}
    assert schema["additionalProperties"] is False


def test_is_superuser_cannot_be_set_through_admin_endpoints(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str]
) -> None:
    target, _ = create_user_with_role(client, db, Role.member)

    r = client.patch(
        f"{API}/users/{target.id}",
        headers=superuser_token_headers,
        json={"is_superuser": True},
    )

    assert r.status_code == 200
    db.refresh(target)
    assert (target.role, target.is_superuser) == (Role.member, False)


def test_signup_always_creates_member(client: TestClient) -> None:
    r = client.post(
        f"{API}/users/signup",
        json={
            "email": random_email(),
            "password": random_lower_string(),
            "role": "admin",
            "is_superuser": True,
        },
    )

    assert r.status_code == 200
    assert (r.json()["role"], r.json()["is_superuser"]) == ("member", False)


# ---------------------------------------------------------------------------
# Stale sessions: role / is_active come from the DB, not the token
# ---------------------------------------------------------------------------
def test_existing_token_follows_role_change_and_deactivation(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str]
) -> None:
    user, token = create_user_with_role(client, db, Role.member)
    url = f"{API}/users/{user.id}"
    admin = superuser_token_headers

    assert client.get(f"{API}/users/", headers=token).status_code == 403

    client.patch(url, headers=admin, json={"role": "manager"})
    assert client.get(f"{API}/users/", headers=token).status_code == 200
    assert client.get(f"{API}/users/me", headers=token).json()["role"] == "manager"

    client.patch(url, headers=admin, json={"role": "member"})
    assert client.get(f"{API}/users/", headers=token).status_code == 403

    client.patch(url, headers=admin, json={"is_active": False})
    assert client.get(f"{API}/users/me", headers=token).status_code == 401

    client.patch(url, headers=admin, json={"is_active": True})
    assert client.get(f"{API}/users/me", headers=token).status_code == 200


# ---------------------------------------------------------------------------
# Last active admin
# ---------------------------------------------------------------------------
@pytest.fixture
def only_admin(
    client: TestClient, db: Session
) -> Generator[tuple[User, dict[str, str]]]:
    """A fresh admin who is the *only* active admin; other admins are paused."""
    others = db.exec(
        select(User).where(User.role == Role.admin, col(User.is_active).is_(True))
    ).all()
    other_ids = [u.id for u in others]
    for u in others:
        u.is_active = False
        db.add(u)
    db.commit()
    admin, headers = create_user_with_role(client, db, Role.admin)
    yield admin, headers
    for u in db.exec(select(User).where(col(User.id).in_(other_ids))).all():
        u.is_active = True
        db.add(u)
    db.delete(admin)
    db.commit()


@pytest.mark.parametrize(
    "body", [{"role": "member"}, {"role": "manager"}, {"is_active": False}]
)
def test_last_admin_cannot_be_demoted_or_deactivated(
    client: TestClient,
    db: Session,
    only_admin: tuple[User, dict[str, str]],
    body: dict[str, Any],
) -> None:
    admin, headers = only_admin

    r = client.patch(f"{API}/users/{admin.id}", headers=headers, json=body)

    assert r.status_code == 409
    db.refresh(admin)
    assert (admin.role, admin.is_active) == (Role.admin, True)


def test_admin_can_step_down_while_another_active_admin_remains(
    client: TestClient, db: Session, only_admin: tuple[User, dict[str, str]]
) -> None:
    admin, headers = only_admin
    other, other_headers = create_user_with_role(client, db, Role.admin)

    assert (
        client.patch(
            f"{API}/users/{admin.id}", headers=headers, json={"role": "member"}
        ).status_code
        == 200
    )
    # `other` is now the last one, so the same change must be refused.
    r = client.patch(
        f"{API}/users/{other.id}", headers=other_headers, json={"role": "member"}
    )
    assert r.status_code == 409


def test_inactive_admin_does_not_count_as_an_admin(
    client: TestClient, db: Session, only_admin: tuple[User, dict[str, str]]
) -> None:
    admin, headers = only_admin
    crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(),
            password=random_lower_string(),
            role=Role.admin,
            is_active=False,
        ),
    )

    r = client.patch(
        f"{API}/users/{admin.id}", headers=headers, json={"role": "member"}
    )

    assert r.status_code == 409
