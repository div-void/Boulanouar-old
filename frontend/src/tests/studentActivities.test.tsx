import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StudentDashboard } from "../pages/dashboards/StudentDashboard";
import { SectionListPage } from "../pages/dashboards/SectionListPage";
import { I18nProvider } from "../contexts/I18nContext";
import { ToastProvider } from "../contexts/ToastContext";
import { AuthProvider } from "../contexts/AuthContext";
import { api } from "../api/client";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, api: vi.fn() };
});

const mockedApi = vi.mocked(api);

function renderWithProviders(ui: React.ReactNode, route = "/") {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <MemoryRouter initialEntries={[route]}>
          <AuthProvider>
            <ToastProvider>{ui}</ToastProvider>
          </AuthProvider>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>
  );
}

const STUDENT_OVERVIEW = {
  average: 15.5,
  progress: [12, 14, 15],
  schedule_today: [],
  assignments_due: [],
  activities: [
    { category: "sports", title: "Football tournament", date: "2026-10-01" },
    { category: "cultural", title: "Art workshop", date: "2026-10-02" }
  ],
  notifications: []
};

describe("Student activities restored", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
    mockedApi.mockReset();
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "s@t.com", full_name: "Sam Student", role: "STUDENT", institution: null });
      if (path === "/student/dashboard") return Promise.resolve(STUDENT_OVERVIEW);
      if (path === "/student/assessments") return Promise.resolve([]);
      if (path === "/student/materials") return Promise.resolve([]);
      if (path === "/student/activities") return Promise.resolve({ sports: [{ id: "a1", title: "Football", category: "sports" }], cultural: [] });
      return Promise.resolve({});
    });
  });

  it("shows the activities statistic on the student dashboard", async () => {
    renderWithProviders(<StudentDashboard />);
    // The activities count (2) is rendered as a StatCard value.
    await waitFor(() => {
      expect(screen.getByText("2")).toBeTruthy();
    });
  });

  it("renders the activities card with the student's activities", async () => {
    renderWithProviders(<StudentDashboard />);
    await waitFor(() => {
      expect(screen.getByText("Football tournament")).toBeTruthy();
    });
    expect(screen.getByText("Art workshop")).toBeTruthy();
  });
});

describe("Raw technical paths are never visible as labels", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
    mockedApi.mockReset();
    mockedApi.mockImplementation((path: string) => {
      if (path === "/auth/me") return Promise.resolve({ id: "u1", email: "s@t.com", full_name: "Sam", role: "STUDENT", institution: null });
      if (path === "/student/activities") return Promise.resolve({ sports: [{ id: "a1", title: "Football", category: "sports" }] });
      return Promise.resolve({});
    });
  });

  it("shows a proper translated label for the student activities section", async () => {
    renderWithProviders(<SectionListPage />, "/student/activities");
    await waitFor(() => {
      expect(screen.getByText("Activities")).toBeTruthy();
    });
    // The raw technical path must NOT appear as a visible label.
    expect(screen.queryByText(/student\/activities/)).toBeNull();
  });

  it("does not surface an unknown technical path as a visible label", async () => {
    renderWithProviders(<SectionListPage />, "/student/activate");
    await waitFor(() => {
      // Falls back to a proper "not found" message, never the raw path/key.
      expect(screen.getByText(/not found|coming soon/i)).toBeTruthy();
    });
    expect(screen.queryByText(/student\/activate/)).toBeNull();
    expect(screen.queryByText(/item\.activate/)).toBeNull();
  });
});
