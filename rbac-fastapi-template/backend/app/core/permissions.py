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
    items_read_all = "items:read_all"  # see every user's items
    items_write_all = "items:write_all"  # update / delete every user's items
    account_self_delete = "account:self_delete"  # delete one's own account
    system_manage = "system:manage"  # e.g. send a test email


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    # Admins can do everything except delete their own account (that would be an
    # easy way to lock the system out of its last admin).
    Role.admin: frozenset(Permission) - {Permission.account_self_delete},
    Role.manager: frozenset(
        {Permission.users_read, Permission.metrics_read, Permission.account_self_delete}
    ),
    Role.member: frozenset({Permission.account_self_delete}),
}


def permissions_for(role: Role) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(role, frozenset())


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in permissions_for(role)
