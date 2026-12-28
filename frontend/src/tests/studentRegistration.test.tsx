import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RegisterPage } from "../pages/auth/RegisterPage";
import { I18nProvider } from "../contexts/I18nContext";
import { ToastProvider } from "../contexts/ToastContext";
import { AuthProvider } from "../contexts/AuthContext";
import { api } from "../api/client";
import * as endpoints from "../api/endpoints";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    api: vi.fn(),
  };
});

const mockedApi = vi.mocked(api);

const OPTIONS = {
  academic_year: { id: "ay-1", name: "2026/2027" },
  levels: [
    { id: "level-1", name_en: "First Middle School", name_ar: "السنة الأولى إعدادي", code: "1AC", requires_branch: false },
    { id: "level-2", name_en: "Second Middle School", name_ar: "السنة الثانية إعدادي", code: "2AC", requires_branch: false }
  ],
  branches: [],
  classes: [
    { id: "cls-1a", name: "1AC1", room: "B1", level_id: "level-1", branch_id: null },
    { id: "cls-2a", name: "2AC1", room: null, level_id: "level-2", branch_id: null }
  ]
};

function renderPage() {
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

describe("RegisterPage student enrollment", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
    mockedApi.mockReset();
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "t@t.com", full_name: "T", role: "STUDENT", institution: null });
      return Promise.resolve({});
    });
    vi.spyOn(endpoints.academicPublicApi, "registrationOptions").mockResolvedValue(OPTIONS);
  });

  it("shows level and class selects only for the STUDENT role", async () => {
    renderPage();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    // Default role is USER — no enrollment fields.
    expect(document.getElementById("reg-level")).toBeNull();
    expect(document.getElementById("reg-class")).toBeNull();

    await userEvent.selectOptions(document.getElementById("reg-role") as HTMLSelectElement, "STUDENT");
    await waitFor(() => {
      expect(document.getElementById("reg-level")).toBeTruthy();
      expect(document.getElementById("reg-class")).toBeTruthy();
    });
  });

  it("offers only classes under the chosen level", async () => {
    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    await user.selectOptions(document.getElementById("reg-role") as HTMLSelectElement, "STUDENT");
    await waitFor(() => {
      expect(document.getElementById("reg-level")).toBeTruthy();
    });

    const classSelect = document.getElementById("reg-class") as HTMLSelectElement;
    expect(classSelect.disabled).toBe(true);
    await user.selectOptions(document.getElementById("reg-level") as HTMLSelectElement, "level-2");
    await waitFor(() => {
      const values = Array.from(classSelect.options).map((o) => o.value);
      expect(values).toContain("cls-2a");
      expect(values).not.toContain("cls-1a");
    });
  });

  it("changing the level clears an incompatible class selection", async () => {
    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    await user.selectOptions(document.getElementById("reg-role") as HTMLSelectElement, "STUDENT");
    await waitFor(() => {
      expect(document.getElementById("reg-level")).toBeTruthy();
    });

    // Pick a class under level-1, then switch to level-2.
    await user.selectOptions(document.getElementById("reg-level") as HTMLSelectElement, "level-1");
    await user.selectOptions(document.getElementById("reg-class") as HTMLSelectElement, "cls-1a");
    expect((document.getElementById("reg-class") as HTMLSelectElement).value).toBe("cls-1a");

    await user.selectOptions(document.getElementById("reg-level") as HTMLSelectElement, "level-2");
    await waitFor(() => {
      expect((document.getElementById("reg-class") as HTMLSelectElement).value).toBe("");
    });
  });

  it("explains when the selected level has no classes yet", async () => {
    vi.spyOn(endpoints.academicPublicApi, "registrationOptions").mockResolvedValue({
      academic_year: { id: "ay-1", name: "2026/2027" },
      levels: [{ id: "level-1", name_en: "First Middle School", name_ar: "السنة الأولى إعدادي", code: "1AC", requires_branch: false }],
      branches: [],
      classes: []
    });
    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    await user.selectOptions(document.getElementById("reg-role") as HTMLSelectElement, "STUDENT");
    await waitFor(() => {
      expect(document.getElementById("reg-level")).toBeTruthy();
    });
    await user.selectOptions(document.getElementById("reg-level") as HTMLSelectElement, "level-1");
    await waitFor(() => {
      expect(screen.getByText(/the institution's administration must add the required class/i)).toBeTruthy();
    });
  });

  it("sends level_id and class_id with the student registration", async () => {
    // Student registration is email-OTP gated: the first call answers with
    // the otp_required handle and the verification step appears.
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "s@t.com", full_name: "S", role: "STUDENT", institution: null });
      if (path === "/auth/register") {
        return Promise.resolve({ status: "otp_required", email: "student.one@t.com", pending_token: "pending-abc" });
      }
      return Promise.resolve({});
    });

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });

    await user.type(document.getElementById("reg-name") as HTMLInputElement, "Student One");
    await user.type(document.getElementById("reg-email") as HTMLInputElement, "student.one@t.com");
    await user.type(document.getElementById("reg-password") as HTMLInputElement, "strongpassword1");
    await user.type(document.getElementById("reg-confirm") as HTMLInputElement, "strongpassword1");
    await user.selectOptions(document.getElementById("reg-role") as HTMLSelectElement, "STUDENT");
    await waitFor(() => {
      expect(document.getElementById("reg-level")).toBeTruthy();
    });
    await user.selectOptions(document.getElementById("reg-level") as HTMLSelectElement, "level-1");
    await user.selectOptions(document.getElementById("reg-class") as HTMLSelectElement, "cls-1a");

    await user.click(screen.getByRole("button", { name: /Create account|Sign up|Créer un compte/i }));

    await waitFor(() => {
      const registerCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/auth/register");
      expect(registerCall).toBeTruthy();
      const body = JSON.parse((registerCall![1] as { body?: string }).body as string);
      expect(body.requested_role).toBe("STUDENT");
      expect(body.level_id).toBe("level-1");
      expect(body.class_id).toBe("cls-1a");
    });

    // The OTP verification step is shown — no account is created yet.
    await waitFor(() => {
      expect(screen.getByText(/Verify your email/i)).toBeTruthy();
    });
    const verifyCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/auth/register/verify");
    expect(verifyCall).toBeUndefined();

    // Completing the code calls register/verify and logs in.
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "student.one@t.com", full_name: "Student One", role: "STUDENT", institution: null });
      if (path === "/auth/register/verify") return Promise.resolve({ access_token: "a", refresh_token: "r" });
      return Promise.resolve({});
    });
    const otpInput = screen.getByRole("textbox", { name: /verification code/i }) as HTMLInputElement;
    await user.type(otpInput, "123456");
    await user.click(screen.getByRole("button", { name: /Verify and create account/i }));

    await waitFor(() => {
      const verifyCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/auth/register/verify");
      expect(verifyCall).toBeTruthy();
      const body = JSON.parse((verifyCall![1] as { body?: string }).body as string);
      expect(body.pending_token).toBe("pending-abc");
      expect(body.code).toBe("123456");
    });
  });

  it("offers no Apple sign-in option", async () => {
    renderPage();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    expect(screen.queryByRole("button", { name: /Apple/i })).toBeNull();
    expect(screen.queryByText(/auth\.apple/)).toBeNull();
  });

  it("shows the backend enrollment validation error", async () => {
    const { ApiError } = await import("../api/client");
    mockedApi.mockRejectedValueOnce(new ApiError(422, "The selected class does not belong to the selected education level"));

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });

    await user.type(document.getElementById("reg-name") as HTMLInputElement, "Bad Match");
    await user.type(document.getElementById("reg-email") as HTMLInputElement, "bad@t.com");
    await user.type(document.getElementById("reg-password") as HTMLInputElement, "strongpassword1");
    await user.type(document.getElementById("reg-confirm") as HTMLInputElement, "strongpassword1");
    await user.selectOptions(document.getElementById("reg-role") as HTMLSelectElement, "STUDENT");
    await waitFor(() => {
      expect(document.getElementById("reg-level")).toBeTruthy();
    });
    await user.selectOptions(document.getElementById("reg-level") as HTMLSelectElement, "level-1");
    await user.selectOptions(document.getElementById("reg-class") as HTMLSelectElement, "cls-1a");

    await user.click(screen.getByRole("button", { name: /Create account|Sign up|Créer un compte/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("does not belong");
    });
  });

  it("explains when the selected branch has no classes yet", async () => {
    vi.mocked(endpoints.academicPublicApi.registrationOptions).mockResolvedValue({
      academic_year: { id: "ay-1", name: "2026/2027" },
      levels: [
        { id: "tc", name_en: "Common Core", name_ar: "الجذع المشترك", code: "TC", requires_branch: true }
      ],
      branches: [
        { id: "b-sci", name_en: "Sciences", name_ar: "العلوم", code: "SCI", level_id: "tc", parent_branch_id: null },
        { id: "b-art", name_en: "Arts and Humanities", name_ar: "الآداب والعلوم الإنسانية", code: "ART", level_id: "tc", parent_branch_id: null }
      ],
      classes: [
        { id: "c-sci", name: "TC1", room: null, level_id: "tc", branch_id: "b-sci" }
      ]
    });

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    await user.selectOptions(document.getElementById("reg-role") as HTMLSelectElement, "STUDENT");
    await waitFor(() => {
      expect(document.getElementById("reg-level")).toBeTruthy();
    });
    await user.selectOptions(document.getElementById("reg-level") as HTMLSelectElement, "tc");
    await waitFor(() => {
      expect(document.getElementById("reg-branch")).toBeTruthy();
    });

    await user.selectOptions(document.getElementById("reg-branch") as HTMLSelectElement, "b-art");
    await waitFor(() => {
      expect(document.body.textContent).toContain("No classes are available in this branch yet");
      expect(document.getElementById("reg-class")).toBeNull();
    });

    await user.selectOptions(document.getElementById("reg-branch") as HTMLSelectElement, "b-sci");
    await waitFor(() => {
      expect(document.getElementById("reg-class")).toBeTruthy();
    });
  });
});
