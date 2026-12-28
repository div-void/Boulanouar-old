import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { useI18n } from "../../contexts/I18nContext";
import { Button } from "../../components/ui/Button";

/**
 * Polished mobile-first email OTP verification.
 *
 * - Six individual digit inputs (Android numeric keyboard, auto-advance,
 *   backspace-to-previous, paste support).
 * - Live expiry countdown (usability only — the backend is authoritative).
 * - Resend disabled for the cooldown window, then one click.
 * - Safe, specific feedback per backend reason (invalid/expired/used/
 *   too_many_attempts/limit_reached/cooldown).
 * - RTL-aware layout with an LTR code row; full keyboard accessibility.
 *
 * The component never displays the code and never claims success before the
 * backend confirms verification.
 */

export type OtpReason =
  | "invalid"
  | "expired"
  | "used"
  | "too_many_attempts"
  | "limit_reached"
  | "cooldown"
  | "invalid_purpose";

const CODE_LENGTH = 6;

function formatCountdown(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${seconds.toString().padStart(2, "0")}`;
}

// Mask the address just enough to show where the code went without exposing
// the full personal data (e.g. "j***@example.com").
function maskEmail(email: string): string {
  const [local, domain] = email.split("@");
  if (!domain) return "***";
  const head = local.slice(0, 1);
  return `${head}${"•".repeat(Math.max(2, Math.min(5, local.length - 1)))}@${domain}`;
}

export function OtpVerificationForm({
  email,
  actionLabel,
  onSubmit,
  onResend,
  busy,
  error,
  ttlSeconds,
  resendCooldownSeconds = 60,
  resendBusy = false,
  submitDisabled = false
}: {
  email: string;
  actionLabel: string;
  onSubmit: (code: string) => Promise<void>;
  onResend: () => void;
  busy: boolean;
  error: { message: string; reason?: OtpReason } | null;
  ttlSeconds: number;
  resendCooldownSeconds?: number;
  resendBusy?: boolean;
  /** Extra gate for the primary submit (e.g. an invalid new-password field on
   *  the reset form). Keeps the generic OTP form reusable. */
  submitDisabled?: boolean;
}) {
  const { t } = useI18n();
  // Single controlled input holding the complete code. This is the robust
  // approach: one source of truth, no per-box focus races, and the full code
  // is always submitted. Styled with wide letter-spacing to read as an OTP.
  const [code, setCode] = useState("");
  const [remaining, setRemaining] = useState(ttlSeconds);
  const [resendIn, setResendIn] = useState(resendCooldownSeconds);
  const inputRef = useRef<HTMLInputElement | null>(null);

  // Expiry countdown — purely informational; the backend enforces the TTL.
  useEffect(() => {
    if (remaining <= 0) return;
    const timer = window.setTimeout(() => setRemaining((value) => Math.max(0, value - 1)), 1000);
    return () => window.clearTimeout(timer);
  }, [remaining]);

  // Resend cooldown countdown.
  useEffect(() => {
    if (resendIn <= 0) return;
    const timer = window.setTimeout(() => setResendIn((value) => Math.max(0, value - 1)), 1000);
    return () => window.clearTimeout(timer);
  }, [resendIn]);

  // Focus the input whenever the code is cleared (e.g. after a failed attempt
  // the user can immediately retype).
  useEffect(() => {
    if (code === "") {
      inputRef.current?.focus();
    }
  }, [code]);

  const expired = remaining <= 0;

  function handleChange(event: React.ChangeEvent<HTMLInputElement>) {
    setCode(event.target.value.replace(/\D/g, "").slice(0, CODE_LENGTH));
  }

  function handlePaste(event: React.ClipboardEvent<HTMLInputElement>) {
    event.preventDefault();
    const pasted = event.clipboardData.getData("text").replace(/\D/g, "").slice(0, CODE_LENGTH);
    setCode(pasted);
    if (pasted.length === CODE_LENGTH) {
      void submitComplete(pasted);
    }
  }

  async function submitComplete(value: string) {
    if (value.length !== CODE_LENGTH || busy) return;
    await onSubmit(value);
  }

  const resendDisabled = resendIn > 0 || resendBusy;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold text-heading">{t("otp.title")}</h2>
        <p className="mt-1 text-sm text-muted">{t("otp.sentTo", { email: maskEmail(email) })}</p>
      </div>

      <div className="flex items-center justify-between rounded-md border border-line bg-surface px-3 py-2.5" dir="ltr">
        <span className="text-xs font-medium uppercase tracking-wide text-muted">{t("otp.expiresIn")}</span>
        <span
          className={`font-mono text-sm font-semibold tabular-nums ${expired ? "text-clay" : "text-heading"}`}
          role="timer"
          aria-live="polite"
        >
          {formatCountdown(remaining)}
        </span>
      </div>

      <div>
        <label className="mb-2 block text-sm font-medium text-heading" htmlFor="otp-code-input">
          {t("otp.codeLabel")}
        </label>
        <input
          ref={inputRef}
          id="otp-code-input"
          type="text"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]*"
          maxLength={CODE_LENGTH}
          value={code}
          aria-label={t("otp.codeLabel")}
          disabled={busy || expired}
          onChange={handleChange}
          onPaste={handlePaste}
          className={`h-12 w-full rounded-md border bg-surface text-center text-2xl font-semibold text-heading focus-ring disabled:opacity-50 ${
            error ? "border-clay" : "border-line"
          }`}
          style={{ letterSpacing: "0.55em", paddingInlineStart: "0.55em" }}
        />
        <p className="mt-1.5 text-xs text-muted">{t("otp.hint")}</p>
      </div>

      {error ? (
        <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
          {error.message}
        </p>
      ) : null}

      <Button
        type="button"
        size="lg"
        loading={busy}
        disabled={code.length !== CODE_LENGTH || expired || submitDisabled}
        onClick={() => void submitComplete(code)}
        className="w-full justify-center"
      >
        {actionLabel}
      </Button>

      <div className="flex flex-col items-center gap-1 text-center">
        <button
          type="button"
          onClick={onResend}
          disabled={resendDisabled}
          className="focus-ring text-sm font-medium text-accent hover:underline disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:no-underline"
        >
          {resendIn > 0 ? t("otp.resendIn", { seconds: resendIn }) : t("otp.resend")}
        </button>
        <p className="text-xs text-muted">{t("otp.resendHint")}</p>
      </div>
    </div>
  );
}

/** Map a backend OTP failure to a localized message (never a raw key). */
export function otpErrorMessage(t: (key: string) => string, reason?: OtpReason): string {
  switch (reason) {
    case "expired":
      return t("otp.errorExpired");
    case "used":
      return t("otp.errorUsed");
    case "too_many_attempts":
      return t("otp.errorTooManyAttempts");
    case "limit_reached":
      return t("otp.errorLimitReached");
    case "cooldown":
      return t("otp.errorCooldown");
    default:
      return t("otp.errorInvalid");
  }
}

export function otpErrorFromApiError(t: (key: string) => string, error: ApiError): { message: string; reason?: OtpReason } {
  // A 422 is a request-validation failure (e.g. a missing/short new password on
  // the reset form) — NOT an OTP problem. Surface the real field error as-is;
  // mapping it to "Invalid verification code" would misdirect the user into
  // re-requesting codes that are actually valid.
  if (error.status === 422) {
    return { message: error.message, reason: undefined };
  }
  let reason: OtpReason | undefined;
  try {
    const body = JSON.parse(error.message) as { reason?: OtpReason };
    if (body.reason) reason = body.reason;
  } catch {
    // ApiError.message is not JSON — fall through to the generic message.
  }
  // The client wraps backend details as plain text; try the localized map by
  // matching known detail text, otherwise use the safe generic message.
  const known: Record<string, OtpReason> = {
    "Invalid verification code": "invalid",
    "This verification code has expired. Request a new one.": "expired",
    "This verification code has already been used. Request a new one.": "used",
    "Too many incorrect attempts. Request a new code.": "too_many_attempts",
    "Too many code requests. Please try again later.": "limit_reached",
    "Please wait before requesting another code.": "cooldown",
  };
  if (!reason && known[error.message]) reason = known[error.message];
  return { message: otpErrorMessage(t, reason), reason };
}
