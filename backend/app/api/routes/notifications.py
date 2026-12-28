from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_roles
from app.api.services import academic as academic_service
from app.api.services.common import record_audit
from app.db.session import get_db
from app.models import Class, Notification, RoleName, User
from app.schemas import NotificationCreate

# Shared, role-agnostic notification feed: personal notifications, role
# broadcasts, and class-targeted notifications resolved through the user's
# real enrollments (student) or linked children (parent). Available to every
# authenticated user.
router = APIRouter(tags=["notifications"])


def _visible_notifications(db: Session, user: User) -> list[Notification]:
    criteria = [Notification.user_id == user.id, Notification.target_role == user.role.name]
    if user.role.name == "STUDENT":
        class_ids = academic_service._enrollment_class_ids(db, user)
        if class_ids:
            criteria.append(Notification.target_class_id.in_(class_ids))
    elif user.role.name == "PARENT":
        class_ids = academic_service._parent_child_class_ids(db, user)
        if class_ids:
            criteria.append(Notification.target_class_id.in_(class_ids))
    return list(
        db.scalars(
            select(Notification)
            .where(or_(*criteria))
            .order_by(Notification.created_at.desc())
            .limit(50)
        ).all()
    )


@router.get("/notifications")
def notifications(current_user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [
        {
            "id": str(row.id),
            "title": row.title,
            "body": row.body or "",
            "read": row.read_at is not None,
            "type": row.type,
            "date": row.created_at.date().isoformat() if row.created_at else "",
        }
        for row in _visible_notifications(db, current_user)
    ]


@router.get("/notifications/unread-count")
def unread_count(current_user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = _visible_notifications(db, current_user)
    return {"unread": sum(1 for row in rows if row.read_at is None)}


@router.post("/notifications/read-all")
def read_all(current_user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Mark the caller's personal notifications as read.

    Only rows delivered to this specific user (user_id == me) are mutated:
    role- and class-targeted rows are shared by many recipients, so marking
    one read on behalf of everyone would corrupt the read state of others.
    Broadcast rows therefore remain visible as "unread" in the badge until
    they age out of the feed — the trade-off of the shared-row model.
    """
    now = datetime.now(timezone.utc)
    for row in _visible_notifications(db, current_user):
        if row.user_id == current_user.id and row.read_at is None:
            row.read_at = now
            db.add(row)
    db.commit()
    return {"status": "ok"}


@router.post("/notifications", status_code=201)
def create_notification(
    payload: NotificationCreate,
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)),
    db: Session = Depends(get_db),
):
    """Broadcast a notification to a role, deliver it to one user, or target
    one class (students enrolled there and their linked parents)."""
    provided = [p for p in (payload.target_role, payload.user_id, payload.target_class_id) if p]
    if len(provided) == 0:
        raise HTTPException(status_code=422, detail="Either target_role, user_id or target_class_id is required")
    if len(provided) > 1:
        raise HTTPException(status_code=422, detail="Provide only one of target_role, user_id or target_class_id")
    if payload.user_id is not None and not db.get(User, payload.user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found")
    if payload.target_class_id is not None and not db.get(Class, payload.target_class_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target class not found")
    row = Notification(
        user_id=payload.user_id,
        target_role=payload.target_role,
        target_class_id=payload.target_class_id,
        type=payload.type,
        title=payload.title,
        body=payload.body,
    )
    db.add(row)
    record_audit(db, actor, "notification.created", "notification", str(row.id))
    db.commit()
    return {"id": str(row.id), "status": "created"}
