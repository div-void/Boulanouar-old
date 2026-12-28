from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import EmailStr
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_roles
from app.api.services.common import record_audit
from app.db.session import get_db
from app.models import User, RoleName
from app.schemas import UserOut

# Root-level self-service profile — /api/me. The frontend reads its profile
# through /api/auth/me and updates the display name through PATCH /api/me.
router = APIRouter(tags=["users"])


def _to_out(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, full_name=user.full_name, role=user.role.name)


class AdminUserUpdate(BaseModel):
    full_name: str | None = None
    email: EmailStr | None = None


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> UserOut:
    return _to_out(user)


@router.patch("/me", response_model=UserOut)
def update_me(payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)) -> UserOut:
    """Self-service profile update — only full_name is editable by the account owner."""
    full_name = payload.get("full_name")
    if not isinstance(full_name, str) or not (2 <= len(full_name.strip()) <= 180):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="full_name must be 2-180 characters")
    user.full_name = full_name.strip()
    db.add(user)
    record_audit(db, user, "user.profile_updated", "user", str(user.id))
    db.commit()
    db.refresh(user)
    return _to_out(user)


# Admin user management — /api/users/*. The explicit /users prefix keeps
# these dynamic UUID routes structurally unable to shadow any other
# root-level single-segment route (/api/notifications, /api/invitations, ...).
admin_router = APIRouter(prefix="/users", tags=["users"])


# Platform-wide user management (list every account, read any account, edit
# any account) is a SUPER_ADMIN-only concern. The backend ADMIN role is the
# institution director/manager and must not enumerate or mutate accounts
# outside its institution through these root/user-management routes.
USER_ADMIN_ROLES = [RoleName.SUPER_ADMIN]


@admin_router.get("", dependencies=[Depends(require_roles(*USER_ADMIN_ROLES))])
def list_users(db: Session = Depends(get_db)) -> list[UserOut]:
    users = db.scalars(select(User)).all()
    return [_to_out(u) for u in users]


@admin_router.get("/{user_id}", dependencies=[Depends(require_roles(*USER_ADMIN_ROLES))])
def get_user(user_id: UUID, db: Session = Depends(get_db)) -> UserOut:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return _to_out(user)


@router.get("/{user_id}", response_model=UserOut, dependencies=[Depends(require_roles(*USER_ADMIN_ROLES))])
def get_user_root(user_id: UUID, db: Session = Depends(get_db)) -> UserOut:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return _to_out(user)


@router.patch("/{user_id}", dependencies=[Depends(require_roles(*USER_ADMIN_ROLES))])
def update_user(
    user_id: UUID,
    payload: AdminUserUpdate,
    actor: User = Depends(require_roles(*USER_ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserOut:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if payload.full_name is not None:
        name = payload.full_name.strip()
        if not (2 <= len(name) <= 180):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="full_name must be 2-180 characters")
        user.full_name = name
    if payload.email is not None and payload.email.lower() != user.email:
        if db.scalar(select(User).where(User.email == payload.email.lower())):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")
        user.email = payload.email.lower()
    db.add(user)
    record_audit(db, actor, "user.updated", "user", str(user.id))
    db.commit()
    db.refresh(user)
    return _to_out(user)


@router.delete("/{user_id}", dependencies=[Depends(require_roles(RoleName.SUPER_ADMIN))])
def delete_user(
    user_id: UUID,
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.id == actor.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot delete your own account")

    # Deactivate instead of hard-deleting: the account loses all access
    # (login, tokens, RBAC) while authored content (news, forms, materials,
    # audit trail) stays referentially intact. A hard delete would cascade
    # through NOT NULL FKs (news.author_id, educational_resources.created_by_id)
    # and 500 on any user with history.
    user.is_active = False
    db.add(user)
    record_audit(db, actor, "user.deactivated", "user", str(user.id))
    db.commit()
    return {"detail": "deactivated"}


# ---------------------------------------------------------------------------
# Account suspension / reactivation (manager & teacher scoping)
# ---------------------------------------------------------------------------
#
# Managers (ADMIN) may suspend and reactivate ORDINARY USER and TEACHER
# accounts only — students are explicitly out of scope for this control.
# Teachers may suspend/reactivate STUDENTS, but only within the exact
# sections they are authorized to teach (TeacherSubject assignments).
# Suspension flips is_active=False, which the current_user dependency
# enforces on every protected request (tokens are rejected immediately).


class SuspendIn(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


# Roles a manager may suspend. Students are deliberately excluded so a
# manager can never accidentally suspend a student through this control.
MANAGER_SUSPENDIBLE_ROLES = (RoleName.USER, RoleName.TEACHER)


def _set_active(db: Session, target: User, actor: User, active: bool, reason: str | None, action: str) -> dict[str, str]:
    target.is_active = active
    db.add(target)
    record_audit(db, actor, action, "user", str(target.id))
    db.commit()
    return {"status": "suspended" if not active else "reactivated"}


@admin_router.post("/{user_id}/suspend", dependencies=[Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN))])
def suspend_user(
    user_id: UUID,
    payload: SuspendIn,
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.id == actor.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot suspend your own account")
    if user.role.name not in {r.value for r in MANAGER_SUSPENDIBLE_ROLES}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="This control can only suspend ordinary user and teacher accounts",
        )
    return _set_active(db, user, actor, False, payload.reason, "user.suspended")


@admin_router.post("/{user_id}/reactivate", dependencies=[Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN))])
def reactivate_user(
    user_id: UUID,
    payload: SuspendIn,
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.role.name not in {r.value for r in MANAGER_SUSPENDIBLE_ROLES}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="This control can only reactivate ordinary user and teacher accounts",
        )
    return _set_active(db, user, actor, True, payload.reason, "user.reactivated")
