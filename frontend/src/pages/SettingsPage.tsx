import { useState } from "react";
import { Link } from "react-router-dom";
import { LogOut, Moon, Sun, Monitor } from "lucide-react";
import { useTheme, type Theme as ThemeChoice } from "../contexts/ThemeContext";
import { useAuth } from "../contexts/AuthContext";
import { useI18n } from "../contexts/I18nContext";
import { useToast } from "../contexts/ToastContext";
import { LanguageSwitcher } from "../components/LanguageSwitcher";
import { TwoFactorCard } from "../components/TwoFactorCard";
import { PageHeader } from "./dashboards/shared";
import { Card, CardBody, CardHeader } from "../components/ui/Card";
import { Button } from "../components/ui/Button";

const NOTIF_PREFS_KEY = "hbi-notif-prefs";

type NotifPrefs = Record<string, boolean>;

const DEFAULT_NOTIF_PREFS: NotifPrefs = {
  grades: true,
  absences: true,
  events: true,
  announcements: true
};

function readNotifPrefs(): NotifPrefs {
  try {
    const raw = localStorage.getItem(NOTIF_PREFS_KEY);
    return raw ? { ...DEFAULT_NOTIF_PREFS, ...(JSON.parse(raw) as NotifPrefs) } : { ...DEFAULT_NOTIF_PREFS };
  } catch {
    return { ...DEFAULT_NOTIF_PREFS };
  }
}

export function SettingsPage() {
  const { t } = useI18n();
  const { theme, setTheme } = useTheme();
  const { logout } = useAuth();
  const { toast } = useToast();
  const [prefs, setPrefs] = useState<NotifPrefs>(readNotifPrefs);

  function updatePref(key: string, value: boolean) {
    const next = { ...prefs, [key]: value };
    setPrefs(next);
    localStorage.setItem(NOTIF_PREFS_KEY, JSON.stringify(next));
    toast(t("settings.saved"), "success");
  }

  const themes: Array<{ id: ThemeChoice; label: string; icon: typeof Sun }> = [
    { id: "light", label: t("settings.theme.light"), icon: Sun },
    { id: "dark", label: t("settings.theme.dark"), icon: Moon },
    { id: "system", label: t("settings.theme.system"), icon: Monitor }
  ];

  return (
    <>
      <PageHeader title={t("settings.title")} subtitle={t("settings.subtitle")} />

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title={t("settings.language")} subtitle={t("settings.languageDesc")} />
          <CardBody>
            <LanguageSwitcher />
          </CardBody>
        </Card>

        <Card>
          <CardHeader title={t("settings.appearance")} subtitle={t("settings.appearanceDesc")} />
          <CardBody>
            <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label={t("common.toggleTheme")}>
              {themes.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  role="radio"
                  aria-checked={theme === option.id}
                  onClick={() => setTheme(option.id)}
                  className={`focus-ring flex flex-col items-center gap-2 rounded-md border px-3 py-4 text-sm transition ${
                    theme === option.id ? "border-accent bg-accent-soft font-semibold text-accent" : "border-line text-muted hover:bg-accent-soft/60 hover:text-heading"
                  }`}
                >
                  <option.icon className="h-5 w-5" aria-hidden="true" />
                  {option.label}
                </button>
              ))}
            </div>
            <p className="mt-3 text-xs text-muted">{t("settings.thisDevice")}</p>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title={t("settings.account")} subtitle={t("settings.accountDesc")} />
          <CardBody>
            <Link to="/profile" className="focus-ring inline-flex rounded-md border border-line px-4 py-2 text-sm font-medium text-heading hover:bg-accent-soft">
              {t("profile.editProfile")}
            </Link>
          </CardBody>
        </Card>

        <TwoFactorCard />

        <Card>
          <CardHeader title={t("settings.security")} subtitle={t("settings.securityDesc")} />
          <CardBody className="space-y-3">
            <p className="text-sm text-heading">{t("settings.changePassword")}</p>
            <Link to="/profile" className="focus-ring inline-flex rounded-md border border-line px-4 py-2 text-sm font-medium text-heading hover:bg-accent-soft">
              {t("settings.changePassword")}
            </Link>
            <div className="border-t border-line pt-3">
              <p className="text-sm font-medium text-heading">{t("settings.sessions")}</p>
              <p className="mt-1 text-xs text-muted">{t("settings.sessionsDesc")}</p>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title={t("settings.notifications")} subtitle={t("settings.notificationsDesc")} />
          <CardBody>
            <ul className="divide-y divide-line/60">
              {(["grades", "absences", "events", "announcements"] as const).map((key) => (
                <li key={key} className="flex items-center justify-between gap-4 py-3 first:pt-0 last:pb-0">
                  <span className="text-sm text-heading">{t(`settings.notif.${key}`)}</span>
                  <label className="inline-flex cursor-pointer items-center">
                    <span className="sr-only">{t(`settings.notif.${key}`)}</span>
                    <input
                      type="checkbox"
                      role="switch"
                      checked={prefs[key]}
                      onChange={(event) => updatePref(key, event.target.checked)}
                      className="peer sr-only"
                    />
                    <span className="relative h-6 w-11 rounded-full bg-line transition peer-checked:bg-accent after:absolute after:start-0.5 after:top-0.5 after:h-5 after:w-5 after:rounded-full after:bg-white after:shadow after:transition peer-checked:after:translate-x-5 rtl:peer-checked:after:-translate-x-5" aria-hidden="true" />
                  </label>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title={t("settings.logout")} subtitle={t("settings.logoutDesc")} />
          <CardBody>
            <Button variant="danger" icon={<LogOut className="h-4 w-4" />} onClick={() => void logout()}>
              {t("item.logout")}
            </Button>
          </CardBody>
        </Card>
      </div>
    </>
  );
}
