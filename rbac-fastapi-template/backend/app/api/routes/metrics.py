from typing import Any

from fastapi import APIRouter, Depends
from sqlmodel import col, func, select

from app.api.deps import SessionDep, require_permission
from app.core.permissions import Permission, Role
from app.models import User, UserMetrics

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get(
    "",
    dependencies=[Depends(require_permission(Permission.metrics_read))],
    response_model=UserMetrics,
)
def read_metrics(session: SessionDep) -> Any:
    """
    User counts by role (stub metrics endpoint).
    """
    rows = session.exec(select(User.role, func.count()).group_by(User.role)).all()
    by_role: dict[Role, int] = dict.fromkeys(Role, 0)
    for role, count in rows:
        by_role[Role(role)] = count
    active = session.exec(
        select(func.count()).select_from(User).where(col(User.is_active).is_(True))
    ).one()
    return UserMetrics(total=sum(by_role.values()), active=active, by_role=by_role)
