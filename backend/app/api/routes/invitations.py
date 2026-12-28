"""Invitation / activation codes for Manager and Teacher onboarding.

Security model:
  - Codes are issued ONLY by the MAIN ADMIN (SUPER_ADMIN).
  - The plaintext code is shown exactly once at creation; only a SHA-256
    hash is stored, so a database leak cannot reveal usable codes.
  - Codes are 32 chars of `secrets.token_urlsafe` entropy (unpredictable).
  - Each code carries its authorized role, an expiry, and single-use
    semantics enforced server-side inside a single transaction.
  - Redeemable roles are limited to MANAGER (ADMIN) and TEACHER — codes can
    never grant SUPER_ADMIN.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services import email as email_service
from app.api.services import otp as otp_service
from app.api.services.common import record_audit
from app.core.config import settings
from app.core.security import create_token, hash_password
from app.db.session import get_db
from app.models import (
    AcademicBranch,
    AcademicYear,
    Class,
    EducationLevel,
    InvitationCode,
    Role,
    RoleName,
    Subject,
    Teacher,
    TeacherSubject,
    Administrator,
    User,
)
from app.schemas import OtpRequiredOut, TokenPair

router = APIRouter(prefix="/invitations", tags=["invitations"])

CODE_TTL_DAYS = 31  # "monthly" codes
# Roles a code may onboard. Elevating to SUPER_ADMIN via code is impossible.
REDEEMABLE_ROLES = (RoleName.ADMIN, RoleName.TEACHER)

# Short-lived signed token binding a pending staff onboarding to the validated
# invitation. It carries no invitation code, no password and no OTP.
STAFF_ONBOARDING_TTL = timedelta(minutes=10)


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class InvitationCreate(BaseModel):
    role: str = Field(pattern="^(ADMIN|TEACHER)$")
    note: str | None = Field(default=None, max_length=255)
    expires_in_days: int = Field(default=CODE_TTL_DAYS, ge=1, le=93)


class InvitationOut(BaseModel):
    id: str
    display_prefix: str
    authorized_role: str
    status: str
    expires_at: datetime
    used_at: datetime | None
    used_by_email: str | None
    note: str | None
    created_at: datetime


class InvitationRedeem(BaseModel):
    code: str
    full_name: str = Field(min_length=2, max_length=180)
    email: str = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)
    # Optional at the API level: the register UI makes it required for
    # teachers client-side, but a missing value must not 422 the whole
    # redemption (specialization can be set later from the teacher profile).
    subject_id: UUID | None = None
    # Step 1 of staff onboarding: every subject the teacher teaches. The
    # first entry becomes the Teacher specialization; all of them are
    # validated server-side and expanded across the requested classes.
    subject_ids: list[UUID] = Field(default_factory=list)
    # Optional teaching assignments requested during onboarding. Every entry
    # is re-validated server-side: the class must exist, belong to the active
    # academic year, and (when level_ids is supplied) to one of the declared
    # levels. The invitation itself is the authorization — a teacher can
    # never self-assign to arbitrary classes, only submit requests that the
    # valid admin-issued code then ratifies.
    level_ids: list[UUID] = Field(default_factory=list)
    assignments: list["AssignmentRequest"] = Field(default_factory=list)
    # Branches the teacher teaches (required for branch-based levels). Each
    # must exist, be active and belong to the declared levels; every assigned
    # class in a branch-based level must carry one of these branches.
    branch_ids: list[UUID] = Field(default_factory=list)


class StaffOnboardingVerify(BaseModel):
    pending_token: str
    code: str = Field(min_length=4, max_length=12)
    # Re-supplied by the client and bound to the signed pending token —
    # never stored inside the token itself.
    password: str = Field(min_length=8, max_length=128)


class AssignmentRequest(BaseModel):
    class_id: UUID
    # Optional per-class subject override; when omitted, every subject from
    # subject_ids is assigned to the class.
    subject_id: UUID | None = None


def _serialize(db: Session, code: InvitationCode) -> InvitationOut:
    used_by_email = None
    if code.used_by_id:
        used_by = db.get(User, code.used_by_id)
        used_by_email = used_by.email if used_by else None
    return InvitationOut(
        id=str(code.id),
        display_prefix=code.display_prefix,
        authorized_role=code.authorized_role,
        status=code.status,
        expires_at=code.expires_at,
        used_at=code.used_at,
        used_by_email=used_by_email,
        note=code.note,
        created_at=code.created_at,
    )


def _resolve_status(code: InvitationCode) -> str:
    """Derive the live status: explicit status wins, then expiry, then use."""
    if code.status == "revoked":
        return "revoked"
    if code.used_at is not None:
        return "used"
    expires_at = code.expires_at
    if expires_at is not None:
        # Some drivers (e.g. SQLite) return naive datetimes — treat them as
        # UTC so the expiry comparison never raises a TypeError.
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            return "expired"
    return "active"


@router.get("", response_model=list[InvitationOut])
def list_invitations(
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN)),
    db: Session = Depends(get_db),
):
    codes = db.scalars(select(InvitationCode).order_by(InvitationCode.created_at.desc()).limit(200)).all()
    return [_serialize(db, code) for code in codes]


@router.post("", response_model=dict, status_code=status.HTTP_201_CREATED)
def create_invitation(
    payload: InvitationCreate,
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN)),
    db: Session = Depends(get_db),
):
    role = db.scalar(select(Role).where(Role.name == payload.role))
    if not role:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported role")

    # Cryptographically random value — never sequential or guessable.
    code = f"HBI-{secrets.token_urlsafe(24)}"
    invitation = InvitationCode(
        code_hash=_hash_code(code),
        display_prefix=code[:8],
        authorized_role=payload.role,
        expires_at=datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days),
        created_by_id=actor.id,
        note=payload.note,
    )
    db.add(invitation)
    record_audit(db, actor, "invitation.created", "invitation", None)
    db.commit()

    # The plaintext is returned exactly once; only the hash is persisted.
    return {
        "id": str(invitation.id),
        "code": code,
        "role": payload.role,
        "expires_at": invitation.expires_at,
    }


@router.post("/{invitation_id}/revoke", response_model=InvitationOut)
def revoke_invitation(
    invitation_id: UUID,
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN)),
    db: Session = Depends(get_db),
):
    invitation = db.get(InvitationCode, invitation_id)
    if not invitation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")
    if invitation.status == "revoked":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invitation already revoked")
    invitation.status = "revoked"
    db.add(invitation)
    record_audit(db, actor, "invitation.revoked", "invitation", str(invitation.id))
    db.commit()
    db.refresh(invitation)
    return _serialize(db, invitation)


def _validate_redeem_payload(
    db: Session,
    payload: InvitationRedeem,
    role: Role,
) -> tuple[Subject | None, dict, list[tuple[UUID, UUID]], set[UUID]]:
    """Validate every teaching-assignment input against the database.

    Returns (specialization_subject, subjects_by_id, validated (subject, class)
    pairs, declared level ids). Raises HTTPException with a safe detail for
    unknown subjects/levels/classes, classes outside the active academic year
    or the declared levels, and branch/level incompatibilities. The
    invitation itself is the authorization — the backend never trusts
    client-submitted roles or arbitrary class IDs.
    """
    # Teacher specialization (optional): must resolve to a real subject.
    specialization_subject = None
    if payload.subject_id is not None and role.name == RoleName.TEACHER.value:
        specialization_subject = db.get(Subject, payload.subject_id)
        if not specialization_subject:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")

    # Step 1 subjects: the full set of subjects the teacher teaches. The
    # legacy single subject_id is folded in for backward compatibility.
    requested_subject_ids = list(payload.subject_ids)
    if payload.subject_id is not None and payload.subject_id not in requested_subject_ids:
        requested_subject_ids.append(payload.subject_id)
    subjects_by_id: dict = {}
    for subject_id in requested_subject_ids:
        subject = db.get(Subject, subject_id)
        if not subject:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
        subjects_by_id[subject_id] = subject
    if not specialization_subject and requested_subject_ids and role.name == RoleName.TEACHER.value:
        specialization_subject = subjects_by_id[requested_subject_ids[0]]

    declared_level_ids = set(payload.level_ids)
    for level_id in sorted(declared_level_ids):
        if not db.get(EducationLevel, level_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Education level not found")

    # Branches: must exist, be active and belong to one of the declared levels.
    declared_branch_ids: set[UUID] = set()
    for branch_id in sorted(set(payload.branch_ids)):
        branch = db.get(AcademicBranch, branch_id)
        if not branch:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Academic branch not found")
        if not branch.is_active:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The selected academic branch is not active")
        if declared_level_ids and branch.level_id not in declared_level_ids:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The selected branch does not belong to one of the selected education levels",
            )
        declared_branch_ids.add(branch_id)

    active_year = db.scalar(select(AcademicYear).where(AcademicYear.is_active.is_(True)).order_by(AcademicYear.name.desc()))

    validated_assignments: list[tuple[UUID, UUID]] = []
    if payload.assignments or payload.level_ids:
        seen_assignment_keys: set[tuple[UUID, UUID]] = set()
        for assignment in payload.assignments:
            klass = db.get(Class, assignment.class_id)
            if not klass:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
            if active_year is None or klass.academic_year_id != active_year.id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Class does not belong to the active academic year",
                )
            if declared_level_ids and klass.level_id not in declared_level_ids:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Class does not belong to one of the selected education levels",
                )
            level = db.get(EducationLevel, klass.level_id)
            if level is not None and level.requires_branch:
                if klass.branch_id is None or klass.branch_id not in declared_branch_ids:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Class does not belong to one of the selected academic branches",
                    )
            # Per-class subject override wins; otherwise the class receives
            # every subject selected in step 1. Teaching assignments only make
            # sense for teachers — a manager invitation carries none.
            assignment_subjects = (
                [assignment.subject_id]
                if assignment.subject_id is not None
                else (requested_subject_ids or [])
            )
            if not assignment_subjects and role.name == RoleName.TEACHER.value:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Select at least one subject for the class assignment",
                )
            for subject_id in assignment_subjects:
                if subject_id not in subjects_by_id and not db.get(Subject, subject_id):
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
                key = (subject_id, klass.id)
                if key in seen_assignment_keys:
                    continue
                seen_assignment_keys.add(key)
                validated_assignments.append(key)

    return specialization_subject, subjects_by_id, validated_assignments, declared_level_ids


def _create_staff_onboarding_token(
    *,
    invitation_id: UUID,
    email: str,
    full_name: str,
    subject_ids: list[UUID],
    level_ids: list[UUID],
    branch_ids: list[UUID],
    assignments: list[dict],
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "typ": "staff-onboarding",
        "invitation_id": str(invitation_id),
        "email": email,
        "full_name": full_name,
        "subject_ids": [str(v) for v in subject_ids],
        "level_ids": [str(v) for v in level_ids],
        "branch_ids": [str(v) for v in branch_ids],
        "assignments": [
            {"class_id": str(a["class_id"]), "subject_id": str(a["subject_id"]) if a.get("subject_id") else None} for a in assignments
        ],
        "iat": now,
        "exp": now + STAFF_ONBOARDING_TTL,
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def _read_staff_onboarding_token(token: str) -> dict:
    claims = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    if claims.get("typ") != "staff-onboarding":
        raise JWTError("Invalid onboarding token type")
    return claims


def _consume_invitation_and_create_account(
    db: Session,
    *,
    invitation: InvitationCode,
    email: str,
    full_name: str,
    password: str,
    role: Role,
    specialization_subject: Subject | None,
    validated_assignments: list[tuple[UUID, UUID]],
) -> User:
    """Atomically create the staff account, save teaching assignments and
    consume the single-use invitation. Called only after OTP verification."""
    user = User(email=email, full_name=full_name.strip(), password_hash=hash_password(password), role=role, email_verified=True)
    db.add(user)
    db.flush()

    if role.name == RoleName.ADMIN.value:
        db.add(Administrator(user_id=user.id, title="Institution Director"))
    elif role.name == RoleName.TEACHER.value:
        teacher = Teacher(
            user_id=user.id,
            employee_number=f"T-{user.id.hex[:10].upper()}",
            specialization_subject_id=specialization_subject.id if specialization_subject else None,
        )
        db.add(teacher)
        db.flush()
        for subject_id, class_id in validated_assignments:
            db.add(TeacherSubject(teacher_id=teacher.id, subject_id=subject_id, class_id=class_id))

    # Single-use enforcement: consume atomically with account creation.
    invitation.used_at = datetime.now(timezone.utc)
    invitation.used_by_id = user.id
    invitation.status = "used"
    db.add(invitation)
    db.flush()
    return user


@router.post("/redeem", response_model=OtpRequiredOut)
def redeem_invitation(
    payload: InvitationRedeem,
    request: Request,
    db: Session = Depends(get_db),
) -> OtpRequiredOut:
    """Phase 1 of staff onboarding: validate the invitation and the teaching
    assignments WITHOUT consuming the invitation, then email an OTP to the
    invited address. Account creation happens only in /redeem/verify after
    the code is verified — a failed verification never consumes or reassigns
    the invitation."""
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")

    code_hash = _hash_code(payload.code.strip())
    # SELECT ... FOR UPDATE pins the invitation row so two concurrent
    # redemptions of the same code cannot both pass the single-use check.
    invitation = db.scalar(select(InvitationCode).where(InvitationCode.code_hash == code_hash).with_for_update())
    if not invitation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid invitation code")
    if _resolve_status(invitation) != "active":
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="This invitation code is no longer usable")

    role = db.scalar(select(Role).where(Role.name == invitation.authorized_role))
    if not role:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Role configuration error")

    # Validate subjects/levels/branches/assignments against the database.
    specialization_subject, subjects_by_id, validated_assignments, declared_levels = _validate_redeem_payload(db, payload, role)
    requested_subject_ids = list(payload.subject_ids)
    if payload.subject_id is not None and payload.subject_id not in requested_subject_ids:
        requested_subject_ids.append(payload.subject_id)

    # Email verification: the OTP goes to the invited address. The invitation
    # stays untouched until the code verifies.
    try:
        _challenge, otp_code = otp_service.issue_otp(
            db, email=email, purpose=otp_service.PURPOSE_STAFF_ONBOARDING, ip_address=request.client.host if request.client else None
        )
        try:
            email_service.send_otp_email(db, email=email, code=otp_code, purpose=otp_service.PURPOSE_STAFF_ONBOARDING)
            db.commit()
        except email_service.EmailDeliveryError:
            db.rollback()
            if settings.is_production:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Verification email could not be sent. Please try again later.",
                )
            db.commit()
    except otp_service.OtpError as error:
        db.rollback()
        from fastapi.responses import JSONResponse

        return _otp_error_response(error)

    pending_token = _create_staff_onboarding_token(
        invitation_id=invitation.id,
        email=email,
        full_name=payload.full_name,
        subject_ids=requested_subject_ids,
        level_ids=sorted(declared_levels),
        branch_ids=sorted(set(payload.branch_ids)),
        assignments=[{"class_id": klass_id, "subject_id": subject_id} for subject_id, klass_id in validated_assignments],
    )
    return OtpRequiredOut(email=email, pending_token=pending_token)


@router.post("/redeem/verify", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
def redeem_verify_invitation(
    payload: StaffOnboardingVerify,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenPair:
    """Phase 2 of staff onboarding: verify the emailed OTP, then atomically
    create the account, save the approved assignments and consume the
    invitation. The granted role always comes from the invitation row."""
    try:
        claims = _read_staff_onboarding_token(payload.pending_token)
    except JWTError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired onboarding session") from exc

    email = claims["email"]
    invitation = db.get(InvitationCode, UUID(claims["invitation_id"]))
    if not invitation:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Onboarding session is no longer valid")

    try:
        otp_service.verify_otp(db, email=email, purpose=otp_service.PURPOSE_STAFF_ONBOARDING, code=payload.code)
    except otp_service.OtpError as error:
        db.rollback()
        from fastapi.responses import JSONResponse

        return _otp_error_response(error)

    # Re-validate the invitation inside a locked transaction: it must still
    # be active (never consumed by a concurrent redemption) and the email
    # must still be free.
    locked = db.scalar(
        select(InvitationCode).where(InvitationCode.id == invitation.id).with_for_update()
    )
    if locked is None or _resolve_status(locked) != "active":
        db.rollback()
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="This invitation code is no longer usable")
    if db.scalar(select(User).where(User.email == email)):
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")

    role = db.scalar(select(Role).where(Role.name == locked.authorized_role))
    if not role:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Role configuration error")

    # Re-validate the assignments from the database (state may have changed
    # since phase 1) using the same rules as the invitation payload. The
    # assignment spec comes from the signed token — never from the client.
    redeem_payload = InvitationRedeem(
        code=payload.pending_token,  # unused in validation; the invitation is already located
        full_name=claims["full_name"],
        email=email,
        password=payload.password,
        subject_ids=[UUID(v) for v in claims.get("subject_ids", [])],
        level_ids=[UUID(v) for v in claims.get("level_ids", [])],
        branch_ids=[UUID(v) for v in claims.get("branch_ids", [])],
        assignments=[AssignmentRequest(**a) for a in claims.get("assignments", [])],
    )
    specialization_subject, _subjects, validated_assignments, _levels = _validate_redeem_payload(db, redeem_payload, role)

    user = _consume_invitation_and_create_account(
        db,
        invitation=locked,
        email=email,
        full_name=claims["full_name"],
        password=payload.password,
        role=role,
        specialization_subject=specialization_subject,
        validated_assignments=validated_assignments,
    )
    record_audit(db, user, "auth.invitation_redeemed", "user", str(user.id), request.client.host if request.client else None)
    db.commit()
    db.refresh(user)

    return TokenPair(
        access_token=create_token(user.id, user.role.name, timedelta(minutes=settings.access_token_expire_minutes)),
        refresh_token=create_token(user.id, user.role.name, timedelta(days=settings.refresh_token_expire_days), refresh=True),
    )


def _otp_error_response(error: otp_service.OtpError):
    """Safe OTP failure mapping (same contract as the auth router)."""
    from fastapi.responses import JSONResponse

    detail = {
        "invalid": "Invalid verification code",
        "expired": "This verification code has expired. Request a new one.",
        "used": "This verification code has already been used. Request a new one.",
        "too_many_attempts": "Too many incorrect attempts. Request a new code.",
        "limit_reached": "Too many code requests. Please try again later.",
        "cooldown": "Please wait before requesting another code.",
        "invalid_purpose": "Unsupported verification purpose",
    }.get(error.reason, "Verification failed")
    headers = {"Retry-After": str(error.retry_after)} if error.retry_after else None
    return JSONResponse(status_code=error.status_code, content={"detail": detail, "reason": error.reason}, headers=headers)


# Self-registration guard: ensure public register stays limited to safe roles.
assert set(REDEEMABLE_ROLES).isdisjoint({RoleName.SUPER_ADMIN}), "invitation codes must never grant SUPER_ADMIN"
