import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { api, ApiError, setRefreshHandler, setSessionExpiredHandler, clearTokens, saveTokens } from "../api/client";

/** The single-flight refresh: concurrent 401s must share ONE refresh call. */
describe("client single-flight refresh", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearTokens();
    setSessionExpiredHandler(null);
  });

  afterEach(() => {
    setRefreshHandler(null);
    setSessionExpiredHandler(null);
    clearTokens();
    vi.restoreAllMocks();
  });

  it("deduplicates concurrent 401 refreshes into a single refresh call", async () => {
    let refreshCalls = 0;
    // Mirrors the real AuthContext handler: refresh returns the new access
    // token AND persists it, so the retried request picks it up.
    setRefreshHandler(async () => {
      refreshCalls += 1;
      await new Promise((resolve) => setTimeout(resolve, 50));
      const token = `fresh-token-${refreshCalls}`;
      saveTokens(token, "fresh-refresh");
      return token;
    });

    const fetchMock = vi.fn().mockImplementation(async (_url: string, init?: RequestInit) => {
      const auth = init?.headers ? (init.headers as Record<string, string>)["Authorization"] : undefined;
      if (auth === "Bearer fresh-token-1") {
        return new Response(JSON.stringify([{ id: "ok" }]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({ detail: "expired" }), { status: 401, headers: { "Content-Type": "application/json" } });
    });
    vi.stubGlobal("fetch", fetchMock);

    saveTokens("expired-access", "expired-refresh");

    const [a, b] = await Promise.all([api("/notifications"), api("/notifications")]);
    expect(a).toEqual([{ id: "ok" }]);
    expect(b).toEqual([{ id: "ok" }]);
    expect(refreshCalls).toBe(1);
    vi.unstubAllGlobals();
  });

  it("still allows a fresh refresh after the previous one settles", async () => {
    let refreshCalls = 0;
    setRefreshHandler(async () => {
      refreshCalls += 1;
      const token = `new-token-${refreshCalls}`;
      saveTokens(token, "fresh-refresh");
      return token;
    });

    let grantCount = 0;
    const fetchMock = vi.fn().mockImplementation(async (_url: string, init?: RequestInit) => {
      const auth = init?.headers ? (init.headers as Record<string, string>)["Authorization"] : undefined;
      // Each refreshed token is accepted exactly once — the next request
      // with the same token 401s again, forcing a second refresh cycle.
      if (auth === `Bearer new-token-${grantCount + 1}`) {
        grantCount += 1;
        return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({ detail: "expired" }), { status: 401, headers: { "Content-Type": "application/json" } });
    });
    vi.stubGlobal("fetch", fetchMock);

    saveTokens("expired-access", "expired-refresh");
    await api("/notifications");
    await api("/notifications");
    expect(refreshCalls).toBe(2);
    vi.unstubAllGlobals();
  });

  it("signals session expiry when refresh yields no token", async () => {
    let expired = false;
    setRefreshHandler(async () => null);
    setSessionExpiredHandler(() => {
      expired = true;
    });

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "expired" }), { status: 401, headers: { "Content-Type": "application/json" } })
    );
    vi.stubGlobal("fetch", fetchMock);

    saveTokens("expired-access", "expired-refresh");
    await expect(api("/notifications")).rejects.toBeInstanceOf(ApiError);
    expect(expired).toBe(true);
    vi.unstubAllGlobals();
  });
});
