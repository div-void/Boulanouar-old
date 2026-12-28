from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class LoginChallengeOut(BaseModel):
    """Returned by /auth/login when the account has 2FA enabled. Carries a
    short-lived challenge token; a real token pair is only issued after the
    second factor is verified via /auth/2fa/verify or /auth/2fa/recovery."""
    requires_2fa: bool = True
    challenge: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=180)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    requested_role: Literal["USER", "STUDENT", "PARENT"] = "USER"
    # Optional class enrollment for self-registered students. When supplied,
    # the backend validates that the level and class exist, are compatible,
    # and belong to the active academic year before storing the enrollment.
    level_id: UUID | None = None
    class_id: UUID | None = None
    # Required when the selected level has requires_branch=True; must match
    # the class's own branch. Validated server-side.
    branch_id: UUID | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class OAuthStatusOut(BaseModel):
    configured: bool


class OtpRequiredOut(BaseModel):
    """Returned when the backend validated the input and sent an email OTP:
    the account is NOT created yet — the caller must complete verification
    with the matching /auth/*/verify endpoint. `pending_token` is a short-lived
    signed handle binding the pending operation to the verified email."""
    status: str = "otp_required"
    email: str
    pending_token: str | None = None


class MessageOut(BaseModel):
    status: str = "ok"


class UserOut(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str
    role: str
    institution: str | None = None


class ContactCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=40)
    subject: str = Field(min_length=2, max_length=180)
    message: str = Field(min_length=10, max_length=4000)


class RegistrationCreate(BaseModel):
    student_full_name: str = Field(min_length=2, max_length=180)
    date_of_birth: str = Field(min_length=10, max_length=10)
    parent_full_name: str = Field(min_length=2, max_length=180)
    desired_level: str = Field(min_length=2, max_length=120)
    previous_school: str | None = Field(default=None, max_length=180)
    phone: str = Field(min_length=6, max_length=40)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=500)


class NotificationCreate(BaseModel):
    """Admin/manager broadcast to a role, a specific user, or one class."""
    target_role: str | None = Field(default=None, pattern="^(USER|STUDENT|PARENT|TEACHER|ADMIN|SUPER_ADMIN)$")
    user_id: UUID | None = None
    target_class_id: UUID | None = None
    type: str = Field(default="info", max_length=40)
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=2, max_length=2000)


# ---------------------------------------------------------------------------
# Two-factor authentication (TOTP)
# ---------------------------------------------------------------------------


class TOTPStatusOut(BaseModel):
    enabled: bool
    has_recovery_codes: bool
    totp_enabled_at: datetime | None = None


class TOTPSetupOut(BaseModel):
    provisioning_uri: str
    secret: str
    enabled: bool = False


class TOTPCodeIn(BaseModel):
    """A single 6-digit authenticator code (setup verification, disable, re-auth)."""
    code: str = Field(min_length=4, max_length=12)


class TOTPEnableIn(TOTPCodeIn):
    pass


class RecoveryCodesOut(BaseModel):
    codes: list[str]


class TOTPVerifyLoginIn(BaseModel):
    """Complete a password+2FA login using the short-lived challenge."""
    challenge: str
    code: str = Field(min_length=4, max_length=12)


class TOTPRecoveryLoginIn(BaseModel):
    """Complete a password+2FA login using a one-time recovery code."""
    challenge: str
    recovery_code: str = Field(min_length=8, max_length=32)


class TOTPDisableIn(BaseModel):
    """Disable 2FA with strong re-authentication: password + current TOTP."""
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=4, max_length=12)


class TOTPRegenRecoveryIn(BaseModel):
    """Regenerate recovery codes with strong re-authentication."""
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=4, max_length=12)
