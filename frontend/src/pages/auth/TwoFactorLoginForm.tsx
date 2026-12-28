import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../../api/client";
import { homePathFor, toUiRole, useAuth } from "../../contexts/AuthContext";
import { useI18n } from "../../contexts/I18nContext";
import { Button } from "../../components/ui/Button";
import { Field, Input } from "../../components/ui/Input";
import { AuthShell } from "./AuthShell";

/**
 * Second step of a 2FA-enabled login: the user has already supplied the correct
 * password and received a short-lived challenge. They now prove possession of
 * the authenticator (or a one-time recovery code) before a session is created.
 */
export function TwoFactorLoginForm({ challenge, onBack }: { challenge: string; onBack: () => void }) {
  const { t } = useI18n();
  const { completeLogin2fa, completeLogin2faRecovery } = useAuth();
  const navigate = useNavigate();
  const [code, setCode] = useState("");
  const [useRecovery, setUseRecovery] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    if (!code.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const me = useRecovery ? await completeLogin2faRecovery(challenge, code) : await completeLogin2fa(challenge, code);
      navigate(homePathFor(toUiRole(me.role)), { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        setError(t("auth.2fa.rateLimited"));
      } else {
        setError(t("auth.2fa.invalidCode"));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell>
      <button type="button" onClick={onBack} className="focus-ring mb-4 text-sm font-medium text-accent hover:underline cursor-pointer">
        ← {t("auth.backToSignIn")}
      </button>

      <h2 className="text-2xl font-semibold text-heading">{t("auth.2fa.title")}</h2>
      <p className="mt-1 text-sm text-muted">
        {useRecovery ? t("auth.2fa.recoveryText") : t("auth.2fa.text")}
      </p>

      <form
        onSubmit={(ev) => {
          ev.preventDefault();
          void submit();
        }}
        className="mt-8 space-y-4"
        noValidate
      >
        <Field
          label={useRecovery ? t("auth.2fa.recoveryLabel") : t("auth.2fa.codeLabel")}
          htmlFor="2fa-code"
          error={error ?? undefined}
        >
          <Input
            id="2fa-code"
            inputMode={useRecovery ? "text" : "numeric"}
            autoComplete="one-time-code"
            autoFocus
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder={useRecovery ? t("auth.2fa.recoveryPlaceholder") : "000000"}
          />
        </Field>

        {error ? <p role="alert" className="text-sm text-clay">{error}</p> : null}

        <Button type="submit" size="lg" loading={busy} className="w-full justify-center">
          {t("auth.2fa.verify")}
        </Button>
      </form>

      <button
        type="button"
        onClick={() => {
          setUseRecovery((v) => !v);
          setError(null);
        }}
        className="focus-ring mt-4 w-full text-center text-sm font-medium text-accent hover:underline cursor-pointer"
      >
        {useRecovery ? t("auth.2fa.backToCode") : t("auth.2fa.useRecovery")}
      </button>
    </AuthShell>
  );
}

