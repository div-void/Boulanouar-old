import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { OtpVerificationForm } from "../pages/auth/OtpVerificationForm";
import { I18nProvider } from "../contexts/I18nContext";

function renderOtp(onSubmit: (code: string) => Promise<void>) {
  return render(
    <I18nProvider>
      <OtpVerificationForm
        email="user@example.com"
        actionLabel="Verify"
        onSubmit={onSubmit}
        onResend={() => {}}
        busy={false}
        error={null}
        ttlSeconds={300}
        resendCooldownSeconds={0}
      />
    </I18nProvider>
  );
}

describe("OtpVerificationForm input", () => {
  beforeEach(() => {
    window.localStorage.setItem("hbi-locale", "en");
  });

  it("accepts a full code typed digit-by-digit and submits it", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderOtp(onSubmit);
    const user = userEvent.setup();

    const input = screen.getByRole("textbox", { name: /verification code/i }) as HTMLInputElement;
    await user.type(input, "123456");

    expect(input.value).toBe("123456");
    await user.click(screen.getByRole("button", { name: /verify/i }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith("123456"));
  });

  it("distributes a pasted 6-digit code and submits it", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderOtp(onSubmit);
    const user = userEvent.setup();

    const input = screen.getByRole("textbox", { name: /verification code/i }) as HTMLInputElement;
    await user.click(input);
    await user.paste("654321");

    expect(input.value).toBe("654321");
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith("654321"));
  });

  it("strips non-digit characters and caps the length at 6", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderOtp(onSubmit);
    const user = userEvent.setup();

    const input = screen.getByRole("textbox", { name: /verification code/i }) as HTMLInputElement;
    await user.type(input, "1a2b3c4d5e6f789");

    expect(input.value).toBe("123456");
  });

  it("keeps the value synchronized with React state while typing", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderOtp(onSubmit);
    const user = userEvent.setup();

    const input = screen.getByRole("textbox", { name: /verification code/i }) as HTMLInputElement;
    await user.type(input, "987654");
    // The controlled input reflects the full code, not just the first digit.
    expect(input.value).toBe("987654");
    expect(input.value.length).toBe(6);
  });
});
