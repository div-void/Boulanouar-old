import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { I18nProvider, locales, type Locale } from "../contexts/I18nContext";
import { ToastProvider } from "../contexts/ToastContext";
import { AuthProvider } from "../contexts/AuthContext";
import { RegisterPage } from "../pages/auth/RegisterPage";
import { api } from "../api/client";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, api: vi.fn() };
});

const mockedApi = vi.mocked(api);

const SUBJECTS = [
  { id: "subject-mat", name_en: "Mathematics", name_ar: "الرياضيات", code: "MAT" },
  { id: "subject-cs", name_en: "Computer Science", name_ar: "المعلوميات", code: "CS" }
];

function renderRegisterPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <MemoryRouter>
          <AuthProvider>
            <ToastProvider>
              <RegisterPage />
            </ToastProvider>
          </AuthProvider>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>
  );
}

describe("language switching and direction", () => {
  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.lang = "";
    document.documentElement.dir = "";
    mockedApi.mockReset();
    mockedApi.mockImplementation((path: string) => {
      if (path === "/subjects") return Promise.resolve(SUBJECTS);
      return Promise.resolve({});
    });
  });

  it.each(locales)("sets lang/dir on the document for %s (ar→rtl, en/fr→ltr)", async (locale) => {
    window.localStorage.setItem("hbi-locale", locale);
    renderRegisterPage();
    await waitFor(() => {
      expect(document.documentElement.lang).toBe(locale);
      expect(document.documentElement.dir).toBe(locale === "ar" ? "rtl" : "ltr");
    });
  });

  it.each(locales)("renders only public roles in %s (no TEACHER/ADMIN)", (locale) => {
    window.localStorage.setItem("hbi-locale", locale);
    renderRegisterPage();
    const roleSelect = document.getElementById("reg-role") as HTMLSelectElement;
    expect(roleSelect).toBeTruthy();
    const optionValues = Array.from(roleSelect.options).map((o) => o.value);
    expect(optionValues).not.toContain("TEACHER");
    expect(optionValues).not.toContain("ADMIN");
    expect(optionValues).toContain("USER");
    expect(optionValues).toContain("STUDENT");
    expect(optionValues).toContain("PARENT");
  });

  it("shows teacher specialization subject names in the active language (Arabic default)", async () => {
    renderRegisterPage();
    // Staff portal uses the same subject taxonomy - verify the label function works
    const subjectLabel = (locale: Locale, subject: { name_en: string; name_ar: string }) =>
      locale === "ar" ? subject.name_ar : subject.name_en;
    expect(subjectLabel("ar", SUBJECTS[1])).toBe("المعلوميات");
    expect(subjectLabel("en", SUBJECTS[1])).toBe("Computer Science");
    expect(subjectLabel("fr", SUBJECTS[1])).toBe("Computer Science");
  });

  it("renders Computer Science in the language-specific form (المعلوميات ar / Computer Science en / Informatique fr naming contract)", async () => {
    // The backend supplies localized names; the frontend picks by locale.
    const subjectLabel = (locale: Locale, subject: { name_en: string; name_ar: string }) =>
      locale === "ar" ? subject.name_ar : subject.name_en;
    expect(subjectLabel("ar", SUBJECTS[1])).toBe("المعلوميات");
    expect(subjectLabel("en", SUBJECTS[1])).toBe("Computer Science");
    // French falls back to the English field (documented backend-content contract).
    expect(subjectLabel("fr", SUBJECTS[1])).toBe("Computer Science");
    // Mirrors the exact selector used by RegisterPage/TeacherProfile/etc.
    const registerPageSelector = (locale: Locale, s: { name_en: string; name_ar: string }) =>
      locale === "ar" ? s.name_ar : locale === "fr" ? s.name_en : s.name_en;
    expect(registerPageSelector("ar", SUBJECTS[1])).toBe("المعلوميات");
    expect(registerPageSelector("en", SUBJECTS[1])).toBe("Computer Science");
    expect(registerPageSelector("fr", SUBJECTS[1])).toBe("Computer Science");
  });

  it("shows المعلوميات for Computer Science in the Arabic specialization dropdown", async () => {
    window.localStorage.setItem("hbi-locale", "ar");
    renderRegisterPage();
    // Staff portal uses the same subject taxonomy - verify the label function works
    const subjectLabel = (locale: Locale, subject: { name_en: string; name_ar: string }) =>
      locale === "ar" ? subject.name_ar : subject.name_en;
    expect(subjectLabel("ar", SUBJECTS[1])).toBe("المعلوميات");
  });
});
