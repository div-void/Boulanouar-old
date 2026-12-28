import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../contexts/AuthContext";
import { useI18n } from "../../contexts/I18nContext";
import { Spinner } from "../../components/ui/Loading";
import { AuthShell } from "./AuthShell";
import { oauthErrorMessageKey } from "./oauthErrors";

function isSafeNextPath(value: string | null): value is string {
  // "/" means "no explicit target" — the role dashboard fallback applies.
  return Boolean(value && value !== "/" && value.startsWith("/") && !value.startsWith("//"));
}

/** Tokens arrive once, in the URL fragment (fragments are never sent to any
 * server). They are parsed a single time and immediately stripped from the
 * address bar so they don't linger in history or screen sharing. */
function consumeFragment() {
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  const nextRaw = params.get("next");
  return {
    error: params.get("error"),
    accessToken: params.get("access_token"),
    refreshToken: params.get("refresh_token"),
    nextPath: isSafeNextPath(nextRaw) ? nextRaw : undefined
  };
}

export function OAuthCallbackPage() {
  const { t } = useI18n();
  const { completeOAuthLogin } = useAuth();
  const [fragment] = useState(consumeFragment);
  // Set asynchronously only when adopting the backend-issued pair fails.
  const [sessionFailed, setSessionFailed] = useState(false);

  const missingTokens = !fragment.accessToken || !fragment.refreshToken;

  useEffect(() => {
    if (fragment.error || missingTokens || !fragment.accessToken || !fragment.refreshToken) return;
    completeOAuthLogin({ access_token: fragment.accessToken, refresh_token: fragment.refreshToken }, fragment.nextPath).catch(
      () => setSessionFailed(true)
    );
  }, [completeOAuthLogin, fragment, missingTokens]);

  const messageKey = useMemo(() => {
    if (sessionFailed) return oauthErrorMessageKey("session");
    return oauthErrorMessageKey(fragment.error ?? (missingTokens ? "invalid_response" : null));
  }, [sessionFailed, fragment.error, missingTokens]);

  return (
    <AuthShell>
      <div className="flex flex-col items-center py-12 text-center" role="status">
        {messageKey ? (
          <>
            <h2 className="text-2xl font-semibold text-heading">{t("auth.oauth.failedTitle")}</h2>
            <p role="alert" className="mt-4 rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
              {t(messageKey)}
            </p>
            <Link
              to="/login"
              className="focus-ring mt-8 inline-flex items-center justify-center rounded-md bg-cedar px-5 py-3 text-base font-medium text-white transition hover:bg-cedar/90 dark:bg-accent dark:text-[#0d1512] dark:hover:bg-accent/90"
            >
              {t("auth.backToSignIn")}
            </Link>
          </>
        ) : (
          <>
            <Spinner />
            <p className="mt-6 text-sm text-muted">{t("auth.oauth.processing")}</p>
          </>
        )}
      </div>
    </AuthShell>
  );
}
