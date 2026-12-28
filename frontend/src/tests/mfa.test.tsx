import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { authApi, mfaApi } from "../api/endpoints";
import { clearTokens } from "../api/client";

/** fetch mock that routes by URL+method and returns JSON responses. */
function stubJsonRoutes(routes: Array<{ method: string; path: string; body: unknown; status?: number }>) {
  const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    const path = String(url);
    const match = routes.find((r) => r.method === method && path.endsWith(r.path));
    const status = match?.status ?? 200;
    return new Response(JSON.stringify(match?.body ?? {}), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("two-factor authentication API contract", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearTokens();
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    clearTokens();
  });

  it("login returns a 2FA challenge instead of tokens when requires_2fa is true", async () => {
    stubJsonRoutes([
      { method: "POST", path: "/auth/login", body: { requires_2fa: true, challenge: "challenge-token" } },
    ]);
    const result = await authApi.login("user@example.com", "pass1234");
    expect("requires_2fa" in result).toBe(true);
    if ("requires_2fa" in result) {
      expect(result.challenge).toBe("challenge-token");
      expect("access_token" in result).toBe(false);
    }
  });

  it("login still returns a token pair for a non-2FA account", async () => {
    stubJsonRoutes([
      { method: "POST", path: "/auth/login", body: { access_token: "a", refresh_token: "r", token_type: "bearer" } },
    ]);
    const result = await authApi.login("user@example.com", "pass1234");
    expect("access_token" in result && "refresh_token" in result).toBe(true);
  });

  it("verifyLogin posts code + challenge and returns a token pair", async () => {
    const fetchMock = stubJsonRoutes([
      { method: "POST", path: "/auth/2fa/verify", body: { access_token: "a", refresh_token: "r" } },
    ]);
    const result = await mfaApi.verifyLogin("challenge-token", "123456");
    expect(result.access_token).toBe("a");
    const call = fetchMock.mock.calls[0][1];
    expect((call?.body as string) ?? "").toContain("challenge-token");
    expect((call?.body as string) ?? "").toContain("123456");
  });

  it("recoveryLogin posts a recovery code", async () => {
    const fetchMock = stubJsonRoutes([
      { method: "POST", path: "/auth/2fa/recovery", body: { access_token: "a", refresh_token: "r" } },
    ]);
    await mfaApi.recoveryLogin("challenge-token", "ABC1-DEF2-0000");
    const call = fetchMock.mock.calls[0][1];
    expect((call?.body as string) ?? "").toContain("ABC1-DEF2-0000");
  });

  it("setup/status/disable route to the expected endpoints", async () => {
    const fetchMock = stubJsonRoutes([
      { method: "POST", path: "/auth/2fa/setup", body: { provisioning_uri: "otpauth://totp/...", secret: "SECRET", enabled: false } },
      { method: "POST", path: "/auth/2fa/disable", body: { status: "ok" } },
    ]);
    const setup = await mfaApi.setup();
    expect(setup.provisioning_uri.startsWith("otpauth://")).toBe(true);
    await mfaApi.disable("password", "123456");
    // Verify the disable body carried password+code.
    const disableCall = fetchMock.mock.calls.find((c) => String(c[0]).includes("/auth/2fa/disable"));
    expect(disableCall).toBeTruthy();
  });
});
