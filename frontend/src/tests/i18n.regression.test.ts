import { describe, expect, it } from "vitest";
import RegisterPageSource from "../pages/auth/RegisterPage.tsx?raw";
import LoginPageSource from "../pages/auth/LoginPage.tsx?raw";
import ForgotPasswordPageSource from "../pages/auth/ForgotPasswordPage.tsx?raw";
import TeacherDashboardSource from "../pages/dashboards/TeacherDashboard.tsx?raw";
import StudentDashboardSource from "../pages/dashboards/StudentDashboard.tsx?raw";
import ManagerDashboardSource from "../pages/dashboards/ManagerDashboard.tsx?raw";
import AdminDashboardSource from "../pages/dashboards/AdminDashboard.tsx?raw";
import TeacherFormsPageSource from "../pages/dashboards/TeacherFormsPage.tsx?raw";
import TeacherMaterialsPageSource from "../pages/dashboards/TeacherMaterialsPage.tsx?raw";
import TeacherAssessmentsPageSource from "../pages/dashboards/TeacherAssessmentsPage.tsx?raw";
import TeacherProfilePageSource from "../pages/dashboards/TeacherProfilePage.tsx?raw";
import InvitationsPageSource from "../pages/dashboards/InvitationsPage.tsx?raw";
import RegistrationRequestsPageSource from "../pages/dashboards/RegistrationRequestsPage.tsx?raw";
import SectionListPageSource from "../pages/dashboards/SectionListPage.tsx?raw";
import ContentManagePageSource from "../pages/dashboards/ContentManagePage.tsx?raw";
import en from "../locales/en.json";
import ar from "../locales/ar.json";
import fr from "../locales/fr.json";

type Messages = Record<string, string>;
const EN = en as Messages;
const AR = ar as Messages;
const FR = fr as Messages;

const AUDITED: Array<[string, string]> = [
  ["src/pages/auth/RegisterPage.tsx", RegisterPageSource],
  ["src/pages/auth/LoginPage.tsx", LoginPageSource],
  ["src/pages/auth/ForgotPasswordPage.tsx", ForgotPasswordPageSource],
  ["src/pages/dashboards/TeacherDashboard.tsx", TeacherDashboardSource],
  ["src/pages/dashboards/StudentDashboard.tsx", StudentDashboardSource],
  ["src/pages/dashboards/ManagerDashboard.tsx", ManagerDashboardSource],
  ["src/pages/dashboards/AdminDashboard.tsx", AdminDashboardSource],
  ["src/pages/dashboards/TeacherFormsPage.tsx", TeacherFormsPageSource],
  ["src/pages/dashboards/TeacherMaterialsPage.tsx", TeacherMaterialsPageSource],
  ["src/pages/dashboards/TeacherAssessmentsPage.tsx", TeacherAssessmentsPageSource],
  ["src/pages/dashboards/TeacherProfilePage.tsx", TeacherProfilePageSource],
  ["src/pages/dashboards/InvitationsPage.tsx", InvitationsPageSource],
  ["src/pages/dashboards/RegistrationRequestsPage.tsx", RegistrationRequestsPageSource],
  ["src/pages/dashboards/SectionListPage.tsx", SectionListPageSource],
  ["src/pages/dashboards/ContentManagePage.tsx", ContentManagePageSource]
];

/** English words that must never appear as a raw rendered literal in audited files. */
const BANNED_SUBSTRINGS = [
  "Loading",
  "Retry",
  "Something went wrong",
  "No results",
  ">Dashboard<",
  ">Teacher<",
  ">Admin<",
  ">Student<"
];

/** Strips translated calls and comments so raw user-facing literals remain. */
function stripTranslated(source: string): string {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, " ")
    .replace(/\/\/[^\n]*/g, " ")
    .replace(/\bt\(\s*["'`][^"'`]*["'`]\s*(?:,\s*\{[^}]*\})?\)/g, " ");
}

function renderedLiterals(source: string): string[] {
  const stripped = stripTranslated(source);
  const literals: string[] = [];
  for (const match of stripped.matchAll(/>\s*([A-Z][A-Za-z .!?']{2,})\s*</g)) literals.push(match[1]);
  for (const match of stripped.matchAll(/(?:label|title|placeholder|aria-label|hint)=\{?"([^"\\]{3,})"\}?/g)) literals.push(match[1]);
  return literals;
}

function usedTKeys(source: string): string[] {
  return [...source.matchAll(/\bt\("([a-z][^"]*)"\)/gi)].map((m) => m[1]);
}

describe("hardcoded user-facing English regression", () => {
  it("audited pages contain no banned English literals", () => {
    const violations: string[] = [];
    for (const [file, src] of AUDITED) {
      const literals = renderedLiterals(src);
      for (const literal of literals) {
        if (BANNED_SUBSTRINGS.some((word) => literal.includes(word) || word.includes(literal))) {
          violations.push(`${file}: "${literal}"`);
        }
      }
    }
    expect(violations).toEqual([]);
  });

  it("RegisterPage renders all user-facing labels through t() keys that exist in every locale", () => {
    const usedKeys = usedTKeys(RegisterPageSource);
    expect(usedKeys.length).toBeGreaterThan(5);
    const missing = usedKeys.filter((key) => !EN[key] || !AR[key] || !FR[key]);
    expect(missing).toEqual([]);
  });

  it("Teacher and Admin dashboards use only existing translation keys", () => {
    for (const [file, src] of [
      ["src/pages/dashboards/TeacherDashboard.tsx", TeacherDashboardSource],
      ["src/pages/dashboards/AdminDashboard.tsx", AdminDashboardSource]
    ]) {
      const missing = usedTKeys(src).filter((key) => !EN[key] || !AR[key]);
      expect(missing, `${file} missing keys`).toEqual([]);
    }
  });
});
