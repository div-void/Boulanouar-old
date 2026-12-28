import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { authApi, invitationApi, mfaApi, profileApi, studentOnboardingApi, type AuthUser, type Role, type TokenPairResponse } from "../api/endpoints";
import { api, clearTokens, saveTokens, setRefreshHandler, setSessionExpiredHandler } from "../api/client";

export type UiRole = "GENERAL_ADMIN" | "MANAGER" | "TEACHER" | "STUDENT" | "PARENT" | "USER";

/** Maps legacy backend roles to the canonical UI vocabulary. */
export function toUiRole(role: Role): UiRole {
  switch (role) {
    case "SUPER_ADMIN":
    case "GENERAL_ADMIN":
      return "GENERAL_ADMIN";
    case "ADMIN":
    case "MANAGER":
      return "MANAGER";
    case "TEACHER":
      return "TEACHER";
    case "STUDENT":
      return "STUDENT";
    case "PARENT":
      return "PARENT";
    default:
      return "USER";
  }
}

export function homePathFor(role: UiRole): string {
  switch (role) {
    case "GENERAL_ADMIN":
      return "/admin";
    case "MANAGER":
      return "/manager";
    case "TEACHER":
      return "/teacher";
    case "STUDENT":
      return "/student";
    case "PARENT":
      return "/parent";
    default:
      // Ordinary USER lands on the public homepage, not a profile-only page.
      return "/";
  }
}

type AuthStatus = "loading" | "authenticated" | "anonymous";

/** Result of a password-only login attempt. When 2FA is enabled the login is
 *  NOT complete: the caller must present the returned challenge to the second
 *  factor before a session is established. */
export type LoginStep = AuthUser | { requires_2fa: true; challenge: string };

const AuthContext = createContext<{
  status: AuthStatus;
  user: AuthUser | null;
  uiRole: UiRole | null;
  login: (email: string, password: string) => Promise<LoginStep>;
  staffLogin: (email: string, password: string) => Promise<LoginStep>;
  completeLogin2fa: (challenge: string, code: string) => Promise<AuthUser>;
  completeLogin2faRecovery: (challenge: string, recoveryCode: string) => Promise<AuthUser>;
  register: (payload: {
    full_name: string;
    email: string;
    password: string;
    requested_role: "STUDENT" | "PARENT" | "USER";
    level_id?: string;
    class_id?: string;
    branch_id?: string;
  }) => Promise<AuthUser | { status: "otp_required"; email: string; pending_token: string }>;
  verifyRegistration: (pending_token: string, code: string) => Promise<AuthUser>;
  redeemInvitation: (payload: {
    code: string;
    full_name: string;
    email: string;
    password: string;
    subject_id?: string;
    subject_ids?: string[];
    level_ids?: string[];
    assignments?: Array<{ class_id: string; subject_id?: string }>;
    branch_ids?: string[];
  }) => Promise<AuthUser | { status: "otp_required"; email: string; pending_token: string }>;
  redeemInvitationVerify: (pending_token: string, code: string, password: string) => Promise<AuthUser>;
  completeOAuthLogin: (tokens: { access_token: string; refresh_token: string }, nextPath?: string) => Promise<AuthUser>;
  completeStudentOnboarding: (payload: {
    onboarding_token: string;
    code: string;
    first_name: string;
    last_name: string;
    level_id: string;
    branch_id?: string | null;
    class_id: string;
  }) => Promise<AuthUser>;
  /** Reset a password with a verified OTP. The backend verifies the OTP and
   *  returns a token pair, so a successful reset signs the user in directly. */
  resetPassword: (email: string, code: string, new_password: string) => Promise<AuthUser>;
  logout: () => Promise<void>;
  updateUser: (patch: { full_name: string }) => Promise<void>;
} | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<AuthUser | null>(null);
  const navigate = useNavigate();

  const adoptSession = useCallback((tokens: { access_token: string; refresh_token: string }) => {
    saveTokens(tokens.access_token, tokens.refresh_token);
    return authApi.me();
  }, []);

  const finishLogin = useCallback(
    (me: AuthUser, options?: { silentNavigate?: boolean }) => {
      setUser(me);
      setStatus("authenticated");
      if (!options?.silentNavigate) {
        navigate(homePathFor(toUiRole(me.role)));
      }
    },
    [navigate]
  );

  useEffect(() => {
    setRefreshHandler(async () => {
      const refresh = localStorage.getItem("hbi-refresh-token");
      if (!refresh) return null;
      try {
        const tokens = await authApi.refresh(refresh);
        saveTokens(tokens.access_token, tokens.refresh_token);
        return tokens.access_token;
      } catch {
        clearTokens();
        return null;
      }
    });
    setSessionExpiredHandler(() => {
      clearTokens();
      setUser(null);
      setStatus("anonymous");
      navigate("/login", { replace: true });
    });

    let cancelled = false;
    async function boot() {
      const access = localStorage.getItem("hbi-access-token");
      if (!access) {
        setStatus("anonymous");
        return;
      }
      try {
        const me = await authApi.me();
        if (!cancelled) finishLogin(me, { silentNavigate: true });
      } catch {
        if (!cancelled) {
          clearTokens();
          setUser(null);
          setStatus("anonymous");
        }
      }
    }
    boot();
    return () => {
      cancelled = true;
    };
  }, [finishLogin, navigate]);

  const login = useCallback(
    async (email: string, password: string): Promise<LoginStep> => {
      const result = await authApi.login(email, password);
      // If 2FA is enabled, no session is established yet — hand back the challenge.
      if ("requires_2fa" in result && result.requires_2fa) {
        return { requires_2fa: true, challenge: result.challenge };
      }
      const me = await adoptSession(result as TokenPairResponse);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  /** Staff-portal login — hits the dedicated staff endpoint, which accepts
   *  only staff roles (TEACHER/ADMIN/SUPER_ADMIN). */
  const staffLogin = useCallback(
    async (email: string, password: string): Promise<LoginStep> => {
      const result = await authApi.staffLogin(email, password);
      if ("requires_2fa" in result && result.requires_2fa) {
        return { requires_2fa: true, challenge: result.challenge };
      }
      const me = await adoptSession(result as TokenPairResponse);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  /** Complete a password+2FA login with a TOTP code, establishing the session. */
  const completeLogin2fa = useCallback(
    async (challenge: string, code: string): Promise<AuthUser> => {
      const tokens = await mfaApi.verifyLogin(challenge, code);
      const me = await adoptSession(tokens);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  /** Complete a password+2FA login with a one-time recovery code. */
  const completeLogin2faRecovery = useCallback(
    async (challenge: string, recoveryCode: string): Promise<AuthUser> => {
      const tokens = await mfaApi.recoveryLogin(challenge, recoveryCode);
      const me = await adoptSession(tokens);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  const register = useCallback(
    async (payload: {
      full_name: string;
      email: string;
      password: string;
      requested_role: "STUDENT" | "PARENT" | "USER";
      level_id?: string;
      class_id?: string;
      branch_id?: string;
    }): Promise<AuthUser | { status: "otp_required"; email: string; pending_token: string }> => {
      const result = await authApi.register(payload);
      if ("status" in result) {
        // Student registration is email-OTP gated: no session yet.
        return result;
      }
      const me = await adoptSession(result);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  /** Complete the OTP-gated student registration (called after the user
   *  enters the emailed code). */
  const verifyRegistration = useCallback(
    async (pending_token: string, code: string): Promise<AuthUser> => {
      const tokens = await authApi.registerVerify(code, pending_token);
      const me = await adoptSession(tokens);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  /** Onboard a Teacher/Manager with a single-use invitation code.
   *  The backend alone decides the granted role; the frontend never
   *  sends or trusts a role value here. Staff onboarding is email-OTP gated:
   *  the backend answers with an otp_required handle first. */
  const redeemInvitation = useCallback(
    async (payload: {
      code: string;
      full_name: string;
      email: string;
      password: string;
      subject_id?: string;
      subject_ids?: string[];
      level_ids?: string[];
      assignments?: Array<{ class_id: string; subject_id?: string }>;
      branch_ids?: string[];
    }): Promise<AuthUser | { status: "otp_required"; email: string; pending_token: string }> => {
      const result = await invitationApi.redeem(payload);
      if ("status" in result) {
        return result;
      }
      const me = await adoptSession(result);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  /** Complete staff onboarding after the emailed OTP verifies. */
  const redeemInvitationVerify = useCallback(
    async (pending_token: string, code: string, password: string): Promise<AuthUser> => {
      const tokens = await invitationApi.redeemVerify(pending_token, code, password);
      const me = await adoptSession(tokens);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  /** Completes the social-login student onboarding: the backend verifies the
   *  OTP, activates the student account and returns the token pair. */
  const completeStudentOnboarding = useCallback(
    async (payload: {
      onboarding_token: string;
      code: string;
      first_name: string;
      last_name: string;
      level_id: string;
      branch_id?: string | null;
      class_id: string;
    }): Promise<AuthUser> => {
      const tokens = await studentOnboardingApi.complete(payload);
      const me = await adoptSession(tokens);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  /** Reset a password with a verified OTP. The OTP is the authentication
   *  proof, so a successful reset establishes the session directly and the user
   *  is redirected to their dashboard — no separate login step. */
  const resetPassword = useCallback(
    async (email: string, code: string, new_password: string): Promise<AuthUser> => {
      const tokens = await authApi.resetPassword(email, code, new_password);
      const me = await adoptSession(tokens);
      finishLogin(me);
      return me;
    },
    [adoptSession, finishLogin]
  );

  /** Finalizes the backend OAuth redirect: adopts the issued TokenPair,
   * loads the current user and navigates to the role dashboard (or the
   * validated deep-link target carried through the OAuth state). */
  const completeOAuthLogin = useCallback(
    async (tokens: { access_token: string; refresh_token: string }, nextPath?: string): Promise<AuthUser> => {
      const me = await adoptSession(tokens);
      setUser(me);
      setStatus("authenticated");
      const target = nextPath && nextPath.startsWith("/") && !nextPath.startsWith("//") ? nextPath : homePathFor(toUiRole(me.role));
      navigate(target, { replace: true });
      return me;
    },
    [adoptSession, navigate]
  );

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } catch {
      // best effort — session cleared locally regardless
    }
    clearTokens();
    setUser(null);
    setStatus("anonymous");
    navigate("/login");
  }, [navigate]);

  const updateUser = useCallback(
    async (patch: { full_name: string }) => {
      if (!user) return;
      const updated = await profileApi.update(patch);
      setUser(updated);
    },
    [user]
  );

  const value = useMemo(
    () => ({
      status,
      user,
      uiRole: user ? toUiRole(user.role) : null,
      login,
      staffLogin,
      completeLogin2fa,
      completeLogin2faRecovery,
      register,
      verifyRegistration,
      redeemInvitation,
      redeemInvitationVerify,
      completeOAuthLogin,
      completeStudentOnboarding,
      resetPassword,
      logout,
      updateUser
    }),
    [status, user, login, staffLogin, completeLogin2fa, completeLogin2faRecovery, register, verifyRegistration, redeemInvitation, redeemInvitationVerify, completeOAuthLogin, completeStudentOnboarding, resetPassword, logout, updateUser]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return context;
}

/** Re-exported so route guards can check the API health without importing client internals. */
export { api };
