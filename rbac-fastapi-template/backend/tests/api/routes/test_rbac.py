"""Security tests for role-based access control."""

import threading
from collections.abc import Callable, Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from app import crud
from app.core.config import settings
from app.core.permissions import Permission, Role, permissions_for
from app.models import ItemCreate, User, UserCreate, UserUpdateMe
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


def test_is_superuser_is_rejected_by_admin_endpoints(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str]
) -> None:
    """The removed legacy field fails loudly instead of being silently ignored."""
    target, _ = create_user_with_role(client, db, Role.member)

    r = client.patch(
        f"{API}/users/{target.id}",
        headers=superuser_token_headers,
        json={"is_superuser": True},
    )
    assert r.status_code == 422
    r = client.post(
        f"{API}/users/",
        headers=superuser_token_headers,
        json={
            "email": random_email(),
            "password": random_lower_string(),
            "is_superuser": True,
        },
    )
    assert r.status_code == 422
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

    def change(body: dict[str, Any]) -> None:
        assert client.patch(url, headers=admin, json=body).status_code == 200

    assert client.get(f"{API}/users/", headers=token).status_code == 403

    change({"role": "manager"})
    assert client.get(f"{API}/users/", headers=token).status_code == 200
    assert client.get(f"{API}/users/me", headers=token).json()["role"] == "manager"

    change({"role": "member"})
    assert client.get(f"{API}/users/", headers=token).status_code == 403

    change({"is_active": False})
    assert client.get(f"{API}/users/me", headers=token).status_code == 401

    change({"is_active": True})
    assert client.get(f"{API}/users/me", headers=token).status_code == 200


def test_token_of_deleted_user_is_rejected(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str]
) -> None:
    user, token = create_user_with_role(client, db, Role.manager)
    assert client.get(f"{API}/users/me", headers=token).status_code == 200

    r = client.delete(f"{API}/users/{user.id}", headers=superuser_token_headers)

    assert r.status_code == 200
    assert client.get(f"{API}/users/me", headers=token).status_code == 401


# ---------------------------------------------------------------------------
# Items, system routes, and the permissions the API reports
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("role", "expected"),
    [(Role.admin, 200), (Role.manager, 403), (Role.member, 403)],
)
@pytest.mark.parametrize("action", ["read", "update", "delete"])
def test_other_users_items(
    client: TestClient, db: Session, role: Role, expected: int, action: str
) -> None:
    owner, _ = create_user_with_role(client, db, Role.member)
    item = crud.create_item(
        session=db, item_in=ItemCreate(title="private"), owner_id=owner.id
    )
    _, headers = create_user_with_role(client, db, role)
    url = f"{API}/items/{item.id}"

    method, body = {
        "read": ("GET", None),
        "update": ("PUT", {"title": "changed"}),
        "delete": ("DELETE", None),
    }[action]
    r = client.request(method, url, headers=headers, json=body)

    assert r.status_code == expected, r.text


def test_manager_list_of_items_only_contains_own_items(
    client: TestClient, db: Session
) -> None:
    owner, _ = create_user_with_role(client, db, Role.member)
    crud.create_item(session=db, item_in=ItemCreate(title="x"), owner_id=owner.id)
    _, headers = create_user_with_role(client, db, Role.manager)

    r = client.get(f"{API}/items/", headers=headers)

    assert r.status_code == 200
    assert r.json()["count"] == 0


@pytest.mark.parametrize("role", [Role.manager, Role.member])
def test_system_routes_are_admin_only(
    client: TestClient, db: Session, role: Role
) -> None:
    _, headers = create_user_with_role(client, db, role)
    target, _ = create_user_with_role(client, db, Role.member)

    r = client.post(
        f"{API}/utils/test-email/", headers=headers, params={"email_to": "a@b.com"}
    )
    assert r.status_code == 403
    r = client.post(
        f"{API}/password-recovery-html-content/{target.email}", headers=headers
    )
    assert r.status_code == 403


def test_admin_can_send_test_email(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.api.routes.utils.send_email", MagicMock())

    r = client.post(
        f"{API}/utils/test-email/",
        headers=superuser_token_headers,
        params={"email_to": "a@b.com"},
    )
    assert r.status_code == 201


@pytest.mark.parametrize("role", list(Role))
def test_users_me_reports_the_permissions_of_the_role(
    client: TestClient, db: Session, role: Role
) -> None:
    _, headers = create_user_with_role(client, db, role)

    me = client.get(f"{API}/users/me", headers=headers).json()

    assert set(me["permissions"]) == {p.value for p in permissions_for(role)}


def test_only_non_admins_may_delete_their_own_account(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str]
) -> None:
    assert Permission.account_self_delete not in permissions_for(Role.admin)
    assert (
        client.delete(f"{API}/users/me", headers=superuser_token_headers).status_code
        == 403
    )
    _, headers = create_user_with_role(client, db, Role.manager)
    assert client.delete(f"{API}/users/me", headers=headers).status_code == 200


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
    db.delete(db.get(User, other.id))  # don't leak an extra active admin
    db.commit()


def test_inactive_admin_does_not_count_as_an_admin(
    client: TestClient, db: Session, only_admin: tuple[User, dict[str, str]]
) -> None:
    admin, headers = only_admin
    inactive = crud.create_user(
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
    db.delete(inactive)
    db.commit()


def test_concurrent_demotions_cannot_remove_every_admin(
    client: TestClient, db: Session, only_admin: tuple[User, dict[str, str]]
) -> None:
    """Two admins demote each other at the same moment: exactly one may win."""
    a, a_headers = only_admin
    b, b_headers = create_user_with_role(client, db, Role.admin)
    barrier = threading.Barrier(2)
    codes: list[int] = []

    def demote(target: User, headers: dict[str, str]) -> None:
        barrier.wait()
        r = client.patch(
            f"{API}/users/{target.id}", headers=headers, json={"role": "member"}
        )
        codes.append(r.status_code)

    threads = [
        threading.Thread(target=demote, args=(b, a_headers)),
        threading.Thread(target=demote, args=(a, b_headers)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # the loser is refused: 409 (last admin) or 403 (its caller was just demoted)
    assert sorted(codes)[0] == 200 and sorted(codes)[1] in (403, 409), codes
    db.expire_all()
    remaining = db.exec(
        select(User).where(User.role == Role.admin, col(User.is_active).is_(True))
    ).all()
    assert len(remaining) == 1
    db.delete(db.get(User, b.id))  # the fixture deletes `a`
    db.commit()
