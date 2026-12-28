import { useEffect, useState } from "react";
import { QRCodeCanvas } from "qrcode.react";
import { ShieldCheck, ShieldAlert } from "lucide-react";
import { mfaApi, type RecoveryCodesResult, type TOTPSetupResult, type TOTPStatus } from "../api/endpoints";
import { useI18n } from "../contexts/I18nContext";
import { useToast } from "../contexts/ToastContext";
import { Button } from "./ui/Button";
import { Field, Input } from "./ui/Input";
import { Card, CardHeader, CardBody } from "./ui/Card";
import { Modal } from "./ui/Modal";

const AUTHENTICATORS = ["Google Authenticator", "Microsoft Authenticator", "Aegis"] as const;

export function TwoFactorCard() {
  const { t } = useI18n();
  const { toast } = useToast();
  const [status, setStatus] = useState<TOTPStatus | null>(null);

  // Setup flow state.
  const [setup, setSetup] = useState<TOTPSetupResult | null>(null);
  const [setupCode, setSetupCode] = useState("");
  const [setupError, setSetupError] = useState<string | null>(null);
  const [setupBusy, setSetupBusy] = useState(false);
  const [recovery, setRecovery] = useState<RecoveryCodesResult | null>(null);

  // Recovery-codes regeneration / disable (strong re-auth) modal state.
  const [reauth, setReauth] = useState<"disable" | "regenerate" | null>(null);
  const [reauthPassword, setReauthPassword] = useState("");
  const [reauthCode, setReauthCode] = useState("");
  const [reauthError, setReauthError] = useState<string | null>(null);
  const [reauthBusy, setReauthBusy] = useState(false);

  useEffect(() => {
    let active = true;
    mfaApi
      .status()
      .then((s) => {
        if (active) setStatus(s);
      })
      .catch(() => {
        // A transient network error is non-fatal here.
      });
    return () => {
      active = false;
    };
  }, []);

  async function startSetup() {
    setSetupError(null);
    try {
      const data = await mfaApi.setup();
      setSetup(data);
      setSetupCode("");
      setRecovery(null);
    } catch {
      setSetupError(t("auth.2fa.setupErrorGeneric"));
    }
  }

  async function verifySetup() {
    if (!setupCode.trim()) return;
    setSetupBusy(true);
    setSetupError(null);
    try {
      const result = await mfaApi.verifySetup(setupCode);
      setRecovery(result);
      setStatus((prev) => (prev ? { ...prev, enabled: true, has_recovery_codes: true } : prev));
      setSetup(null);
      toast(t("auth.2fa.enabledToast"), "success");
    } catch {
      setSetupError(t("auth.2fa.invalidCode"));
    } finally {
      setSetupBusy(false);
    }
  }

  function closeReauth() {
    setReauth(null);
    setReauthPassword("");
    setReauthCode("");
    setReauthError(null);
  }

  async function submitReauth() {
    if (!reauthPassword || !reauthCode) return;
    setReauthBusy(true);
    setReauthError(null);
    try {
      if (reauth === "disable") {
        await mfaApi.disable(reauthPassword, reauthCode);
        closeReauth();
        setStatus({ enabled: false, has_recovery_codes: false });
        toast(t("auth.2fa.disabledToast"), "success");
      } else {
        const result = await mfaApi.regenerateRecovery(reauthPassword, reauthCode);
        setRecovery(result);
        closeReauth();
        setStatus((prev) => (prev ? { ...prev, has_recovery_codes: true } : prev));
        toast(t("auth.2fa.regeneratedToast"), "success");
      }
    } catch {
      setReauthError(t("auth.2fa.reauthFailed"));
    } finally {
      setReauthBusy(false);
    }
  }

  if (status === null) {
    return (
      <Card>
        <CardHeader title={t("settings.security")} subtitle={t("auth.2fa.title")} />
        <CardBody>
          <p className="text-sm text-muted">{t("common.loading")}</p>
        </CardBody>
      </Card>
    );
  }

  const enabled = status?.enabled ?? false;

  return (
    <>
      <Card>
        <CardHeader
          title={t("auth.2fa.title")}
          subtitle={t("auth.2fa.subtitle")}
          action={
            enabled ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2.5 py-1 text-xs font-semibold text-emerald-600">
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                {t("auth.2fa.enabled")}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-clay/10 px-2.5 py-1 text-xs font-semibold text-clay">
                <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                {t("auth.2fa.disabled")}
              </span>
            )
          }
        />
        <CardBody className="space-y-3">
          <p className="text-sm text-muted">{t("auth.2fa.description")}</p>

          {enabled ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => setReauth("regenerate")}>
                {t("auth.2fa.manageCodes")}
              </Button>
              <Button variant="danger" onClick={() => setReauth("disable")}>
                {t("auth.2fa.disable")}
              </Button>
            </div>
          ) : (
            <Button onClick={() => void startSetup()}>{t("auth.2fa.enable")}</Button>
          )}
        </CardBody>
      </Card>

      {/* Setup wizard */}
      <Modal
        open={setup !== null || recovery !== null}
        onClose={() => {
          setSetup(null);
          setRecovery(null);
        }}
        title={t("auth.2fa.setupTitle")}
      >
        {recovery ? (
          <div className="space-y-4">
            <p className="text-sm font-medium text-heading">{t("auth.2fa.saveCodes")}</p>
            <p className="text-sm text-muted">{t("auth.2fa.saveCodesHint")}</p>
            <div className="grid grid-cols-2 gap-2 rounded-md border border-line bg-surface p-3">
              {recovery.codes.map((code) => (
                <code key={code} className="font-mono text-sm tracking-wider text-heading">
                  {code}
                </code>
              ))}
            </div>
            <Button
              variant="outline"
              className="w-full"
              onClick={() => {
                const text = recovery.codes.join("\n");
                void navigator.clipboard?.writeText(text).then(() => toast(t("auth.2fa.copied"), "success"));
              }}
            >
              {t("auth.2fa.copyCodes")}
            </Button>
            <Button className="w-full" onClick={() => setRecovery(null)}>
              {t("common.done")}
            </Button>
          </div>
        ) : setup ? (
          <div className="space-y-4">
            <div className="flex justify-center rounded-md border border-line bg-white p-3">
              <QRCodeCanvas value={setup.provisioning_uri} size={180} />
            </div>
            <p className="text-center text-sm text-muted">{t("auth.2fa.scanHint")}</p>
            <p className="text-center text-xs text-muted">{t("auth.2fa.codeRotates")}</p>

            <div className="rounded-md border border-line bg-surface p-3">
              <p className="text-xs font-medium text-muted">{t("auth.2fa.manualKey")}</p>
              <code className="block break-all font-mono text-sm text-heading">{setup.secret}</code>
            </div>

            <Field label={t("auth.2fa.codeLabel")} htmlFor="2fa-setup-code" error={setupError ?? undefined}>
              <Input
                id="2fa-setup-code"
                inputMode="numeric"
                autoComplete="one-time-code"
                value={setupCode}
                onChange={(e) => setSetupCode(e.target.value)}
                placeholder="000000"
              />
            </Field>

            <p className="text-xs text-muted">{t("auth.2fa.supported", { apps: AUTHENTICATORS.join(", ") })}</p>

            <div className="flex gap-2">
              <Button variant="outline" className="flex-1" onClick={() => setSetup(null)}>
                {t("common.cancel")}
              </Button>
              <Button className="flex-1" loading={setupBusy} onClick={() => void verifySetup()}>
                {t("auth.2fa.verify")}
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Strong re-auth modal for disable / regenerate */}
      <Modal
        open={reauth !== null}
        onClose={closeReauth}
        title={reauth === "disable" ? t("auth.2fa.disable") : t("auth.2fa.manageCodes")}
      >
        <form
          className="space-y-3"
          onSubmit={(ev) => {
            ev.preventDefault();
            void submitReauth();
          }}
          noValidate
        >
          <p className="text-sm text-muted">{t("auth.2fa.reauthHint")}</p>
          <Field label={t("form.password")} htmlFor="reauth-password">
            <Input
              id="reauth-password"
              type="password"
              autoComplete="current-password"
              value={reauthPassword}
              onChange={(e) => setReauthPassword(e.target.value)}
            />
          </Field>
          <Field label={t("auth.2fa.codeLabel")} htmlFor="reauth-code" error={reauthError ?? undefined}>
            <Input
              id="reauth-code"
              inputMode="numeric"
              value={reauthCode}
              onChange={(e) => setReauthCode(e.target.value)}
              placeholder="000000"
            />
          </Field>
          <div className="flex gap-2 pt-2">
            <Button variant="outline" type="button" className="flex-1" onClick={closeReauth}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" className="flex-1" loading={reauthBusy}>
              {t("common.confirm")}
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}
