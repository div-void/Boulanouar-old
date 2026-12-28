import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError } from "../../api/client";
import { homePathFor, toUiRole, useAuth } from "../../contexts/AuthContext";
import { useI18n } from "../../contexts/I18nContext";
import { Button } from "../../components/ui/Button";
import { Field, Input } from "../../components/ui/Input";
import { AuthShell, BackToHomeLink } from "./AuthShell";
import { TwoFactorLoginForm } from "./TwoFactorLoginForm";

const loginSchema = z.object({
  email: z.string().email("form.invalidEmail"),
  password: z.string().min(8, "form.passwordMin")
});
type LoginForm = z.infer<typeof loginSchema>;

export function StaffLoginPage() {
  const { t } = useI18n();
  const { staffLogin } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [challenge, setChallenge] = useState<string | null>(null);

  const redirectTo = (location.state as { from?: string } | null)?.from;
  const loginForm = useForm<LoginForm>({ resolver: zodResolver(loginSchema) });

  async function onLogin(values: LoginForm) {
    setBusy(true);
    setFormError(null);
    try {
      const step = await staffLogin(values.email, values.password);
      if ("requires_2fa" in step) {
        setChallenge(step.challenge);
        return;
      }
      const role = toUiRole(step.role);
      if (role !== "TEACHER" && role !== "MANAGER") {
        setFormError(t("auth.staffOnly"));
        return;
      }
      navigate(redirectTo ?? homePathFor(role), { replace: true });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setFormError(t("auth.invalidCredentials"));
      } else if (error instanceof ApiError && error.status === 0) {
        setFormError(t("state.error.body"));
      } else {
        setFormError(t("state.error.body"));
      }
    } finally {
      setBusy(false);
    }
  }

  if (challenge) {
    return <TwoFactorLoginForm challenge={challenge} onBack={() => setChallenge(null)} />;
  }

  return (
    <AuthShell>
      <BackToHomeLink />

      <div className="mb-6 rounded-md bg-accent-soft px-4 py-3">
        <p className="text-sm font-medium text-accent">{t("auth.staffPortal")}</p>
        <p className="mt-1 text-xs text-muted">{t("auth.staffPortalHint")}</p>
      </div>

      <h2 className="text-2xl font-semibold text-heading">{t("auth.staffSignInTitle")}</h2>
      <p className="mt-1 text-sm text-muted">{t("auth.staffSignInSub")}</p>

      <form onSubmit={loginForm.handleSubmit(onLogin)} className="mt-8 space-y-4" noValidate>
        <Field label={t("form.email")} htmlFor="staff-login-email" error={t(loginForm.formState.errors.email?.message ?? "")}>
          <Input id="staff-login-email" type="email" autoComplete="email" {...loginForm.register("email")} />
        </Field>
        <Field label={t("form.password")} htmlFor="staff-login-password" error={t(loginForm.formState.errors.password?.message ?? "")}>
          <Input id="staff-login-password" type="password" autoComplete="current-password" {...loginForm.register("password")} />
        </Field>
        {formError ? (
          <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
            {formError}
          </p>
        ) : null}
        <Button type="submit" size="lg" loading={busy} className="w-full justify-center">
          {t("auth.tab.signIn")}
        </Button>
      </form>

      <div className="mt-6 text-center text-sm text-muted">
        <p>{t("auth.staffNoAccount")}</p>
        <Link to="/staff/register" className="focus-ring font-medium text-accent hover:underline">
          {t("auth.staffRegisterLink")}
        </Link>
      </div>

      <div className="mt-8 border-t border-line pt-6 text-center">
        <Link to="/login" className="focus-ring text-sm font-medium text-muted hover:text-heading">
          {t("auth.backToPublicLogin")}
        </Link>
      </div>
    </AuthShell>
  );
}
