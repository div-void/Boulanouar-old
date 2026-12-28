import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { I18nProvider } from "../contexts/I18nContext";
import { ToastProvider } from "../contexts/ToastContext";
import { InstitutionInfoCard } from "../pages/dashboards/InstitutionInfoCard";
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

const SETTINGS = {
  institution_name: "ثانوية الحسين بولانوار التأهلية",
  tagline: "نبني المعرفة",
  logo_url: null,
  favicon_url: null,
  hero_image_url: null,
  social_instagram: null,
  instagram_url: null,
  instagram_username: null,
  github_url: null,
  github_username: null,
  facebook_url: null,
  youtube_url: null,
  contact_email: "contact@school.example",
  contact_phone: "+212600000000",
  address: "Boulanouar City",
  opening_hours: "Mon–Fri 8:00–17:00"
};

function renderPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <ToastProvider>
          <MemoryRouter>
            <InstitutionInfoCard />
          </MemoryRouter>
        </ToastProvider>
      </I18nProvider>
    </QueryClientProvider>
  );
}

describe("InstitutionInfoCard", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
    vi.spyOn(endpoints.publicApi, "settings").mockResolvedValue(SETTINGS);
  });

  it("displays the saved institution identity", async () => {
    renderPage();
    await waitFor(() => {
      expect(document.body.textContent).toContain("ثانوية الحسين بولانوار التأهلية");
    });
    expect(document.body.textContent).toContain("contact@school.example");
    expect(document.body.textContent).toContain("Boulanouar City");
  });

  it("saves edits through the settings API", async () => {
    mockedApi.mockImplementation((path: string, options?: RequestInit) => {
      if (path === "/settings" && options?.method === "PATCH") {
        return Promise.resolve({ id: "ss-1", updated: ["institution_name"] });
      }
      return Promise.resolve({});
    });

    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect(document.body.textContent).toContain("ثانوية الحسين بولانوار التأهلية");
    });

    await user.click(screen.getByRole("button", { name: /^Edit$/i }));
    await user.clear(document.getElementById("ii-name") as HTMLInputElement);
    await user.type(document.getElementById("ii-name") as HTMLInputElement, "New Name");
    await user.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(
      () => {
        const updateCall = mockedApi.mock.calls.find((call) => String(call[0]) === "/settings");
        expect(updateCall).toBeTruthy();
        const body = JSON.parse((updateCall![1] as { body?: string }).body as string);
        expect(body.institution_name).toBe("New Name");
      },
      { timeout: 10000 }
    );
  });
});
