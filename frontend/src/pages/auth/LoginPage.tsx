import { useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError } from "../../api/client";
import { homePathFor, toUiRole, useAuth } from "../../contexts/AuthContext";
import { useI18n } from "../../contexts/I18nContext";
import { Button } from "../../components/ui/Button";
import { Field, Input } from "../../components/ui/Input";
import { AuthShell, BackToHomeLink } from "./AuthShell";
import { SocialAuthButtons } from "./SocialAuthButtons";
import { TwoFactorLoginForm } from "./TwoFactorLoginForm";
import { oauthErrorMessageKey } from "./oauthErrors";

const loginSchema = z.object({
  email: z.string().email("form.invalidEmail"),
  password: z.string().min(8, "form.passwordMin")
});
type LoginForm = z.infer<typeof loginSchema>;

export function LoginPage() {
  const { t } = useI18n();
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [challenge, setChallenge] = useState<string | null>(null);

  const redirectTo = (location.state as { from?: string } | null)?.from;
  const [searchParams] = useSearchParams();
  const oauthErrorKey = oauthErrorMessageKey(searchParams.get("oauth_error"));
  const loginForm = useForm<LoginForm>({ resolver: zodResolver(loginSchema) });

  async function onLogin(values: LoginForm) {
    setBusy(true);
    setFormError(null);
    try {
      const step = await login(values.email, values.password);
      // 2FA-required: hand off to the second-factor step (no session yet).
      if ("requires_2fa" in step) {
        setChallenge(step.challenge);
        return;
      }
      navigate(redirectTo ?? homePathFor(toUiRole(step.role)), { replace: true });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setFormError(t("auth.invalidCredentials"));
      } else if (error instanceof ApiError && error.status === 403) {
        setFormError(t("auth.staffOnly"));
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

      <h2 className="text-2xl font-semibold text-heading">{t("auth.signInTitle")}</h2>
      <p className="mt-1 text-sm text-muted">{t("auth.signInSub")}</p>

      <form onSubmit={loginForm.handleSubmit(onLogin)} className="mt-8 space-y-4" noValidate>
        <Field label={t("form.email")} htmlFor="login-email" error={t(loginForm.formState.errors.email?.message ?? "")}>
          <Input id="login-email" type="email" autoComplete="email" {...loginForm.register("email")} />
        </Field>
        <Field label={t("form.password")} htmlFor="login-password" error={t(loginForm.formState.errors.password?.message ?? "")}>
          <Input id="login-password" type="password" autoComplete="current-password" {...loginForm.register("password")} />
        </Field>
        {oauthErrorKey ? (
          <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
            {t(oauthErrorKey)}
          </p>
        ) : null}
        {formError ? (
          <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
            {formError}
          </p>
        ) : null}
        <Link to="/forgot-password" className="focus-ring block text-sm font-medium text-accent hover:underline">
          {t("auth.forgot")}
        </Link>
        <Button type="submit" size="lg" loading={busy} className="w-full justify-center">
          {t("auth.tab.signIn")}
        </Button>
      </form>

      <SocialAuthButtons />

      <p className="mt-8 text-center text-sm text-muted">
        {t("auth.noAccount")}{" "}
        <Link to="/register" className="focus-ring font-medium text-accent hover:underline">
          {t("auth.tab.signUp")}
        </Link>
      </p>

      <div className="mt-8 border-t border-line pt-6 text-center">
        <Link to="/staff/login" className="focus-ring text-sm font-medium text-muted hover:text-heading">
          {t("auth.staffPortalLink")}
        </Link>
      </div>
    </AuthShell>
  );
}
