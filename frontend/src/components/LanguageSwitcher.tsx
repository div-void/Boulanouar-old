import { Languages } from "lucide-react";
import { locales, useI18n } from "../contexts/I18nContext";
import type { Locale } from "../contexts/I18nContext";

export function LanguageSwitcher({ compact = false }: { compact?: boolean }) {
  const { locale, setLocale, t } = useI18n();

  if (compact) {
    return (
      <label className="relative inline-flex items-center text-sm">
        <Languages className="pointer-events-none absolute start-2 h-4 w-4 text-muted" aria-hidden="true" />
        <span className="sr-only">{t("common.language")}</span>
        <select
          className="focus-ring appearance-none rounded-md border border-line bg-card py-1.5 pe-7 ps-8 text-heading"
          value={locale}
          onChange={(event) => setLocale(event.target.value as Locale)}
          aria-label={t("common.language")}
        >
          {locales.map((code: Locale) => (
            <option key={code} value={code}>
              {t(`language.${code}`)}
            </option>
          ))}
        </select>
      </label>
    );
  }

  return (
    <div className="inline-flex items-center gap-1 rounded-md border border-line bg-card p-1 text-sm shadow-sm" role="group" aria-label={t("common.language")}>
      <Languages className="ms-1 h-4 w-4 text-accent" aria-hidden="true" />
      {locales.map((code: Locale) => (
        <button
          key={code}
          className={`focus-ring rounded px-2.5 py-1 ${locale === code ? "bg-accent text-white dark:text-[#0d1512]" : "text-heading hover:bg-accent-soft"}`}
          onClick={() => setLocale(code)}
          type="button"
          aria-pressed={locale === code}
        >
          {t(`language.${code}`)}
        </button>
      ))}
    </div>
  );
}
