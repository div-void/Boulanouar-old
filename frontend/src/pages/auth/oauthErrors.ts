/** Safe OAuth error codes emitted by the backend callback mapped to i18n
 * message keys. Codes never contain provider details, tokens or secrets. */
const OAUTH_ERROR_MESSAGE_KEYS: Record<string, string> = {
  user_denied: "auth.oauth.errorDenied",
  provider_error: "auth.oauth.errorGeneric",
  not_configured: "auth.oauth.errorConfig",
  invalid_response: "auth.oauth.errorGeneric",
  state_mismatch: "auth.oauth.errorState",
  token_exchange: "auth.oauth.errorGeneric",
  identity_unverified: "auth.oauth.errorGeneric",
  account_disabled: "auth.oauth.errorDisabled",
  server_error: "auth.oauth.errorGeneric",
  session: "auth.oauth.errorSession",
  student_onboarding_unsupported: "auth.oauth.errorStudentUnsupported",
  account_type_mismatch: "auth.oauth.errorAccountType"
};

export function oauthErrorMessageKey(code: string | null): string | null {
  if (!code) return null;
  return OAUTH_ERROR_MESSAGE_KEYS[code] ?? OAUTH_ERROR_MESSAGE_KEYS.provider_error;
}
