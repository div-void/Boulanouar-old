import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { I18nProvider } from "../contexts/I18nContext";
import { ToastProvider } from "../contexts/ToastContext";
import { TeacherAssessmentsPage } from "../pages/dashboards/TeacherAssessmentsPage";
import { ParentDashboard } from "../pages/dashboards/ParentDashboard";
import * as endpoints from "../api/endpoints";

vi.mock("../contexts/AuthContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../contexts/AuthContext")>();
  return {
    ...actual,
    useAuth: () => ({ status: "authenticated", user: { id: "u-1", email: "p@t.local", full_name: "Parent One", role: "PARENT" }, uiRole: "PARENT" }),
  };
});

/** Renders a page inside the full provider stack. */
function renderPage(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <I18nProvider>
        <ToastProvider>
          <MemoryRouter>{ui}</MemoryRouter>
        </ToastProvider>
      </I18nProvider>
    </QueryClientProvider>
  );
}

const ASSIGNMENTS = [
  {
    id: "asg-1",
    subject: { id: "sub-mat", name_en: "Mathematics", name_ar: "الرياضيات" },
    class: { id: "cls-1a", name: "1A" },
    level: { name_en: "First Middle School", name_ar: "السنة الأولى إعدادي" },
    academic_year: { id: "ay-1", name: "2026/2027" },
  },
  {
    id: "asg-2",
    subject: { id: "sub-phy", name_en: "Physics", name_ar: "الفيزياء" },
    class: { id: "cls-2a", name: "2A" },
    level: { name_en: "Second Middle School", name_ar: "السنة الثانية إعدادي" },
    academic_year: { id: "ay-1", name: "2026/2027" },
  },
];

const ASSESSMENTS = [
  {
    id: "a-1",
    title: "Mathematics Exam A",
    description: null,
    assessment_type: "exam" as const,
    subject_id: "sub-mat",
    academic_level: null,
    term: "term1",
    event_date: "2026-10-15",
    event_time: "10:00",
    instructions: null,
    is_published: true,
    is_open: true,
    target_class_id: "cls-1a",
    is_public: false,
  },
  {
    id: "a-2",
    title: "Public Math Contest",
    description: null,
    assessment_type: "test" as const,
    subject_id: "sub-mat",
    academic_level: null,
    term: null,
    event_date: "2026-11-01",
    event_time: null,
    instructions: null,
    is_published: true,
    is_open: true,
    target_class_id: null,
    is_public: true,
  },
];

describe("TeacherAssessmentsPage academic targeting", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
  });

  it("shows the target class (not raw ids) for class-targeted assessments", async () => {
    vi.spyOn(endpoints.teacherApi, "listAssessments").mockResolvedValue(ASSESSMENTS);
    vi.spyOn(endpoints.teacherApi, "listAssignments").mockResolvedValue(ASSIGNMENTS);
    vi.spyOn(endpoints.teacherApi, "subjects").mockResolvedValue([]);

    renderPage(<TeacherAssessmentsPage />);

    await waitFor(() => {
      expect(screen.getByText("Mathematics Exam A")).toBeTruthy();
    });
    // Targeted assessment shows the real class name, not a UUID or enum.
    expect(screen.getByText(/First Middle School — 1A/)).toBeTruthy();
    // Public assessment renders the localized "everyone" label.
    expect(screen.getByText(/Everyone/)).toBeTruthy();
    // Raw backend values never leak into the UI.
    expect(screen.queryByText(/cls-1a/)).toBeNull();
    expect(screen.queryByText(/term1/)).toBeNull();
  });

  it("renders translated assessment type labels", async () => {
    vi.spyOn(endpoints.teacherApi, "listAssessments").mockResolvedValue(ASSESSMENTS);
    vi.spyOn(endpoints.teacherApi, "listAssignments").mockResolvedValue(ASSIGNMENTS);
    vi.spyOn(endpoints.teacherApi, "subjects").mockResolvedValue([]);

    renderPage(<TeacherAssessmentsPage />);

    await waitFor(() => {
      expect(screen.getByText("Mathematics Exam A")).toBeTruthy();
    });
    // The meta line renders the translated type before the date.
    expect(screen.getByText(/Exam2026-10-15/)).toBeTruthy();
    expect(screen.getByText(/Test2026-11-01/)).toBeTruthy();
  });
});

describe("ParentDashboard linked children", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
  });

  it("renders linked children with their class/level/year context", async () => {
    vi.spyOn(endpoints.parentApi, "dashboard").mockResolvedValue({
      children: [
        {
          id: "st-1",
          full_name: "Student One",
          student_number: "SN-1",
          date_of_birth: null,
          classes: [
            {
              id: "cls-1a",
              name: "1A",
              level: { name_en: "First Middle School", name_ar: "السنة الأولى إعدادي" },
              academic_year: "2026/2027",
            },
          ],
        },
      ],
      assessments: [],
      materials: [],
    });

    renderPage(<ParentDashboard />);

    await waitFor(() => {
      expect(screen.getByText("Student One")).toBeTruthy();
    });
    expect(screen.getByText(/First Middle School — 1A · 2026\/2027/)).toBeTruthy();
  });

  it("renders the empty state when no children are linked", async () => {
    vi.spyOn(endpoints.parentApi, "dashboard").mockResolvedValue({
      children: [],
      assessments: [],
      materials: [],
    });

    renderPage(<ParentDashboard />);

    await waitFor(() => {
      expect(screen.getByText(/No linked children/)).toBeTruthy();
    });
  });
});
