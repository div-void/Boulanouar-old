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
  { id: "subject-phy", name_en: "Physics", name_ar: "الفيزياء", code: "PHY" },
  { id: "subject-cs", name_en: "Computer Science", name_ar: "المعلوميات", code: "CS" }
];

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

describe("RegisterPage public portal separation", () => {
  beforeEach(() => {
    mockedApi.mockReset();
    mockedApi.mockImplementation((path: string) => {
      if (path === "/subjects") return Promise.resolve(SUBJECTS);
      return Promise.resolve({});
    });
  });

  it("does not show TEACHER or ADMIN role options", async () => {
    renderPage();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    const roleSelect = document.getElementById("reg-role") as HTMLSelectElement;
    const optionValues = Array.from(roleSelect.options).map((o) => o.value);
    expect(optionValues).not.toContain("TEACHER");
    expect(optionValues).not.toContain("ADMIN");
    expect(optionValues).toContain("USER");
    expect(optionValues).toContain("STUDENT");
    expect(optionValues).toContain("PARENT");
  });

  it("does not show invitation code field", async () => {
    renderPage();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    expect(document.getElementById("reg-invitation-code")).toBeNull();
  });

  it("does not show subject dropdown", async () => {
    renderPage();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    expect(document.getElementById("reg-subject")).toBeNull();
  });

  it("shows a link to the staff portal", async () => {
    renderPage();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    const staffLink = screen.getByText(/Staff portal login|تسجيل دخول الموظفين|Connexion portail du personnel/i);
    expect(staffLink).toBeTruthy();
    expect(staffLink.closest("a")?.getAttribute("href")).toBe("/staff/login");
  });

  it("allows registration as USER", async () => {
    const { container } = renderPage();
    const user = userEvent.setup();
    await user.type(container.ownerDocument.getElementById("reg-name") as HTMLInputElement, "Test User");
    await user.type(document.getElementById("reg-email") as HTMLInputElement, "test@example.com");
    await user.type(document.getElementById("reg-password") as HTMLInputElement, "strongpassword1");
    await user.type(document.getElementById("reg-confirm") as HTMLInputElement, "strongpassword1");

    mockedApi.mockResolvedValueOnce({ access_token: "a", refresh_token: "r" });
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "test@example.com", full_name: "Test", role: "USER", institution: null });
      return Promise.resolve({});
    });

    await user.click(screen.getByRole("button", { name: /إنشاء حساب|sign up|Créer un compte/i }));

    await waitFor(() => {
      const registerCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/auth/register");
      expect(registerCall).toBeTruthy();
      const payload = registerCall![1] as { body?: string };
      const body = JSON.parse(payload.body as string);
      expect(body.requested_role).toBe("USER");
    });
  });

  it("allows registration as STUDENT", async () => {
    const { container } = renderPage();
    const user = userEvent.setup();
    await user.type(container.ownerDocument.getElementById("reg-name") as HTMLInputElement, "Test Student");
    await user.type(document.getElementById("reg-email") as HTMLInputElement, "student@example.com");
    await user.type(document.getElementById("reg-password") as HTMLInputElement, "strongpassword1");
    await user.type(document.getElementById("reg-confirm") as HTMLInputElement, "strongpassword1");
    await user.selectOptions(document.getElementById("reg-role") as HTMLSelectElement, "STUDENT");

    mockedApi.mockResolvedValueOnce({ access_token: "a", refresh_token: "r" });
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "student@example.com", full_name: "Test", role: "STUDENT", institution: null });
      return Promise.resolve({});
    });

    await user.click(screen.getByRole("button", { name: /إنشاء حساب|sign up|Créer un compte/i }));

    await waitFor(() => {
      const registerCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/auth/register");
      expect(registerCall).toBeTruthy();
      const payload = registerCall![1] as { body?: string };
      const body = JSON.parse(payload.body as string);
      expect(body.requested_role).toBe("STUDENT");
    });
  });

  it("shows the baccalaureate branches when Common Core is selected", async () => {
    mockedApi.mockImplementation((path: string) => {
      if (path === "/academic/registration-options") {
        return Promise.resolve({
          academic_year: { id: "y1", name: "2026/2027" },
          levels: [
            {
              id: "tc",
              name_en: "Common Core",
              name_ar: "الجذع المشترك",
              code: "TC",
              requires_branch: true
            }
          ],
          branches: [
            { id: "b-sci", name_en: "Sciences", name_ar: "العلوم", code: "SCI", level_id: "tc", parent_branch_id: null },
            { id: "b-art", name_en: "Arts and Humanities", name_ar: "الآداب والعلوم الإنسانية", code: "ART", level_id: "tc", parent_branch_id: null }
          ],
          classes: [
            { id: "c-sci", name: "TC1", room: null, level_id: "tc", branch_id: "b-sci" },
            { id: "c-art", name: "TC2", room: null, level_id: "tc", branch_id: "b-art" }
          ]
        });
      }
      return Promise.resolve({});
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

    const branchSelect = await waitFor(() => {
      const element = document.getElementById("reg-branch") as HTMLSelectElement | null;
      expect(element).toBeTruthy();
      return element!;
    });
    const branchValues = Array.from(branchSelect.options).map((option) => option.value);
    expect(branchValues).toContain("b-sci");
    expect(branchValues).toContain("b-art");
    expect(["اختر الشعبة", "Select a branch", "Sélectionner une branche"]).toContain(branchSelect.options[0].textContent);
  });

  it("does not load subjects on public registration (staff only)", async () => {
    renderPage();
    await waitFor(() => {
      expect(document.getElementById("reg-role")).toBeTruthy();
    });
    // Subjects are only loaded in the staff portal, not public registration
    expect(mockedApi).not.toHaveBeenCalledWith("/subjects");
  });
});
