"""Transactional email delivery via Brevo SMTP.

Single provider, clean interface: `send_email` submits a multipart
(text + HTML) message through Brevo's SMTP relay using Python's standard
library `smtplib` — no Node service, no second email subsystem, and no extra
dependency. The OTP / verification templates below carry the institution name
and both HTML and plain-text variants.

Safety rules enforced here:
  * SMTP credentials are used only for the SMTP login and are never logged,
    returned, or included in error details.
  * OTP codes are never logged. In development without a configured provider
    the send is skipped (logged metadata only).
  * In production, a missing provider configuration or a delivery failure
    raises EmailDeliveryError so callers fail securely instead of silently
    skipping verification email.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import SiteSettings

logger = logging.getLogger(__name__)

SMTP_TIMEOUT_SECONDS = 10.0


class EmailDeliveryError(Exception):
    """Provider/configuration failure. The message is safe for logs; public
    responses map it to a generic 'try again later' detail."""


def institution_name(db: Session | None = None) -> str:
    """Official institution name from site settings (fallback to the config)."""
    if db is not None:
        from sqlalchemy import select

        site = db.scalar(select(SiteSettings).limit(1))
        if site is not None and site.institution_name:
            return site.institution_name
    return settings.smtp_from_name or "ثانوية الحسين بولانوار التأهلية"


def _purpose_label(purpose: str) -> str:
    labels = {
        "registration": "account registration",
        "staff_onboarding": "staff onboarding",
        "student_onboarding": "student onboarding",
        "password_reset": "password reset",
        "email_change": "email address change",
    }
    return labels.get(purpose, "account verification")


def _otp_email_content(institution: str, code: str, purpose: str, ttl_minutes: int) -> tuple[str, str]:
    """Build (html, plain) for an OTP message. Both variants carry the
    institution name, the code, its purpose and its exact expiry window."""
    action = _purpose_label(purpose)
    plain = (
        f"{institution}\n\n"
        f"Your verification code for {action} is:\n\n"
        f"{code}\n\n"
        f"This code expires in {ttl_minutes} minutes and can be used only once. "
        f"If you did not request this code, you can ignore this email.\n"
    )
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{institution}</title>
</head>
<body style="margin:0;padding:0;background-color:#f6f7f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f6f7f9;padding:32px 16px;">
    <tr><td align="center">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background-color:#ffffff;border-radius:12px;padding:32px 28px;border:1px solid #e7e9ee;">
        <tr><td style="font-size:18px;font-weight:600;color:#1a2233;padding-bottom:6px;">{institution}</td></tr>
        <tr><td style="font-size:14px;color:#5b6472;padding-bottom:20px;">Verification code — {action}</td></tr>
        <tr><td style="font-size:15px;color:#1a2233;padding-bottom:16px;">Your verification code is:</td></tr>
        <tr><td align="center" style="padding:14px 0 20px;">
          <span style="display:inline-block;font-size:30px;font-weight:700;letter-spacing:8px;color:#1a2233;background-color:#f2f4f8;border:1px solid #e7e9ee;border-radius:8px;padding:14px 22px;direction:ltr;">{code}</span>
        </td></tr>
        <tr><td style="font-size:14px;color:#5b6472;padding-bottom:12px;">
          This code expires in {ttl_minutes} minutes and can be used only once.
        </td></tr>
        <tr><td style="font-size:13px;color:#8a93a3;">
          If you did not request this code, you can ignore this email.
        </td></tr>
      </table>
      <p style="font-size:12px;color:#8a93a3;margin:16px 0 0;">&copy; {institution}. Automated message — please do not reply.</p>
    </td></tr>
  </table>
</body>
</html>"""
    return html, plain


def _smtp_configured() -> bool:
    """True only when every value needed for authenticated SMTP is present."""
    return bool(
        settings.smtp_host
        and settings.smtp_username
        and settings.smtp_password
        and settings.smtp_from_email
        and 0 < settings.smtp_port < 65536
    )


def send_email(*, to: str, subject: str, html: str, plain: str) -> str:
    """Send one transactional email through Brevo's SMTP relay.

    Returns the generated Message-ID on success. Raises EmailDeliveryError on
    missing configuration (production), timeout, authentication failure,
    rejected recipient/sender, or any other SMTP failure. Never logs message
    content or credentials.
    """
    if not _smtp_configured():
        if settings.is_production:
            raise EmailDeliveryError("email provider is not configured")
        # Safe development mode: no real email is sent and nothing sensitive
        # is logged — only metadata needed to debug delivery wiring.
        logger.info(
            "email skipped (dev mode, SMTP is not configured): to=%s subject=%r",
            to,
            subject,
        )
        return "dev-skipped"

    message = EmailMessage()
    message["From"] = formataddr((settings.smtp_from_name or "ثانوية الحسين بولانوار التأهلية", settings.smtp_from_email))
    message["To"] = to
    message["Subject"] = subject
    message["Message-ID"] = make_msgid()
    message.set_content(plain)
    message.add_alternative(html, subtype="html")

    try:
        if settings.smtp_port == 465:
            smtp = smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=SMTP_TIMEOUT_SECONDS,
                context=ssl.create_default_context(),
            )
        else:
            smtp = smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=SMTP_TIMEOUT_SECONDS,
            )

        with smtp:
            smtp.ehlo()
            if settings.smtp_port != 465:
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(message)
    except (smtplib.SMTPAuthenticationError, smtplib.SMTPNotSupportedError) as exc:
        raise EmailDeliveryError("provider authentication or TLS negotiation failed") from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise EmailDeliveryError("recipient rejected") from exc
    except smtplib.SMTPSenderRefused as exc:
        raise EmailDeliveryError("sender rejected") from exc
    except TimeoutError as exc:
        raise EmailDeliveryError("provider timeout") from exc
    except (smtplib.SMTPException, OSError) as exc:
        # Provider responses may echo request metadata — keep only the
        # exception class for logs; never forward provider bodies to clients.
        raise EmailDeliveryError(f"provider request failed: {type(exc).__name__}") from exc

    return str(message["Message-ID"])


def send_otp_email(db: Session, *, email: str, code: str, purpose: str, ttl_seconds: int | None = None) -> str:
    """Deliver a purpose-bound OTP email with the institution branding."""
    ttl = ttl_seconds if ttl_seconds is not None else settings.otp_ttl_seconds
    ttl_minutes = max(1, round(ttl / 60))
    institution = institution_name(db)
    html, plain = _otp_email_content(institution, code, purpose, ttl_minutes)
    subject = f"{institution} — your verification code"
    return send_email(to=email, subject=subject, html=html, plain=plain)
