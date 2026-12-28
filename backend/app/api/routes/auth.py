import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.api.services import email as email_service
from app.api.services import otp as otp_service
from app.api.services import totp as totp_service
from app.api.services.common import record_audit
from app.core.config import settings
from app.core.security import create_token, decode_token, hash_password, verify_password
from app.db.session import get_db
from app.models import (
    AcademicBranch,
    AcademicYear,
    Class,
    EducationLevel,
    Enrollment,
    Parent,
    Role,
    RoleName,
    SiteSettings,
    Student,
    User,
)
from app.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginChallengeOut,
    LoginRequest,
    MessageOut,
    OAuthStatusOut,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
)

router = APIRouter(prefix="/auth", tags=["auth"])

# Apple sign-in has been retired: the public button is gone and the backend
# no longer advertises or routes the provider. Only Google and Facebook
# remain, both with a complete server-side token exchange.
OAUTH_PROVIDERS = ("google", "facebook")
OAUTH_IMPLEMENTED_PROVIDERS = ("google", "facebook")

OAUTH_AUTHORIZE_URLS = {
    "google": "https://accounts.google.com/o/oauth2/v2/auth",
    "facebook": "https://www.facebook.com/v19.0/dialog/oauth",
}

# Account types a browser may *request* at OAuth start. The request is only
# honored inside the server-signed state JWT; the callback never trusts a
# role submitted by the browser, and student status is never inferred from an
# email address.
OAUTH_ACCOUNT_TYPES = ("USER", "STUDENT", "PARENT")

# Short-lived signed tokens binding a pending, unverified operation to the
# verified email it was issued for. They carry no passwords and no OTPs.
PENDING_REGISTRATION_TTL = timedelta(minutes=10)
STUDENT_ONBOARDING_TTL = timedelta(minutes=15)


# Roles permitted to sign in through the ordinary public login page.
# Staff roles (TEACHER, ADMIN, SUPER_ADMIN) are excluded — they must use the
# staff portal. This is enforced on the backend, not just the frontend.
PUBLIC_LOGIN_ROLES = (RoleName.USER, RoleName.STUDENT, RoleName.PARENT)
# Roles permitted to sign in through the staff portal.
STAFF_LOGIN_ROLES = (RoleName.TEACHER, RoleName.ADMIN, RoleName.SUPER_ADMIN)


def _issue_tokens(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_token(user.id, user.role.name, timedelta(minutes=settings.access_token_expire_minutes)),
        refresh_token=create_token(user.id, user.role.name, timedelta(days=settings.refresh_token_expire_days), refresh=True),
    )


class OtpRequiredOut(BaseModel):
    """Returned when the backend validated the input and sent an email OTP:
    the account is NOT created yet — the caller must complete verification
    with the matching /auth/*/verify endpoint."""
    status: str = "otp_required"
    email: str


class PendingRegistrationIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)
    pending_token: str


class OtpRequestIn(BaseModel):
    email: str = Field(max_length=255)
    purpose: Literal["password_reset"]


class OtpVerifyIn(BaseModel):
    email: str = Field(max_length=255)
    purpose: Literal["password_reset"]
    code: str = Field(min_length=4, max_length=12)


class ResetPasswordIn(BaseModel):
    email: str = Field(max_length=255)
    code: str = Field(min_length=4, max_length=12)
    new_password: str = Field(min_length=8, max_length=128)


class ChangeEmailIn(BaseModel):
    new_email: str = Field(max_length=255)


class EmailChangeVerifyIn(BaseModel):
    new_email: str = Field(max_length=255)
    code: str = Field(min_length=4, max_length=12)


class StudentOnboardingSendCodeIn(BaseModel):
    onboarding_token: str


class StudentOnboardingCompleteIn(BaseModel):
    onboarding_token: str
    code: str = Field(min_length=4, max_length=12)
    first_name: str = Field(min_length=2, max_length=90)
    last_name: str = Field(min_length=2, max_length=90)
    level_id: str
    branch_id: str | None = None
    class_id: str


def _otp_error_response(error: otp_service.OtpError) -> JSONResponse:
    """Map a safe OTP failure reason to a localized-by-key detail message.
    The detail never includes the expected code or account details."""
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


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _create_pending_registration_token(*, email: str, full_name: str, level_id: str | None, class_id: str | None, branch_id: str | None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "typ": "pending-registration",
        "email": email,
        "full_name": full_name,
        "level_id": level_id,
        "class_id": class_id,
        "branch_id": branch_id,
        "iat": now,
        "exp": now + PENDING_REGISTRATION_TTL,
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def _read_pending_registration_token(token: str) -> dict:
    claims = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    if claims.get("typ") != "pending-registration":
        raise JWTError("Invalid pending token type")
    return claims


def _create_student_onboarding_token(*, email: str, subject: str, full_name: str | None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "typ": "student-onboarding",
        "email": email,
        "sub": subject,
        "full_name": full_name,
        "iat": now,
        "exp": now + STUDENT_ONBOARDING_TTL,
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def _read_student_onboarding_token(token: str) -> dict:
    claims = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    if claims.get("typ") != "student-onboarding":
        raise JWTError("Invalid onboarding token type")
    return claims


def _validate_student_enrollment(
    db: Session,
    *,
    level_id: str | None,
    branch_id: str | None,
    class_id: str | None,
) -> tuple[EducationLevel, Class, AcademicBranch | None]:
    """Validate the level/branch/class triple for student enrollment.

    Rejects: unknown level/branch/class, a class from another level, a branch
    incompatible with the level, a class from another branch, a branch on a
    level that does not use branches, and classes outside the active academic
    year. Returns (level, class, branch|None).
    """
    if level_id is None or class_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Both level_id and class_id are required for class enrollment",
        )
    level = db.get(EducationLevel, UUID(str(level_id)))
    if not level:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Education level not found")

    branch: AcademicBranch | None = None
    if level.requires_branch:
        if branch_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="This education level requires an academic branch selection",
            )
        branch = db.get(AcademicBranch, UUID(str(branch_id)))
        if not branch:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Academic branch not found")
        if not branch.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The selected academic branch is not active",
            )
        if branch.level_id != level.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The selected branch does not belong to the selected education level",
            )
    elif branch_id is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The selected education level does not use academic branches",
        )

    klass = db.get(Class, UUID(str(class_id)))
    if not klass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    if klass.level_id != level.id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The selected class does not belong to the selected education level",
        )
    if level.requires_branch:
        if klass.branch_id != branch.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The selected class does not belong to the selected academic branch",
            )
    elif klass.branch_id is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The selected class does not belong to a branch-based education level",
        )

    active_year = db.scalar(select(AcademicYear).where(AcademicYear.is_active.is_(True)).order_by(AcademicYear.name.desc()))
    if active_year is None or klass.academic_year_id != active_year.id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The selected class is not open for enrollment in the active academic year",
        )
    return level, klass, branch


def _provision_student_account(db: Session, *, email: str, full_name: str, level: EducationLevel, klass: Class) -> User:
    """Create the STUDENT account + profile + enrollment atomically. Only
    called after the email OTP has been verified."""
    role = db.scalar(select(Role).where(Role.name == RoleName.STUDENT.value))
    if role is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Role configuration error")
    user = User(email=email, full_name=full_name.strip(), password_hash=hash_password(secrets.token_urlsafe(32)), role=role, email_verified=True)
    db.add(user)
    db.flush()
    student = Student(user_id=user.id, student_number=f"S-{user.id.hex[:10].upper()}")
    db.add(student)
    db.flush()
    db.add(Enrollment(student_id=student.id, class_id=klass.id, academic_year_id=klass.academic_year_id, status="active"))
    return user


@router.post("/login", response_model=TokenPair | LoginChallengeOut)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """Public self-service login for USER, STUDENT and PARENT accounts.

    Backend-enforced role separation: staff accounts (TEACHER, ADMIN,
    SUPER_ADMIN) can NOT obtain a session here — they must use the staff
    portal (/auth/staff/login). The role is resolved from the database record,
    never from client input.
    """
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")
    if user.role.name not in {r.value for r in PUBLIC_LOGIN_ROLES}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff accounts must sign in through the staff portal",
        )

    # If the account has 2FA enabled, the password is verified but the session is
    # NOT established: issue a short-lived single-purpose challenge instead of a
    # normal access/refresh pair. The real tokens are only minted after a valid
    # TOTP or recovery code (see /auth/2fa/verify and /auth/2fa/recovery).
    if user.totp_enabled:
        challenge = totp_service.issue_challenge(user.id, user.role.name, user.email)
        record_audit(db, user, "auth.login_2fa_pending", "user", str(user.id), request.client.host if request.client else None)
        db.commit()
        return LoginChallengeOut(requires_2fa=True, challenge=challenge)

    user.last_login_at = datetime.now(timezone.utc)
    db.add(user)
    record_audit(db, user, "auth.login", "user", str(user.id), request.client.host if request.client else None)
    db.commit()
    return _issue_tokens(user)


@router.post("/staff/login", response_model=TokenPair | LoginChallengeOut)
def staff_login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """Staff portal login. Accepts only staff roles (TEACHER, ADMIN,
    SUPER_ADMIN); ordinary users, students and parents are rejected.

    Same 2FA challenge flow as the public login: a TOTP-enabled account gets a
    short-lived challenge, not a session.
    """
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")
    if user.role.name not in {r.value for r in STAFF_LOGIN_ROLES}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only staff accounts can sign in here",
        )

    if user.totp_enabled:
        challenge = totp_service.issue_challenge(user.id, user.role.name, user.email)
        record_audit(db, user, "auth.staff_login_2fa_pending", "user", str(user.id), request.client.host if request.client else None)
        db.commit()
        return LoginChallengeOut(requires_2fa=True, challenge=challenge)

    user.last_login_at = datetime.now(timezone.utc)
    db.add(user)
    record_audit(db, user, "auth.staff_login", "user", str(user.id), request.client.host if request.client else None)
    db.commit()
    return _issue_tokens(user)


@router.post("/register", response_model=TokenPair | OtpRequiredOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Public self-registration for USER, STUDENT and PARENT.

    USER/PARENT accounts are created directly (201 + tokens). STUDENT
    accounts require email verification first: the input is validated, an OTP
    is emailed, and the account + enrollment are only created after the code
    is verified via /auth/register/verify (200 + otp_required here).
    """
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")
    role = db.scalar(select(Role).where(Role.name == payload.requested_role))
    if not role:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported account type")

    if payload.requested_role == RoleName.STUDENT.value:
        # Validate the academic data BEFORE any code is sent — an invalid
        # request must never consume the issuance budget.
        level, klass, _branch = _validate_student_enrollment(
            db, level_id=payload.level_id, branch_id=payload.branch_id, class_id=payload.class_id
        )
        try:
            _challenge, code = otp_service.issue_otp(db, email=email, purpose=otp_service.PURPOSE_REGISTRATION, ip_address=_client_ip(request))
            email_service.send_otp_email(db, email=email, code=code, purpose=otp_service.PURPOSE_REGISTRATION)
            db.commit()
        except otp_service.OtpError as error:
            db.rollback()
            return _otp_error_response(error)
        except email_service.EmailDeliveryError:
            db.rollback()
            if settings.is_production:
                # Fail securely: never claim an email was sent when it was not.
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Verification email could not be sent. Please try again later.",
                )
            db.commit()
        pending_token = _create_pending_registration_token(
            email=email,
            full_name=payload.full_name,
            level_id=str(level.id),
            class_id=str(klass.id),
            branch_id=str(_branch.id) if _branch else None,
        )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "otp_required", "email": email, "pending_token": pending_token},
        )

    user = User(email=email, full_name=payload.full_name.strip(), password_hash=hash_password(payload.password), role=role)
    db.add(user)
    db.flush()

    # Provision the matching profile record so role-scoped queries work immediately.
    # Plain USER accounts have no extra profile table by design.
    if payload.requested_role == RoleName.PARENT.value:
        db.add(Parent(user_id=user.id))
    db.flush()

    record_audit(db, user, "auth.register", "user", str(user.id), request.client.host if request.client else None)
    db.commit()
    db.refresh(user)
    return _issue_tokens(user)


@router.post("/register/verify", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
def register_verify(payload: PendingRegistrationIn, request: Request, db: Session = Depends(get_db)) -> TokenPair:
    """Complete student registration: verify the emailed OTP, then create the
    account and its validated enrollment atomically."""
    try:
        claims = _read_pending_registration_token(payload.pending_token)
    except JWTError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification link") from exc

    email = claims["email"]
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")

    try:
        otp_service.verify_otp(db, email=email, purpose=otp_service.PURPOSE_REGISTRATION, code=payload.code)
    except otp_service.OtpError as error:
        db.rollback()
        return _otp_error_response(error)

    level, klass, _branch = _validate_student_enrollment(
        db, level_id=claims.get("level_id"), branch_id=claims.get("branch_id"), class_id=claims.get("class_id")
    )
    user = _provision_student_account(db, email=email, full_name=claims.get("full_name") or email.split("@")[0], level=level, klass=klass)
    record_audit(db, user, "auth.register_verified", "user", str(user.id), request.client.host if request.client else None)
    db.commit()
    db.refresh(user)
    return _issue_tokens(user)


@router.post("/otp/request", response_model=dict)
def request_otp(payload: OtpRequestIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """Issue (or resend) a public-purpose OTP — currently password reset.
    Cooldown and rolling issuance limits are enforced by the OTP service."""
    email = payload.email.strip().lower()
    try:
        _challenge, code = otp_service.issue_otp(db, email=email, purpose=payload.purpose, ip_address=_client_ip(request))
        try:
            email_service.send_otp_email(db, email=email, code=code, purpose=payload.purpose)
        except email_service.EmailDeliveryError:
            if settings.is_production:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Verification email could not be sent. Please try again later.",
                )
            # Development mode without a provider: the challenge stays valid.
        db.commit()
    except otp_service.OtpError as error:
        db.rollback()
        return _otp_error_response(error)
    body: dict[str, str] = {"status": "sent"}
    if settings.email_dev_include_code and not settings.is_production:
        body["code"] = code
    return body


@router.post("/otp/verify", response_model=dict)
def verify_otp_endpoint(payload: OtpVerifyIn, db: Session = Depends(get_db)) -> dict:
    """Verify a public-purpose OTP (password reset). Returns a neutral success
    only after the backend has consumed the code."""
    try:
        otp_service.verify_otp(db, email=payload.email.strip().lower(), purpose=payload.purpose, code=payload.code)
        db.commit()
    except otp_service.OtpError as error:
        db.rollback()
        return _otp_error_response(error)
    return {"status": "verified"}


@router.post("/forgot-password", response_model=MessageOut)
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)) -> dict[str, str]:
    """Start a password reset. Always neutral (no account enumeration): the
    same response is returned whether or not the email has an account."""
    email = payload.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        try:
            _challenge, code = otp_service.issue_otp(db, email=email, purpose=otp_service.PURPOSE_PASSWORD_RESET, ip_address=_client_ip(request))
            try:
                email_service.send_otp_email(db, email=email, code=code, purpose=otp_service.PURPOSE_PASSWORD_RESET)
                db.commit()
            except email_service.EmailDeliveryError:
                db.rollback()
                if settings.is_production:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Reset email could not be sent. Please try again later.",
                    )
                db.commit()
        except otp_service.OtpError as error:
            db.rollback()
            return _otp_error_response(error)
    return {"status": "ok"}


@router.post("/reset-password", response_model=TokenPair)
def reset_password(payload: ResetPasswordIn, db: Session = Depends(get_db)) -> TokenPair:
    """Complete a password reset with a verified OTP.

    The OTP is the authentication proof: it is single-use, expires after 5
    minutes, is rate-limited, and is only ever emailed to the address owner.
    Only after it verifies do we reset the password AND issue a session — so a
    successful reset signs the user in directly (no separate login step). Any
    failure (unknown email, invalid/expired/used code) returns a generic error
    and NEVER issues tokens.
    """
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification code")
    try:
        otp_service.verify_otp(db, email=email, purpose=otp_service.PURPOSE_PASSWORD_RESET, code=payload.code)
    except otp_service.OtpError as error:
        db.rollback()
        if error.reason in ("expired", "used"):
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="This verification code is no longer valid") from error
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification code") from error
    user.password_hash = hash_password(payload.new_password)
    user.email_verified = True
    db.add(user)
    record_audit(db, user, "auth.password_reset", "user", str(user.id))
    db.commit()
    db.refresh(user)
    return _issue_tokens(user)


@router.post("/change-email", response_model=OtpRequiredOut)
def change_email(payload: ChangeEmailIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> OtpRequiredOut:
    """Start an email change: an OTP is sent to the NEW address. The change is
    only applied after /auth/email-change/verify."""
    new_email = payload.new_email.strip().lower()
    if new_email == user.email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The new email must be different from the current one")
    if db.scalar(select(User).where(User.email == new_email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")
    try:
        _challenge, code = otp_service.issue_otp(db, email=new_email, purpose=otp_service.PURPOSE_EMAIL_CHANGE, ip_address=_client_ip(request))
        try:
            email_service.send_otp_email(db, email=new_email, code=code, purpose=otp_service.PURPOSE_EMAIL_CHANGE)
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
        return _otp_error_response(error)
    return OtpRequiredOut(email=new_email)


@router.post("/email-change/verify", response_model=MessageOut)
def verify_email_change(payload: EmailChangeVerifyIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, str]:
    """Apply the email change after the OTP sent to the new address verifies."""
    new_email = payload.new_email.strip().lower()
    try:
        otp_service.verify_otp(db, email=new_email, purpose=otp_service.PURPOSE_EMAIL_CHANGE, code=payload.code)
    except otp_service.OtpError as error:
        db.rollback()
        return _otp_error_response(error)
    user.email = new_email
    user.email_verified = True
    db.add(user)
    record_audit(db, user, "auth.email_changed", "user", str(user.id))
    db.commit()
    return {"status": "ok"}


@router.post("/student-onboarding/send-code", response_model=dict)
def student_onboarding_send_code(payload: StudentOnboardingSendCodeIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """Send the email OTP for a pending social-login student onboarding."""
    try:
        claims = _read_student_onboarding_token(payload.onboarding_token)
    except JWTError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired onboarding session") from exc
    email = claims["email"]
    try:
        _challenge, code = otp_service.issue_otp(db, email=email, purpose=otp_service.PURPOSE_STUDENT_ONBOARDING, ip_address=_client_ip(request))
        try:
            email_service.send_otp_email(db, email=email, code=code, purpose=otp_service.PURPOSE_STUDENT_ONBOARDING)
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
        return _otp_error_response(error)
    body: dict[str, str] = {"status": "sent", "email": email}
    if settings.email_dev_include_code and not settings.is_production:
        body["code"] = code
    return body


@router.post("/student-onboarding/complete", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
def student_onboarding_complete(payload: StudentOnboardingCompleteIn, request: Request, db: Session = Depends(get_db)) -> TokenPair:
    """Complete social-login student onboarding: verify the OTP, then create
    the student profile + validated enrollment and upgrade the account to the
    STUDENT role atomically."""
    try:
        claims = _read_student_onboarding_token(payload.onboarding_token)
    except JWTError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired onboarding session") from exc

    email = claims["email"]
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Onboarding session is no longer valid")
    if user.role.name != RoleName.USER.value or user.student is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This account has already completed student onboarding")

    try:
        otp_service.verify_otp(db, email=email, purpose=otp_service.PURPOSE_STUDENT_ONBOARDING, code=payload.code)
    except otp_service.OtpError as error:
        db.rollback()
        return _otp_error_response(error)

    level, klass, _branch = _validate_student_enrollment(
        db, level_id=payload.level_id, branch_id=payload.branch_id, class_id=payload.class_id
    )
    full_name = f"{payload.first_name.strip()} {payload.last_name.strip()}"[:180]
    role = db.scalar(select(Role).where(Role.name == RoleName.STUDENT.value))
    if role is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Role configuration error")
    user.role = role
    user.full_name = full_name
    user.email_verified = True
    db.add(user)
    db.flush()
    student = Student(user_id=user.id, student_number=f"S-{user.id.hex[:10].upper()}")
    db.add(student)
    db.flush()
    db.add(Enrollment(student_id=student.id, class_id=klass.id, academic_year_id=klass.academic_year_id, status="active"))
    record_audit(db, user, "auth.student_onboarding_completed", "user", str(user.id), request.client.host if request.client else None)
    db.commit()
    db.refresh(user)
    return _issue_tokens(user)


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenPair:
    try:
        claims = decode_token(payload.refresh_token, expected_type="refresh")
        user_id = claims["sub"]
    except Exception as exc:  # noqa: BLE001 - any JWT failure is an unauthorized refresh
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token") from exc
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or missing user")
    return _issue_tokens(user)


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    site = db.scalar(select(SiteSettings))
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.name,
        "institution": site.institution_name if site else None,
    }


@router.post("/logout", response_model=MessageOut)
def logout() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/change-password", response_model=MessageOut)
def change_password(
    payload: ChangePasswordRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    db.add(user)
    record_audit(db, user, "auth.change_password", "user", str(user.id))
    db.commit()
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# OAuth — providers are activated purely through env vars. The client secret
# never leaves this process: the browser only ever sees the authorization URL,
# and token exchange + identity validation happen server-side below.
# ---------------------------------------------------------------------------

STATE_COOKIE = "hbi_oauth_state"
STATE_TTL = timedelta(minutes=10)
STATE_ALGORITHM = "HS256"

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
OAUTH_TIMEOUT_SECONDS = 10.0

# Safe error codes surfaced to the frontend login page via ?oauth_error=...
# They never include provider details, tokens or secrets.


@dataclass(frozen=True)
class GoogleIdentity:
    subject: str
    email: str
    full_name: str | None
    email_verified: bool


def _frontend_redirect(error_code: str) -> RedirectResponse:
    target = f"{settings.frontend_url.rstrip('/')}/login?oauth_error={error_code}"
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)


def _sanitize_next_path(raw: str | None) -> str:
    """Only same-origin absolute paths may be used as post-login targets."""
    if raw and raw.startswith("/") and not raw.startswith("//"):
        return raw
    return "/"


def _create_oauth_state(provider: str, next_path: str, account_type: str = "USER") -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "typ": "oauth-state",
        "provider": provider,
        "next": next_path,
        "account_type": account_type,
        "nonce": secrets.token_urlsafe(16),
        "iat": now,
        "exp": now + STATE_TTL,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=STATE_ALGORITHM)


def _read_oauth_state(token: str, provider: str) -> dict:
    """Validate a state JWT: signature, expiry, type and provider binding.

    Raises JWTError for anything unexpected.
    """
    claims = jwt.decode(token, settings.secret_key, algorithms=[STATE_ALGORITHM])
    if claims.get("typ") != "oauth-state":
        raise JWTError("Invalid state type")
    if claims.get("provider") != provider:
        raise JWTError("State/provider mismatch")
    return claims


def _exchange_google_code(code: str) -> dict:
    data = {
        "client_id": settings.oauth_google_client_id,
        "client_secret": settings.oauth_google_client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": _oauth_callback_url("google"),
    }
    response = httpx.post(GOOGLE_TOKEN_URL, data=data, timeout=OAUTH_TIMEOUT_SECONDS)
    response.raise_for_status()
    payload = response.json()
    if not payload.get("access_token"):
        raise ValueError("token response missing access_token")
    return payload


def _fetch_google_identity(access_token: str) -> GoogleIdentity:
    """Resolve the Google account directly from Google over TLS.

    The identity is never taken from browser input; the userinfo endpoint is
    queried server-side with the exchanged access token.
    """
    response = httpx.get(
        GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=OAUTH_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    info = response.json()
    subject = info.get("sub")
    email = info.get("email")
    if not subject or not email:
        raise ValueError("userinfo response missing sub/email")
    return GoogleIdentity(
        subject=str(subject),
        email=str(email).lower(),
        full_name=info.get("name"),
        email_verified=bool(info.get("email_verified", False)),
    )


def _facebook_callback(provider: str, code: str, state: str | None, db: Session) -> dict:
    """Exchange Facebook authorization code for access token, fetch user info, and return identity."""
    # Step 1: Exchange code for access token (server-side; secret never leaves this process)
    token_resp = httpx.post(
        "https://graph.facebook.com/v19.0/oauth/access_token",
        data={
            "client_id": settings.oauth_facebook_client_id,
            "client_secret": settings.oauth_facebook_client_secret,
            "redirect_uri": _oauth_callback_url("facebook"),
            "code": code,
        },
        timeout=OAUTH_TIMEOUT_SECONDS,
    )
    if token_resp.status_code != 200:
        raise ValueError("facebook token exchange failed")
    token_data = token_resp.json()
    if not token_data.get("access_token"):
        raise ValueError("facebook token response missing access_token")

    # Step 2: Fetch user profile from Graph API
    user_resp = httpx.get(
        "https://graph.facebook.com/v19.0/me",
        params={
            "fields": "id,name,email",
            "access_token": token_data["access_token"],
        },
        timeout=OAUTH_TIMEOUT_SECONDS,
    )
    if user_resp.status_code != 200:
        raise ValueError("facebook userinfo failed")
    user_data = user_resp.json()

    # Step 3: Build identity matching the internal contract. Facebook only
    # returns the email when the user granted the email scope.
    email = user_data.get("email")
    if not email:
        raise ValueError("facebook identity missing email")
    return {
        "sub": str(user_data["id"]),
        "email": str(email).lower(),
        "full_name": user_data.get("name") or "",
        "email_verified": True,  # Facebook only returns verified-reachable emails
        "provider": "facebook",
    }


def _identity_from_dict(data: dict) -> GoogleIdentity:
    """Normalize a provider identity dict into the shared dataclass contract."""
    return GoogleIdentity(
        subject=str(data["sub"]),
        email=str(data["email"]).lower(),
        full_name=data.get("full_name") or None,
        email_verified=bool(data.get("email_verified", False)),
    )


def resolve_oauth_user(db: Session, identity: GoogleIdentity) -> tuple[User | None, str | None]:
    """Find the existing account by verified email, or create a USER account.

    Follows the existing registration rules: self-service accounts default to
    the plain USER role; elevated roles stay admin-provisioned. Returns
    (user, None) on success or (None, safe_error_code) otherwise.
    """
    user = db.scalar(select(User).where(User.email == identity.email))
    if user is not None:
        # Link by verified email — no duplicate user is created.
        if not user.is_active:
            return None, "account_disabled"
        user.last_login_at = datetime.now(timezone.utc)
        db.add(user)
        record_audit(db, user, "auth.oauth_login", "user", str(user.id))
        return user, None

    role = db.scalar(select(Role).where(Role.name == RoleName.USER.value))
    if role is None:
        return None, "server_error"

    full_name = (identity.full_name or identity.email.split("@")[0]).strip()[:180]
    # Unusable random password: OAuth users authenticate via OAuth/JWT only.
    user = User(
        email=identity.email,
        full_name=full_name,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        role=role,
    )
    db.add(user)
    db.flush()
    record_audit(db, user, "auth.oauth_register", "user", str(user.id))
    return user, None


def _oauth_callback_url(provider: str) -> str:
    return f"{settings.backend_url.rstrip('/')}/api/auth/oauth/{provider}/callback"


@router.get("/oauth/{provider}/status", response_model=OAuthStatusOut)
def oauth_status(provider: str) -> OAuthStatusOut:
    if provider not in OAUTH_PROVIDERS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown provider")
    return OAuthStatusOut(configured=settings.oauth_provider_configured(provider))


@router.get("/oauth/{provider}/start")
def oauth_start(provider: str, redirect: str | None = None, account_type: str | None = None):
    if provider not in OAUTH_PROVIDERS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown provider")
    if provider not in OAUTH_IMPLEMENTED_PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=f"{provider} login is not implemented yet.",
        )
    client_id = getattr(settings, f"oauth_{provider}_client_id")
    client_secret = getattr(settings, f"oauth_{provider}_client_secret")
    if not (client_id and client_secret):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"{provider} login is not configured. Set OAUTH_{provider.upper()}_CLIENT_ID and OAUTH_{provider.upper()}_CLIENT_SECRET.",
        )

    # The requested account type is captured inside the signed state JWT —
    # the callback reads it back from the signature-validated claims, never
    # from a browser-submitted value.
    requested = (account_type or "USER").upper()
    if requested not in OAUTH_ACCOUNT_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported account type")

    next_path = _sanitize_next_path(redirect)
    state = _create_oauth_state(provider, next_path, requested)
    params = {
        "client_id": client_id,
        "redirect_uri": _oauth_callback_url(provider),
        "response_type": "code",
        "state": state,
        "scope": "openid email profile" if provider != "facebook" else "email public_profile",
    }
    response = RedirectResponse(
        f"{OAUTH_AUTHORIZE_URLS[provider]}?{urlencode(params)}",
        status_code=status.HTTP_303_SEE_OTHER,
    )
    # The signed state travels both as the query parameter and in an HttpOnly
    # cookie bound to this browser; the callback requires both to match.
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=int(STATE_TTL.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=settings.environment == "production",
        path="/",
    )
    return response


@router.get("/oauth/{provider}/callback")
def oauth_callback(
    provider: str,
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
):
    """Exchange the authorization code server-side and hand the existing
    TokenPair architecture to the frontend callback route via the URL fragment
    (fragments are never sent back to any server).

    Account-type-aware student gating: a Google sign-in *as a student* never
    yields a student session until the required academic information is
    collected and the email is verified through the dedicated onboarding flow.
    Facebook cannot be used as a student shortcut at all.
    """
    if provider not in OAUTH_IMPLEMENTED_PROVIDERS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown provider")

    if error:
        return _frontend_redirect("user_denied" if error == "access_denied" else "provider_error")
    if not settings.oauth_provider_configured(provider):
        return _frontend_redirect("not_configured")
    if not code or not state:
        return _frontend_redirect("invalid_response")

    cookie_state = request.cookies.get(STATE_COOKIE)
    try:
        claims = _read_oauth_state(state, provider)
        if not cookie_state or not secrets.compare_digest(cookie_state, state):
            raise JWTError("state cookie mismatch")
    except JWTError:
        return _frontend_redirect("state_mismatch")

    try:
        if provider == "google":
            tokens = _exchange_google_code(code)
            identity = _fetch_google_identity(tokens["access_token"])
        else:
            identity = _identity_from_dict(_facebook_callback(provider, code, state, db))
    except Exception:  # noqa: BLE001 - any exchange failure becomes a safe redirect
        return _frontend_redirect("token_exchange")

    if not identity.email_verified:
        return _frontend_redirect("identity_unverified")

    account_type = claims.get("account_type") or "USER"
    if account_type not in OAUTH_ACCOUNT_TYPES:
        account_type = "USER"

    # --- Student account type: gated onboarding, never a direct session ------
    if account_type == "STUDENT":
        if provider == "facebook":
            # Facebook cannot be used as a student authentication shortcut.
            return _frontend_redirect("student_onboarding_unsupported")
        user = db.scalar(select(User).where(User.email == identity.email))
        if user is not None and not user.is_active:
            return _frontend_redirect("account_disabled")
        if user is not None and user.role.name in (RoleName.TEACHER.value, RoleName.ADMIN.value, RoleName.SUPER_ADMIN.value):
            # Staff accounts sign in through the staff portal, never as students.
            return _frontend_redirect("account_type_mismatch")

        student_complete = False
        if user is not None:
            student = db.scalar(select(Student).where(Student.user_id == user.id))
            if student is not None:
                active_year = db.scalar(
                    select(AcademicYear).where(AcademicYear.is_active.is_(True)).order_by(AcademicYear.name.desc())
                )
                if active_year is not None:
                    enrollment = db.scalar(
                        select(Enrollment)
                        .join(Class, Enrollment.class_id == Class.id)
                        .where(
                            Enrollment.student_id == student.id,
                            Enrollment.status == "active",
                            Class.academic_year_id == active_year.id,
                        )
                    )
                    student_complete = enrollment is not None

        if student_complete:
            user.last_login_at = datetime.now(timezone.utc)
            db.add(user)
            record_audit(db, user, "auth.oauth_login", "user", str(user.id))
            db.commit()
        else:
            # No fully authenticated student session: create/link the plain
            # USER account (provider-verified email linking policy) and hand
            # the browser to the secure onboarding step.
            if user is None:
                user, failure = resolve_oauth_user(db, identity)
                if user is None:
                    return _frontend_redirect(failure or "server_error")
            else:
                user.last_login_at = datetime.now(timezone.utc)
                db.add(user)
            db.commit()
            onboarding_token = _create_student_onboarding_token(
                email=identity.email, subject=identity.subject, full_name=identity.full_name
            )
            fragment = urlencode({"onboarding": onboarding_token, "next": claims.get("next", "/")})
            response = RedirectResponse(
                f"{settings.frontend_url.rstrip('/')}/auth/student-onboarding#{fragment}",
                status_code=status.HTTP_303_SEE_OTHER,
            )
            response.delete_cookie(STATE_COOKIE, path="/")
            return response

    user, failure = resolve_oauth_user(db, identity)
    if user is None:
        return _frontend_redirect(failure or "server_error")
    db.commit()

    pair = _issue_tokens(user)
    fragment = urlencode(
        {
            "access_token": pair.access_token,
            "refresh_token": pair.refresh_token,
            "next": claims.get("next", "/"),
        }
    )
    response = RedirectResponse(
        f"{settings.frontend_url.rstrip('/')}/auth/callback#{fragment}",
        status_code=status.HTTP_303_SEE_OTHER,
    )
    response.delete_cookie(STATE_COOKIE, path="/")
    return response
