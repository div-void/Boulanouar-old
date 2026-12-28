import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CertificateRequestPage } from "../pages/CertificateRequestPage";
import { navigationFor } from "../config/navigation";
import { I18nProvider } from "../contexts/I18nContext";
import { ToastProvider } from "../contexts/ToastContext";
import { AuthProvider } from "../contexts/AuthContext";
import * as endpoints from "../api/endpoints";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, api: vi.fn() };
});

function renderPage() {
  // The AuthProvider boot only calls /auth/me when a token exists.
  window.localStorage.setItem("hbi-access-token", "test-token");
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <MemoryRouter initialEntries={["/certificate-request"]}>
          <AuthProvider>
            <ToastProvider>
              <CertificateRequestPage />
            </ToastProvider>
          </AuthProvider>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>
  );
}

describe("CertificateRequestPage", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
    vi.restoreAllMocks();
    vi.spyOn(endpoints.authApi, "me").mockResolvedValue({
      id: "u1", email: "user@example.com", full_name: "Certificate User", role: "USER", institution: null,
    });
    vi.spyOn(endpoints.certificateApi, "mine").mockResolvedValue([]);
  });

  it("renders the request form with all required fields", async () => {
    renderPage();
    await waitFor(() => {
      expect(screen.getByLabelText(/full name/i)).toBeTruthy();
    });
    expect(screen.getByLabelText(/phone/i)).toBeTruthy();
    expect(screen.getByLabelText(/place of birth/i)).toBeTruthy();
    expect(screen.getByLabelText(/date of birth/i)).toBeTruthy();
    expect(screen.getByRole("button", { name: /submit request/i })).toBeTruthy();
  });

  it("prefills the authenticated user's full name", async () => {
    renderPage();
    await waitFor(() => {
      const input = screen.getByLabelText(/full name/i) as HTMLInputElement;
      expect(input.value).toBe("Certificate User");
    });
  });

  it("submits the request and confirms", async () => {
    const submit = vi.spyOn(endpoints.certificateApi, "submit").mockResolvedValue({
      id: "cr1", full_name: "Certificate User", phone: "+212600000000",
      place_of_birth: "Casablanca", date_of_birth: "1995-01-01", status: "pending",
      created_at: "2026-01-01",
    });
    renderPage();
    const user = userEvent.setup();
    await waitFor(() => expect(screen.getByLabelText(/full name/i)).toBeTruthy());

    await user.type(screen.getByLabelText(/phone/i), "+212600000000");
    await user.type(screen.getByLabelText(/place of birth/i), "Casablanca");
    const dob = screen.getByLabelText(/date of birth/i) as HTMLInputElement;
    fireEvent.change(dob, { target: { value: "1995-01-01" } });
    await user.click(screen.getByRole("button", { name: /submit request/i }));

    await waitFor(() => expect(submit).toHaveBeenCalled());
    await waitFor(() => expect(screen.getByText(/submitted for review/i)).toBeTruthy());
  });
  it("allows a STUDENT to request a certificate", async () => {
    vi.mocked(endpoints.authApi.me).mockResolvedValue({
      id: "s1", email: "student@example.com", full_name: "Student User", role: "STUDENT", institution: null,
    });
    const submit = vi.spyOn(endpoints.certificateApi, "submit").mockResolvedValue({
      id: "cr2", full_name: "Student User", phone: "+212600000001",
      place_of_birth: "Rabat", date_of_birth: "2008-09-01", status: "pending",
      created_at: "2026-01-02",
    });
    renderPage();
    const user = userEvent.setup();
    await waitFor(() => {
      expect((screen.getByLabelText(/full name/i) as HTMLInputElement).value).toBe("Student User");
    });

    await user.type(screen.getByLabelText(/phone/i), "+212600000001");
    await user.type(screen.getByLabelText(/place of birth/i), "Rabat");
    const dob = screen.getByLabelText(/date of birth/i) as HTMLInputElement;
    fireEvent.change(dob, { target: { value: "2008-09-01" } });
    await user.click(screen.getByRole("button", { name: /submit request/i }));

    await waitFor(() => expect(submit).toHaveBeenCalled());
  });

  it("links the certificate request in the student sidebar", () => {
    const items = navigationFor("STUDENT").flatMap((group) => group.items);
    expect(items.some((item) => item.to === "/certificate-request")).toBe(true);
  });

  it("does not submit or confirm when a required field is empty", async () => {
    renderPage();
    const user = userEvent.setup();
    await waitFor(() => expect(screen.getByLabelText(/full name/i)).toBeTruthy());

    // Leave phone/date empty and submit — the form is invalid.
    await user.click(screen.getByRole("button", { name: /submit request/i }));
    // No success confirmation is shown for an invalid submission.
    expect(screen.queryByText(/submitted for review/i)).toBeNull();
    // The form is still present (not completed).
    expect(screen.getByRole("button", { name: /submit request/i })).toBeTruthy();
  });
});
