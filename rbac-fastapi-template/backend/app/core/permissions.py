"""Single source of truth for authorization.

To change an access rule, edit ROLE_PERMISSIONS below. Nothing else should
compare roles directly; routes use `require_permission(...)` / `has_permission(...)`.
"""

from enum import StrEnum


class Role(StrEnum):
    admin = "admin"
    manager = "manager"
    member = "member"


class Permission(StrEnum):
    users_read = "users:read"
    users_write = "users:write"  # create / update (role, is_active) / delete
    metrics_read = "metrics:read"
    items_read_all = "items:read_all"  # see and edit every user's items
    system_manage = "system:manage"  # e.g. send a test email


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.admin: frozenset(Permission),
    Role.manager: frozenset({Permission.users_read, Permission.metrics_read}),
    Role.member: frozenset(),
}


def permissions_for(role: Role) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(role, frozenset())


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in permissions_for(role)
