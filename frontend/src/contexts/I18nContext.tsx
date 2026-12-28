import { createContext, useContext, useEffect, useMemo, useState } from "react";
import ar from "../locales/ar.json";
import en from "../locales/en.json";
import fr from "../locales/fr.json";
import { setErrorLocale } from "../api/client";

export type Locale = "ar" | "en" | "fr";
type Messages = Record<string, string>;

const messages: Record<Locale, Messages> = { ar, en, fr };
export const locales: Locale[] = ["ar", "en", "fr"];

function deriveDir(locale: Locale): "rtl" | "ltr" {
  return locale === "ar" ? "rtl" : "ltr";
}

const I18nContext = createContext<{
  locale: Locale;
  dir: "rtl" | "ltr";
  setLocale: (locale: Locale) => void;
  t: (key: string, vars?: Record<string, string | number>) => string;
} | null>(null);

function initialLocale(): Locale {
  const saved = localStorage.getItem("hbi-locale");
  return saved === "en" || saved === "fr" || saved === "ar" ? saved : "ar";
}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(initialLocale);
  const dir = deriveDir(locale);

  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = dir;
    localStorage.setItem("hbi-locale", locale);
    setErrorLocale(locale);
  }, [locale, dir]);

  const value = useMemo(
    () => ({
      locale,
      dir,
      setLocale: setLocaleState,
      t: (key: string, vars?: Record<string, string | number>) => {
        let text = messages[locale][key] ?? messages.en[key] ?? key;
        if (vars) {
          for (const [name, replacement] of Object.entries(vars)) {
            text = text.replace(`{${name}}`, String(replacement));
          }
        }
        return text;
      }
    }),
    [locale, dir]
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  const context = useContext(I18nContext);
  if (!context) {
    throw new Error("useI18n must be used within I18nProvider");
  }
  return context;
}
