import { useState } from "react";
import { Link } from "react-router-dom";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft } from "lucide-react";
import { ApiError } from "../../api/client";
import { authApi } from "../../api/endpoints";
import { useAuth } from "../../contexts/AuthContext";
import { useI18n } from "../../contexts/I18nContext";
import { Button } from "../../components/ui/Button";
import { Field, Input } from "../../components/ui/Input";
import { AuthShell, BackToHomeLink } from "./AuthShell";
import { OtpVerificationForm, otpErrorFromApiError, type OtpReason } from "./OtpVerificationForm";

const forgotSchema = z.object({ email: z.string().email("form.invalidEmail") });
type ForgotForm = z.infer<typeof forgotSchema>;

const resetSchema = z
  .object({
    new_password: z.string().min(8, "form.passwordMin"),
    confirm: z.string().min(8, "form.passwordMin")
  })
  .refine((values) => values.new_password === values.confirm, {
    message: "auth.passwordMismatch",
    path: ["confirm"]
  });
type ResetForm = z.infer<typeof resetSchema>;

type Step = "email" | "code";

export function ForgotPasswordPage() {
  const { t } = useI18n();
  const { resetPassword } = useAuth();
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState<Step>("email");
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [otpError, setOtpError] = useState<{ message: string; reason?: OtpReason } | null>(null);

  const forgotForm = useForm<ForgotForm>({ resolver: zodResolver(forgotSchema) });
  const resetForm = useForm<ResetForm>({ resolver: zodResolver(resetSchema) });

  async function onForgot(values: ForgotForm) {
    setBusy(true);
    setError(null);
    try {
      // Triggers the OTP email. Always advance to the code step (no account
      // enumeration) regardless of whether the email has an account.
      await authApi.forgotPassword(values.email);
      setEmail(values.email);
      setStep("code");
    } catch {
      setError(t("state.error.body"));
    } finally {
      setBusy(false);
    }
  }

  async function onVerifyOtp(code: string) {
    setBusy(true);
    setOtpError(null);
    setError(null);
    try {
      // The backend verifies the OTP, resets the password and returns a token
      // pair — so a successful reset signs the user in and redirects to their
      // dashboard. No separate login step.
      await resetPassword(email, code, resetForm.getValues("new_password"));
    } catch (error) {
      // Never sign in on failure — surface the real, safe error instead.
      if (error instanceof ApiError) {
        setOtpError(otpErrorFromApiError((key) => t(key), error));
      } else {
        setOtpError({ message: t("state.error.body") });
      }
    } finally {
      setBusy(false);
    }
  }

  async function onResend() {
    setBusy(true);
    setError(null);
    try {
      // Re-request a code (the backend enforces the 60s cooldown and the
      // issuance limit). The new code replaces the previous one.
      await authApi.forgotPassword(email);
    } catch {
      setError(t("state.error.body"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell>
      <BackToHomeLink />

      <h2 className="text-2xl font-semibold text-heading">{t("auth.forgotTitle")}</h2>

      {step === "code" ? (
        <div className="mt-8 space-y-4">
          <ResetFields resetForm={resetForm} />
          <OtpVerificationForm
            email={email}
            actionLabel={t("otp.verifyAndReset")}
            onSubmit={onVerifyOtp}
            onResend={() => void onResend()}
            busy={busy}
            error={otpError}
            ttlSeconds={300}
            resendCooldownSeconds={60}
            submitDisabled={!resetForm.formState.isValid}
          />
        </div>
      ) : (
        <form onSubmit={forgotForm.handleSubmit(onForgot)} className="mt-8 space-y-4" noValidate>
          <Field label={t("form.email")} htmlFor="forgot-email" error={t(forgotForm.formState.errors.email?.message ?? "")}>
            <Input id="forgot-email" type="email" autoComplete="email" {...forgotForm.register("email")} />
          </Field>
          {error ? (
            <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
              {error}
            </p>
          ) : null}
          <Button type="submit" size="lg" loading={busy} className="w-full justify-center">
            {t("auth.forgotSubmit")}
          </Button>
        </form>
      )}

      <div className="mt-6 flex flex-col gap-3 text-sm font-medium text-accent">
        {step !== "email" ? (
          <button type="button" className="focus-ring inline-flex items-center gap-2 hover:underline" onClick={() => setStep("email")}>
            <ArrowLeft className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
            {t("common.back")}
          </button>
        ) : null}
        <Link to="/login" className="focus-ring hover:underline">
          {t("auth.tab.signIn")}
        </Link>
        <Link to="/register" className="focus-ring hover:underline">
          {t("auth.tab.signUp")}
        </Link>
      </div>
    </AuthShell>
  );
}

function ResetFields({ resetForm }: { resetForm: ReturnType<typeof useForm<ResetForm>> }) {
  const { t } = useI18n();
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t("settings.newPassword")} htmlFor="reset-password" error={t(resetForm.formState.errors.new_password?.message ?? "")}>
        <Input id="reset-password" type="password" autoComplete="new-password" {...resetForm.register("new_password")} />
      </Field>
      <Field label={t("settings.confirmNewPassword")} htmlFor="reset-confirm" error={t(resetForm.formState.errors.confirm?.message ?? "")}>
        <Input id="reset-confirm" type="password" autoComplete="new-password" {...resetForm.register("confirm")} />
      </Field>
    </div>
  );
}
