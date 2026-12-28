import { useState } from "react";
import { Facebook } from "lucide-react";
import { useLocation } from "react-router-dom";
import { API_URL, ApiError } from "../../api/client";
import { authApi } from "../../api/endpoints";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";
import { Button } from "../../components/ui/Button";
import { GoogleIcon } from "./BrandIcons";

type Provider = "google" | "facebook";

const ENV_NAMES: Record<Provider, string> = {
  google: "OAUTH_GOOGLE_CLIENT_ID",
  facebook: "OAUTH_FACEBOOK_CLIENT_ID"
};

function SocialButton({
  provider,
  label,
  busy,
  disabled,
  onClick
}: {
  provider: Provider;
  label: string;
  busy: boolean;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <Button type="button" variant="outline" className="w-full justify-center" loading={busy} disabled={disabled} onClick={onClick}>
      {!busy && (provider === "google" ? <GoogleIcon /> : <Facebook className="h-4 w-4 text-[#1877F2]" aria-hidden="true" />)}
      <span className="truncate">{label}</span>
    </Button>
  );
}

export function SocialAuthButtons() {
  const { t } = useI18n();
  const { toast } = useToast();
  const location = useLocation();
  const [pending, setPending] = useState<Provider | null>(null);

  function startOAuth(provider: Provider) {
    // Prevent double-click / concurrent providers while the status check runs.
    if (pending) return;
    setPending(provider);
    authApi
      .oauthStatus(provider)
      .then((status) => {
        if (!status.configured) {
          toast(t("auth.socialNotConfigured", { provider, env: ENV_NAMES[provider] }), "info");
          setPending(null);
          return;
        }
        // Backend owns the whole flow; it redirects to Google and back.
        // Only real deep links are carried through; otherwise the callback
        // falls back to the authenticated role dashboard.
        const params = new URLSearchParams();
        const stateFrom = (location.state as { from?: string } | null)?.from;
        const onAuthPage = ["/login", "/register", "/forgot-password"].includes(location.pathname);
        if (stateFrom && stateFrom.startsWith("/") && !stateFrom.startsWith("//")) {
          params.set("redirect", stateFrom);
        } else if (!onAuthPage) {
          params.set("redirect", location.pathname);
        }
        const query = params.size > 0 ? `?${params}` : "";
        window.location.href = `${API_URL}/auth/oauth/${provider}/start${query}`;
        // Navigation is happening — keep the button in its loading state.
      })
      .catch((error) => {
        if (error instanceof ApiError && error.status === 404) {
          // Backend without the OAuth endpoints — treat as unconfigured.
          toast(t("auth.socialNotConfigured", { provider, env: ENV_NAMES[provider] }), "info");
        } else {
          toast(t("auth.oauth.unavailable"), "info");
        }
        setPending(null);
      });
  }

  return (
    <>
      <div className="my-8 flex items-center gap-4">
        <span className="h-px flex-1 bg-line" aria-hidden="true" />
        <span className="text-xs uppercase tracking-wide text-muted">{t("auth.socialTitle")}</span>
        <span className="h-px flex-1 bg-line" aria-hidden="true" />
      </div>
      <div className="space-y-3">
        <SocialButton provider="google" label={t("auth.google")} busy={pending === "google"} disabled={pending !== null} onClick={() => startOAuth("google")} />
        <SocialButton provider="facebook" label={t("auth.facebook")} busy={pending === "facebook"} disabled={pending !== null} onClick={() => startOAuth("facebook")} />
      </div>
    </>
  );
}
