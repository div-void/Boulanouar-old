import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StudentOnboardingPage } from "../pages/auth/StudentOnboardingPage";
import { I18nProvider } from "../contexts/I18nContext";
import { ToastProvider } from "../contexts/ToastContext";
import { AuthProvider } from "../contexts/AuthContext";
import { api } from "../api/client";
import * as endpoints from "../api/endpoints";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    api: vi.fn()
  };
});

const mockedApi = vi.mocked(api);

const OPTIONS = {
  academic_year: { id: "ay-1", name: "2026/2027" },
  levels: [
    { id: "level-1", name_en: "First Middle School", name_ar: "السنة الأولى إعدادي", code: "1AC", requires_branch: false }
  ],
  branches: [],
  classes: [{ id: "cls-1a", name: "1AC1", room: "B1", level_id: "level-1", branch_id: null }]
};

function renderPage(hash = "#onboarding=token-123") {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <MemoryRouter initialEntries={[`/auth/student-onboarding${hash}`]}>
          <AuthProvider>
            <ToastProvider>
              <StudentOnboardingPage />
            </ToastProvider>
          </AuthProvider>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>
  );
}

describe("StudentOnboardingPage", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
    mockedApi.mockReset();
    vi.spyOn(endpoints.academicPublicApi, "registrationOptions").mockResolvedValue(OPTIONS);
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "s@gmail.com", full_name: "S", role: "STUDENT", institution: null });
      return Promise.resolve({});
    });
  });

  it("shows an expired-state message when the onboarding handle is missing", async () => {
    renderPage("#");
    await waitFor(() => {
      expect(screen.getByText(/onboarding session is invalid or has expired/i)).toBeTruthy();
    });
  });

  it("sends the OTP and verifies it to activate the student account", async () => {
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "s@gmail.com", full_name: "Geo Student", role: "STUDENT", institution: null });
      if (path === "/auth/student-onboarding/send-code") return Promise.resolve({ status: "sent", email: "s@gmail.com" });
      if (path === "/auth/student-onboarding/complete") return Promise.resolve({ access_token: "a", refresh_token: "r" });
      return Promise.resolve({});
    });

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByText(/Complete your student registration/i)).toBeTruthy();
    });

    await user.type(document.getElementById("ob-first-name") as HTMLInputElement, "Geo");
    await user.type(document.getElementById("ob-last-name") as HTMLInputElement, "Student");
    await user.selectOptions(document.getElementById("ob-level") as HTMLSelectElement, "level-1");
    await user.selectOptions(document.getElementById("ob-class") as HTMLSelectElement, "cls-1a");
    await user.click(screen.getByRole("button", { name: /Send verification code/i }));

    // The OTP step appears after the code is sent.
    await waitFor(() => {
      expect(screen.getByText(/Verify your email/i)).toBeTruthy();
    });

    const otpInput = screen.getByRole("textbox", { name: /verification code/i }) as HTMLInputElement;
    await user.type(otpInput, "123456");
    await user.click(screen.getByRole("button", { name: /Verify and create account/i }));

    await waitFor(() => {
      const completeCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/auth/student-onboarding/complete");
      expect(completeCall).toBeTruthy();
      const body = JSON.parse((completeCall![1] as { body?: string }).body as string);
      expect(body.onboarding_token).toBe("token-123");
      expect(body.code).toBe("123456");
      expect(body.level_id).toBe("level-1");
      expect(body.class_id).toBe("cls-1a");
    });
  });

  it("shows a backend error when the OTP is wrong without activating the account", async () => {
    const { ApiError } = await import("../api/client");
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "s@gmail.com", role: "STUDENT", institution: null, full_name: "S" });
      if (path === "/auth/student-onboarding/send-code") return Promise.resolve({ status: "sent", email: "s@gmail.com" });
      if (path === "/auth/student-onboarding/complete") {
        return Promise.reject(new ApiError(400, "Invalid verification code"));
      }
      return Promise.resolve({});
    });

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByText(/Complete your student registration/i)).toBeTruthy();
    });
    await user.type(document.getElementById("ob-first-name") as HTMLInputElement, "Geo");
    await user.type(document.getElementById("ob-last-name") as HTMLInputElement, "Student");
    await user.selectOptions(document.getElementById("ob-level") as HTMLSelectElement, "level-1");
    await user.selectOptions(document.getElementById("ob-class") as HTMLSelectElement, "cls-1a");
    await user.click(screen.getByRole("button", { name: /Send verification code/i }));
    await waitFor(() => {
      expect(screen.getByText(/Verify your email/i)).toBeTruthy();
    });
    const otpInput = screen.getByRole("textbox", { name: /verification code/i }) as HTMLInputElement;
    await user.type(otpInput, "000000");
    await user.click(screen.getByRole("button", { name: /Verify and create account/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Invalid verification code");
    });
    // The verification was attempted but no token pair was issued.
    expect(mockedApi.mock.calls.filter((call) => String(call[0]) === "/auth/student-onboarding/complete").length).toBeGreaterThan(0);
  });
});
