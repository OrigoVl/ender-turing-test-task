import uuid
from typing import Any

from sqlmodel import Session, col, select

from app.core.permissions import Role
from app.core.security import get_password_hash, verify_password
from app.models import Item, ItemCreate, User, UserCreate, UserUpdate


class LastAdminError(Exception):
    """The change would leave the system without an active admin."""


def create_user(*, session: Session, user_create: UserCreate) -> User:
    db_obj = User.model_validate(
        user_create,
        update={
            "hashed_password": get_password_hash(user_create.password),
            # is_superuser is a mirror of role, never set independently.
            "is_superuser": user_create.role == Role.admin,
        },
    )
    session.add(db_obj)
    session.commit()
    session.refresh(db_obj)
    return db_obj


def assert_not_last_admin(
    *, session: Session, db_user: User, new_role: Role, new_is_active: bool
) -> None:
    """Raise LastAdminError if applying (new_role, new_is_active) to `db_user`
    would leave zero active admins. Call before the change, in the same
    transaction as the write: the active admin rows are locked (FOR UPDATE) so
    two concurrent demotions can't both pass the check.
    """

    def removes_active_admin() -> bool:
        is_active_admin = db_user.role == Role.admin and db_user.is_active
        stays_active_admin = new_role == Role.admin and new_is_active
        return is_active_admin and not stays_active_admin

    if not removes_active_admin():  # cheap pre-check on the already-loaded row
        return
    active_admin_ids = session.exec(
        select(User.id)
        .where(User.role == Role.admin, col(User.is_active).is_(True))
        .with_for_update()
    ).all()
    # `db_user` was loaded before we held the lock; another request may have
    # changed it while we waited, so re-read it and decide on the current state.
    session.refresh(db_user)
    if removes_active_admin() and len(active_admin_ids) <= 1:
        raise LastAdminError("Cannot remove or deactivate the last active admin")


def update_user(*, session: Session, db_user: User, user_in: UserUpdate) -> Any:
    user_data = user_in.model_dump(exclude_unset=True)
    # Both columns are NOT NULL: an explicit null means "no change".
    for key in ("role", "is_active"):
        if user_data.get(key) is None:
            user_data.pop(key, None)
    extra_data = {}
    if "password" in user_data:
        password = user_data["password"]
        hashed_password = get_password_hash(password)
        extra_data["hashed_password"] = hashed_password
    if "role" in user_data:
        extra_data["is_superuser"] = user_data["role"] == Role.admin
    db_user.sqlmodel_update(user_data, update=extra_data)
    session.add(db_user)
    session.commit()
    session.refresh(db_user)
    return db_user


def get_user_by_email(*, session: Session, email: str) -> User | None:
    statement = select(User).where(User.email == email)
    session_user = session.exec(statement).first()
    return session_user


# Dummy hash to use for timing attack prevention when user is not found
# This is an Argon2 hash of a random password, used to ensure constant-time comparison
DUMMY_HASH = "$argon2id$v=19$m=65536,t=3,p=4$MjQyZWE1MzBjYjJlZTI0Yw$YTU4NGM5ZTZmYjE2NzZlZjY0ZWY3ZGRkY2U2OWFjNjk"


def authenticate(*, session: Session, email: str, password: str) -> User | None:
    db_user = get_user_by_email(session=session, email=email)
    if not db_user:
        # Prevent timing attacks by running password verification even when user doesn't exist
        # This ensures the response time is similar whether or not the email exists
        verify_password(password, DUMMY_HASH)
        return None
    verified, updated_password_hash = verify_password(password, db_user.hashed_password)
    if not verified:
        return None
    if updated_password_hash:
        db_user.hashed_password = updated_password_hash
        session.add(db_user)
        session.commit()
        session.refresh(db_user)
    return db_user


def create_item(*, session: Session, item_in: ItemCreate, owner_id: uuid.UUID) -> Item:
    db_item = Item.model_validate(item_in, update={"owner_id": owner_id})
    session.add(db_item)
    session.commit()
    session.refresh(db_item)
    return db_item
