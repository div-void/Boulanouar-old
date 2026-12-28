import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StaffRegisterPage } from "../pages/auth/StaffRegisterPage";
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

const SUBJECTS = [
  { id: "subject-mat", name_en: "Mathematics", name_ar: "الرياضيات", code: "MAT" },
  { id: "subject-eps", name_en: "Physical Education / Sports", name_ar: "التربية البدنية والرياضية", code: "EPS" }
];

const OPTIONS = {
  branches: [],
  academic_year: { id: "ay-1", name: "2026/2027" },
  levels: [
    { id: "level-1", name_en: "First Middle School", name_ar: "السنة الأولى إعدادي", code: "1AC", requires_branch: false },
    { id: "level-2", name_en: "Second Middle School", name_ar: "السنة الثانية إعدادي", code: "2AC", requires_branch: false }
  ],
  classes: [
    { id: "cls-1a", name: "1AC1", room: "B1", level_id: "level-1", branch_id: null },
    { id: "cls-1b", name: "1AC2", room: null, level_id: "level-1", branch_id: null },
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
              <StaffRegisterPage />
            </ToastProvider>
          </AuthProvider>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>
  );
}

function mockAuthMe() {
  mockedApi.mockImplementation((path: string) => {
    if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "t@t.com", full_name: "T", role: "TEACHER", institution: null });
    return Promise.resolve({});
  });
}

async function fillAccountFields(user: ReturnType<typeof userEvent.setup>) {
  await user.type(document.getElementById("staff-reg-first-name") as HTMLInputElement, "Jane");
  await user.type(document.getElementById("staff-reg-last-name") as HTMLInputElement, "Teacher");
  await user.type(document.getElementById("staff-reg-email") as HTMLInputElement, "jane@t.com");
  await user.type(document.getElementById("staff-reg-password") as HTMLInputElement, "strongpassword1");
  await user.type(document.getElementById("staff-reg-confirm") as HTMLInputElement, "strongpassword1");
  await user.type(document.getElementById("staff-reg-invitation-code") as HTMLInputElement, "HBI-CODE");
}

describe("StaffRegisterPage teaching assignment steps", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
    mockedApi.mockReset();
    vi.spyOn(endpoints.authApi, "subjects").mockResolvedValue(SUBJECTS);
    vi.spyOn(endpoints.academicPublicApi, "registrationOptions").mockResolvedValue(OPTIONS);
  });

  it("shows subjects first, levels second, classes third — nothing preselected", async () => {
    renderPage();
    await waitFor(() => {
      // Stepper + step headings carry the same labels — all three steps exist.
      expect(screen.getAllByText(/Subjects you teach/i).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/Education levels/i).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/^Classes$/i).length).toBeGreaterThan(0);
    });
    // No subject or level is preselected.
    const checked = document.querySelectorAll("input[type=checkbox]:checked");
    expect(checked.length).toBe(0);
    // Step 3 asks for a level first.
    expect(screen.getByText(/Select an education level in step 2/i)).toBeTruthy();
  });

  it("loads and toggles multiple subjects", async () => {
    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByText("Physical Education / Sports")).toBeTruthy();
    });

    await user.click(screen.getByText("Physical Education / Sports"));
    await user.click(screen.getByText("Mathematics"));
    await waitFor(() => {
      expect(document.querySelectorAll("input[type=checkbox]:checked").length).toBe(2);
    });

    // Toggling off works too.
    await user.click(screen.getByText("Mathematics"));
    await waitFor(() => {
      expect(document.querySelectorAll("input[type=checkbox]:checked").length).toBe(1);
    });
  });

  it("shows a retry action when subjects fail to load", async () => {
    vi.spyOn(endpoints.authApi, "subjects").mockRejectedValue(new Error("network"));
    renderPage();
    await waitFor(
      () => {
        expect(screen.getByText(/Could not load the data/i)).toBeTruthy();
      },
      { timeout: 5000 }
    );
    expect(screen.getByRole("button", { name: /Retry/i })).toBeTruthy();
  });

  it("shows a retry action when levels fail to load", async () => {
    vi.spyOn(endpoints.academicPublicApi, "registrationOptions").mockRejectedValue(new Error("network"));
    renderPage();
    await waitFor(
      () => {
        expect(screen.getByText(/Could not load the data/i)).toBeTruthy();
      },
      { timeout: 5000 }
    );
    expect(screen.getByRole("button", { name: /Retry/i })).toBeTruthy();
  });

  it("shows an empty state when no levels are returned", async () => {
    vi.spyOn(endpoints.academicPublicApi, "registrationOptions").mockResolvedValue({ academic_year: null, levels: [], branches: [], classes: [] });
    renderPage();
    await waitFor(() => {
      expect(screen.getByText(/No education levels are available/i)).toBeTruthy();
    });
  });

  it("filters class selectors by the selected level", async () => {
    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByText("First Middle School")).toBeTruthy();
    });

    await user.click(screen.getByText("Second Middle School"));
    await waitFor(() => {
      const classSelect = document.querySelector("select[aria-label^='Classes']") as HTMLSelectElement;
      const values = Array.from(classSelect.options).map((o) => o.value);
      expect(values).toContain("cls-2a");
      expect(values).not.toContain("cls-1a");
    });
  });

  it("adds and removes class assignments, preventing duplicates", async () => {
    mockAuthMe();

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByText("First Middle School")).toBeTruthy();
    });

    // Select subject + level, then add two classes.
    await user.click(screen.getByText("Physical Education / Sports"));
    await user.click(screen.getByText("First Middle School"));

    const classSelect = document.querySelector("select[aria-label^='Classes']") as HTMLSelectElement;
    await user.selectOptions(classSelect, "cls-1a");
    await user.click(screen.getByRole("button", { name: /^Add class$/i }));
    await waitFor(() => {
      expect(document.body.textContent).toContain("First Middle School (1AC) — 1AC1");
    });

    // The added class disappears from the dropdown (duplicate prevention).
    await waitFor(() => {
      const values = Array.from(classSelect.options).map((o) => o.value);
      expect(values).not.toContain("cls-1a");
      expect(values).toContain("cls-1b");
    });

    // Adding the last class of the level swaps the selector for the
    // "all classes added" state.
    await user.selectOptions(classSelect, "cls-1b");
    await user.click(screen.getByRole("button", { name: /^Add class$/i }));
    await waitFor(() => {
      expect(screen.getByText(/Every class of this level has been added/i)).toBeTruthy();
    });

    // Remove the first assignment — the selector returns with cls-1a.
    await user.click(screen.getAllByRole("button", { name: /Remove/i })[0]);
    await waitFor(() => {
      expect(document.body.textContent ?? "").not.toContain("First Middle School (1AC) — 1AC1");
      const select = document.querySelector("select[aria-label^='Classes']") as HTMLSelectElement;
      expect(Array.from(select.options).map((o) => o.value)).toContain("cls-1a");
    });

    await fillAccountFields(user);
    await user.click(screen.getByRole("button", { name: /Create account|Sign up|Créer un compte/i }));

    await waitFor(() => {
      const redeemCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/invitations/redeem");
      expect(redeemCall).toBeTruthy();
      const body = JSON.parse((redeemCall![1] as { body?: string }).body as string);
      expect(body.full_name).toBe("Jane Teacher");
      expect(body.subject_ids).toEqual(["subject-eps"]);
      expect(body.level_ids).toEqual(["level-1"]);
      expect(body.assignments).toEqual([{ class_id: "cls-1b" }]);
    });
  });

  it("requires email OTP verification before creating the staff account", async () => {
    // Phase 1 answers with the OTP handle — the page shows the verification
    // step and does NOT log in automatically.
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "t@t.com", full_name: "T", role: "TEACHER", institution: null });
      if (path === "/invitations/redeem") {
        return Promise.resolve({ status: "otp_required", email: "jane@t.com", pending_token: "pending-123" });
      }
      return Promise.resolve({});
    });

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByText("Physical Education / Sports")).toBeTruthy();
    });
    await user.click(screen.getByText("Physical Education / Sports"));
    await user.click(screen.getByText("First Middle School"));
    await fillAccountFields(user);
    await user.click(screen.getByRole("button", { name: /Create account|Sign up|Créer un compte/i }));

    // The OTP step appears; no verify call has been made yet.
    await waitFor(() => {
      expect(screen.getByText(/Verify your email/i)).toBeTruthy();
    });
    const verifyCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/invitations/redeem/verify");
    expect(verifyCall).toBeUndefined();

    // Completing the code calls redeem/verify and logs in.
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "jane@t.com", full_name: "Jane Teacher", role: "TEACHER", institution: null });
      if (path === "/invitations/redeem/verify") return Promise.resolve({ access_token: "a", refresh_token: "r" });
      return Promise.resolve({});
    });
    const otpInput = screen.getByRole("textbox", { name: /verification code/i }) as HTMLInputElement;
    await user.type(otpInput, "123456");
    await user.click(screen.getByRole("button", { name: /Verify and create account/i }));

    await waitFor(() => {
      const verifyCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/invitations/redeem/verify");
      expect(verifyCall).toBeTruthy();
      const body = JSON.parse((verifyCall![1] as { body?: string }).body as string);
      expect(body.pending_token).toBe("pending-123");
      expect(body.code).toBe("123456");
      expect(body.password).toBe("strongpassword1");
    });
  });

  it("shows a helpful empty state when the selected level has no classes", async () => {
    vi.spyOn(endpoints.academicPublicApi, "registrationOptions").mockResolvedValue({
      academic_year: { id: "ay-1", name: "2026/2027" },
      levels: [{ id: "level-1", name_en: "First Middle School", name_ar: "السنة الأولى إعدادي", code: "1AC", requires_branch: false }],
      branches: [],
      classes: []
    });
    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByText("First Middle School")).toBeTruthy();
    });
    await user.click(screen.getByText("First Middle School"));
    await waitFor(() => {
      expect(screen.getByText(/This level has no classes yet/i)).toBeTruthy();
    });
  });

  it("disables submission while data is loading", async () => {
    // Never-resolving queries keep the form in its loading state.
    vi.spyOn(endpoints.authApi, "subjects").mockReturnValue(new Promise(() => {}));
    vi.spyOn(endpoints.academicPublicApi, "registrationOptions").mockReturnValue(new Promise(() => {}));
    renderPage();
    await waitFor(() => {
      const submit = screen.getByRole("button", { name: /Create account|Sign up|Créer un compte/i });
      expect((submit as HTMLButtonElement).disabled).toBe(true);
    });
  });

  it("renders the steps in Arabic RTL without layout breakage", async () => {
    window.localStorage.setItem("hbi-locale", "ar");
    renderPage();
    await waitFor(() => {
      expect(screen.getAllByText(/المواد التي تدرّسها/i).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/المستويات التعليمية/i).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/الأقسام/i).length).toBeGreaterThan(0);
    });
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");
    // The account section and steps are present in Arabic too.
    expect(screen.getByText(/بيانات الحساب/i)).toBeTruthy();
  });
});
