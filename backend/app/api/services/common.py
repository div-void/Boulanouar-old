"""Shared display mapping between backend role names and the UI vocabulary."""
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import AuditLog, RoleName, User

DISPLAY_ROLE = {
    RoleName.SUPER_ADMIN.value: "GENERAL_ADMIN",
    RoleName.ADMIN.value: "MANAGER",
    RoleName.TEACHER.value: "TEACHER",
    RoleName.STUDENT.value: "STUDENT",
    RoleName.PARENT.value: "PARENT",
}


def display_role(role_name: str) -> str:
    return DISPLAY_ROLE.get(role_name, "USER")


def record_audit(
    db: Session,
    user: User | None,
    action: str,
    resource: str,
    resource_id: str | None = None,
    ip_address: str | None = None,
) -> None:
    """Queue an audit log entry; the caller owns the commit."""
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            resource=resource,
            resource_id=str(resource_id) if isinstance(resource_id, UUID) else resource_id,
            ip_address=ip_address,
        )
    )
