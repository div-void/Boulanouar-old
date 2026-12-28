import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { I18nProvider } from "../contexts/I18nContext";
import { ToastProvider } from "../contexts/ToastContext";
import { AcademicManagePage } from "../pages/dashboards/AcademicManagePage";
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

const STRUCTURE = {
  academic_years: [{ id: "ay-1", name: "2026/2027", is_active: true, starts_on: null, ends_on: null }],
  levels: [
    { id: "level-1", name_en: "First Middle School", name_ar: "السنة الأولى إعدادي", stage: "middle", code: "1AC", requires_branch: false, next_class_name: "1AC3" },
    { id: "level-2", name_en: "Second Middle School", name_ar: "السنة الثانية إعدادي", stage: "middle", code: "2AC", requires_branch: false, next_class_name: "2AC3" }
  ],
  classes: [
    { id: "cls-1a", name: "1AC1", room: "B1", level: { id: "level-1", name_en: "First Middle School", name_ar: "السنة الأولى إعدادي" }, academic_year: { id: "ay-1", name: "2026/2027" }, branch: null },
    { id: "cls-1b", name: "1AC2", room: null, level: { id: "level-1", name_en: "First Middle School", name_ar: "السنة الأولى إعدادي" }, academic_year: { id: "ay-1", name: "2026/2027" }, branch: null },
    { id: "cls-2a", name: "2AC1", room: null, level: { id: "level-2", name_en: "Second Middle School", name_ar: "السنة الثانية إعدادي" }, academic_year: { id: "ay-1", name: "2026/2027" }, branch: null }
  ]
};

const PEOPLE = {
  students: [{ id: "st-1", name: "Student One", student_number: "SN-1" }],
  parents: [{ id: "pa-1", name: "Parent One", email: "p@t.com" }],
  teachers: [{ id: "te-1", name: "Teacher One", email: "t@t.com", employee_number: null }],
  subjects: [{ id: "sub-mat", name_en: "Mathematics", name_ar: "الرياضيات" }]
};

function renderPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <ToastProvider>
          <MemoryRouter>
            <AcademicManagePage />
          </MemoryRouter>
        </ToastProvider>
      </I18nProvider>
    </QueryClientProvider>
  );
}

describe("AcademicManagePage class management", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
    vi.spyOn(endpoints.academicAdminApi, "structure").mockResolvedValue(STRUCTURE);
    vi.spyOn(endpoints.academicAdminApi, "people").mockResolvedValue(PEOPLE);
    vi.spyOn(endpoints.academicAdminApi, "listAssignments").mockResolvedValue([]);
    vi.spyOn(endpoints.academicAdminApi, "listParentLinks").mockResolvedValue([]);
    vi.spyOn(endpoints.academicAdminApi, "listBranches").mockResolvedValue([]);
  });

  it("displays classes grouped under their education levels with canonical names", async () => {
    renderPage();
    await waitFor(() => {
      expect(screen.getByText("First Middle School")).toBeTruthy();
      expect(screen.getByText("Second Middle School")).toBeTruthy();
    });
    // Level — class chips use the canonical naming convention.
    expect(screen.getByText(/First Middle School — 1AC1/)).toBeTruthy();
    expect(screen.getByText(/First Middle School — 1AC2/)).toBeTruthy();
    expect(screen.getByText(/Second Middle School — 2AC1/)).toBeTruthy();
    // No generic A/B group names remain.
    expect(screen.queryByText(/^A$/)).toBeNull();
    expect(screen.queryByText(/^B$/)).toBeNull();
  });

  it("offers an add-class action for every level", async () => {
    renderPage();
    await waitFor(() => {
      expect(screen.getByText("First Middle School")).toBeTruthy();
    });
    const addButtons = screen.getAllByRole("button", { name: /Add class/i });
    expect(addButtons.length).toBe(2); // one per level
  });

  it("creates a class under the selected level via the backend, prefilled with the suggested name", async () => {
    mockedApi.mockImplementation((path: string, options?: RequestInit) => {
      if (path === "/academic/classes" && options?.method === "POST") {
        return Promise.resolve({
          id: "cls-1c",
          name: "1AC3",
          room: null,
          level: { id: "level-1", name_en: "First Middle School", name_ar: "السنة الأولى إعدادي" },
          academic_year: { id: "ay-1", name: "2026/2027" }
        });
      }
      return Promise.resolve({});
    });

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getAllByRole("button", { name: /Add class/i }).length).toBe(2);
    });

    await user.click(screen.getAllByRole("button", { name: /Add class/i })[0]);
    // The modal prefills the server-suggested next class name.
    await waitFor(() => {
      expect((document.getElementById("cm-name") as HTMLInputElement).value).toBe("1AC3");
    });
    await user.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() => {
      const createCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/academic/classes");
      expect(createCall).toBeTruthy();
      const body = JSON.parse((createCall![1] as { body?: string }).body as string);
      expect(body).toEqual({ name: "1AC3", level_id: "level-1", room: undefined });
    });
  });

  it("surfaces the duplicate-class error from the backend", async () => {
    const { ApiError } = await import("../api/client");
    vi.spyOn(endpoints.academicAdminApi, "createClass").mockRejectedValue(
      new ApiError(409, "A class with this name already exists in this level and academic year")
    );

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getAllByRole("button", { name: /Add class/i }).length).toBe(2);
    });

    await user.click(screen.getAllByRole("button", { name: /Add class/i })[0]);
    await user.type(document.getElementById("cm-name") as HTMLInputElement, "1A");
    await user.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() => {
      expect(document.body.textContent).toContain("already exists in this level and academic year");
    });
  });

  it("requires a branch when creating a class in a branch-based level", async () => {
    const branchStructure = {
      ...STRUCTURE,
      levels: [
        {
          id: "level-tc",
          name_en: "Common Core",
          name_ar: "الجذع المشترك",
          stage: "high",
          code: "TC",
          requires_branch: true,
          next_class_name: "TC2"
        }
      ],
      classes: [
        {
          id: "cls-tc1",
          name: "TC1",
          room: null,
          level: { id: "level-tc", name_en: "Common Core", name_ar: "الجذع المشترك" },
          academic_year: { id: "ay-1", name: "2026/2027" },
          branch: { id: "br-sci", name_en: "Sciences", name_ar: "العلوم", code: "SCI" }
        }
      ]
    };
    vi.mocked(endpoints.academicAdminApi.structure).mockResolvedValue(branchStructure);
    vi.mocked(endpoints.academicAdminApi.listBranches).mockResolvedValue([
      { id: "br-sci", name_en: "Sciences", name_ar: "العلوم", code: "SCI", level_id: "level-tc", parent_branch_id: null, is_active: true },
      { id: "br-art", name_en: "Arts and Humanities", name_ar: "الآداب والعلوم الإنسانية", code: "ART", level_id: "level-tc", parent_branch_id: null, is_active: true }
    ]);
    mockedApi.mockImplementation((path: string, options?: RequestInit) => {
      if (path === "/academic/classes" && options?.method === "POST") {
        return Promise.resolve({
          id: "cls-tc2",
          name: "TC2",
          room: null,
          level: { id: "level-tc", name_en: "Common Core", name_ar: "الجذع المشترك" },
          academic_year: { id: "ay-1", name: "2026/2027" },
          branch: { id: "br-art", name_en: "Arts and Humanities", name_ar: "الآداب والعلوم الإنسانية", code: "ART" }
        });
      }
      return Promise.resolve({});
    });

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getAllByText("Common Core").length).toBeGreaterThan(0);
    });
    await user.click(screen.getByRole("button", { name: /Add class/i }));

    await waitFor(() => {
      expect(document.getElementById("cm-branch")).toBeTruthy();
    });
    const saveButton = screen.getByRole("button", { name: /^Save$/i });
    expect((saveButton as HTMLButtonElement).disabled).toBe(true);

    await user.selectOptions(document.getElementById("cm-branch") as HTMLSelectElement, "br-art");
    await user.click(saveButton);

    await waitFor(() => {
      const createCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/academic/classes");
      expect(createCall).toBeTruthy();
      const body = JSON.parse((createCall![1] as { body?: string }).body as string);
      expect(body.branch_id).toBe("br-art");
    });
  });
});
