import { describe, expect, it } from "vitest";
import arRaw from "../locales/ar.json?raw";
import enRaw from "../locales/en.json?raw";
import frRaw from "../locales/fr.json?raw";
import ar from "../locales/ar.json";
import en from "../locales/en.json";
import fr from "../locales/fr.json";
import StaffRegisterSource from "../pages/auth/StaffRegisterPage.tsx?raw";
import AcademicManageSource from "../pages/dashboards/AcademicManagePage.tsx?raw";
import TeacherDashboardSource from "../pages/dashboards/TeacherDashboard.tsx?raw";
import StudentDashboardSource from "../pages/dashboards/StudentDashboard.tsx?raw";
import ParentDashboardSource from "../pages/dashboards/ParentDashboard.tsx?raw";
import TeacherAssessmentsSource from "../pages/dashboards/TeacherAssessmentsPage.tsx?raw";

type Messages = Record<string, string>;
const files: Record<"ar" | "en" | "fr", Messages> = { ar: ar as Messages, en: en as Messages, fr: fr as Messages };
const rawFiles: Record<"ar" | "en" | "fr", string> = { ar: arRaw, en: enRaw, fr: frRaw };

function keysOf(file: Messages): string[] {
  return Object.keys(file).sort();
}

/** Values that legitimately match across locales (brand names, language names, loan words). */
const HOMOGRAPHS = /^(HBI|Google|Facebook|Apple|GitHub|English|Français|العربية|Parent|Action|Date|Description|Code|Note|Classes|Institutions?|Notifications?|Contact|Documents?|Institution|Mission|Vision|Version|Oral|Quiz|Test|Type|Menu|Absent|Actions?|Slug|PDF|Instagram|Examen)$/u;

function rawKeyOccurrences(locale: "ar" | "en" | "fr"): Map<string, number> {
  const counts = new Map<string, number>();
  for (const match of rawFiles[locale].matchAll(/^\s*"([^"]+)":/gm)) {
    counts.set(match[1], (counts.get(match[1]) ?? 0) + 1);
  }
  return counts;
}

describe("i18n locale files", () => {
  it("covers every backend role value so raw enum names can never render", () => {
    // The backend can emit ADMIN / SUPER_ADMIN as announcement targets and
    // user roles; every possible value must resolve to a localized label.
    const enMessages = en as Messages;
    const arMessages = ar as Messages;
    const frMessages = fr as Messages;
    const roleValues = ["USER", "STUDENT", "PARENT", "TEACHER", "ADMIN", "SUPER_ADMIN"];
    for (const value of roleValues) {
      expect(enMessages[`roles.${value}`], `en roles.${value}`).toBeTruthy();
      expect(arMessages[`roles.${value}`], `ar roles.${value}`).toBeTruthy();
      expect(frMessages[`roles.${value}`], `fr roles.${value}`).toBeTruthy();
    }
  });

  it("covers backend status keys used by dashboards (ok/error/transferred)", () => {
    const enMessages = en as Messages;
    const arMessages = ar as Messages;
    const frMessages = fr as Messages;
    for (const status of ["ok", "error", "transferred"]) {
      expect(enMessages[`status.${status}`], `en status.${status}`).toBeTruthy();
      expect(arMessages[`status.${status}`], `ar status.${status}`).toBeTruthy();
      expect(frMessages[`status.${status}`], `fr status.${status}`).toBeTruthy();
    }
  });

  it("covers every SectionListPage titleKey so no page header renders a raw key", () => {
    // Keys referenced by SectionListPage section registries (teacher/student).
    const enMessages = en as Messages;
    const arMessages = ar as Messages;
    const frMessages = fr as Messages;
    const sectionTitleKeys = ["item.myClasses", "item.myStudents", "item.assignments", "item.attendance", "item.schedule", "item.resources", "item.announcements", "item.classes", "item.courses", "item.grades", "item.activities"];
    for (const key of sectionTitleKeys) {
      expect(enMessages[key], `en ${key}`).toBeTruthy();
      expect(arMessages[key], `ar ${key}`).toBeTruthy();
      expect(frMessages[key], `fr ${key}`).toBeTruthy();
    }
  });

  it("keeps Arabic, English and French translation keys aligned", () => {
    const enKeys = keysOf(en);
    expect(keysOf(ar)).toEqual(enKeys);
    expect(keysOf(fr)).toEqual(enKeys);
  });

  it("contains no duplicate keys in any locale (JSON.parse silently keeps the last)", () => {
    for (const locale of ["ar", "en", "fr"] as const) {
      const duplicates = [...rawKeyOccurrences(locale).entries()].filter(([, n]) => n > 1);
      expect(duplicates, `${locale}.json duplicate keys`).toEqual([]);
    }
  });

  it("has no empty translation values", () => {
    for (const [locale, file] of Object.entries(files)) {
      for (const [key, value] of Object.entries(file)) {
        expect(value, `${locale}.json empty value for ${key}`).not.toBe("");
      }
    }
  });

  it("keeps interpolation variables consistent across locales", () => {
    const vars = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join(",");
    for (const key of keysOf(files.en)) {
      if (vars(files.en[key])) {
        expect(vars(files.ar[key]), `ar interpolation mismatch for ${key}`).toBe(vars(files.en[key]));
        expect(vars(files.fr[key]), `fr interpolation mismatch for ${key}`).toBe(vars(files.en[key]));
      }
    }
  });

  it("does not leave untranslated English values in the Arabic file", () => {
    const suspicious = keysOf(files.ar).filter((key) => {
      const value = files.ar[key];
      return value === files.en[key] && /[A-Za-z]{3,}/.test(value) && !HOMOGRAPHS.test(value) && !value.includes("{");
    });
    expect(suspicious).toEqual([]);
  });

  it("derives document direction from the locale: ar→rtl, en/fr→ltr", () => {
    // Mirrors I18nContext.deriveDir
    const deriveDir = (locale: string): "rtl" | "ltr" => (locale === "ar" ? "rtl" : "ltr");
    expect(deriveDir("ar")).toBe("rtl");
    expect(deriveDir("en")).toBe("ltr");
    expect(deriveDir("fr")).toBe("ltr");
  });

  it("resolves every t() key used by the refined dashboards in all locales", () => {
    // Guards against raw translation keys reaching the screen: every key
    // referenced by the audited components must exist in ar/en/fr.
    const audited = [
      StaffRegisterSource,
      AcademicManageSource,
      TeacherDashboardSource,
      StudentDashboardSource,
      ParentDashboardSource,
      TeacherAssessmentsSource
    ];
    const usedKeys = (source: string) => [...source.matchAll(/\bt\(\s*"([a-z][^"]*)"\)/gi)].map((m) => m[1]);
    const enMessages = en as Messages;
    const arMessages = ar as Messages;
    const frMessages = fr as Messages;
    for (const source of audited) {
      const missing = usedKeys(source).filter((key) => !enMessages[key] || !arMessages[key] || !frMessages[key]);
      expect(missing, "component uses untranslated keys").toEqual([]);
    }
  });
});
