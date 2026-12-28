export const API_URL =
  import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "http://localhost:8000/api" : "/api");

/** Origin serving the backend API (API_URL without the /api suffix). */
export const API_ORIGIN = API_URL.replace(/\/api\/?$/, "");

/**
 * Resolve a backend-served asset path (e.g. "/uploads/media/x.png") to an
 * absolute URL on the API origin. Absolute https/http URLs are allowed;
 * every other scheme (javascript:, vbscript:, file:, ...) is neutralized —
 * only http(s) navigation and site-relative or data-image URLs are safe.
 */
const SAFE_DATA_IMAGE = /^data:image\/(?:png|jpe?g|gif|webp|bmp);/i;

export function resolveAssetUrl(url: string | null | undefined): string {
  if (!url) return "";
  if (/^https?:\/\//i.test(url)) return url;
  // Only raster image data URLs can pass: data:text/html and data:image/svg+xml
  // can carry active content and must never reach an href or src.
  if (url.startsWith("data:")) return SAFE_DATA_IMAGE.test(url) ? url : "";
  if (url.startsWith("/uploads/") || url.startsWith("/api/")) return `${API_ORIGIN}${url}`;
  // Site-relative only — protocol-relative "//host" would escape the origin.
  if (url.startsWith("/") && !url.startsWith("//")) return url;
  return "";
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type RefreshHandler = () => Promise<string | null>;

let refreshHandler: RefreshHandler | null = null;
let onSessionExpired: (() => void) | null = null;

/** Single-flight refresh: concurrent 401s share one /auth/refresh call so a
 *  burst of expired-token requests (dashboard + badge + notifications) can
 *  never race the refresh handler. The shared promise is cleared when it
 *  settles so a later expiry can refresh again. */
let inflightRefresh: Promise<string | null> | null = null;

function runRefresh(): Promise<string | null> {
  if (!refreshHandler) return Promise.resolve(null);
  if (!inflightRefresh) {
    inflightRefresh = refreshHandler().finally(() => {
      inflightRefresh = null;
    });
  }
  return inflightRefresh;
}

export function setRefreshHandler(handler: RefreshHandler | null) {
  refreshHandler = handler;
}

export function setSessionExpiredHandler(handler: (() => void) | null) {
  onSessionExpired = handler;
}

function readToken(): string | null {
  return localStorage.getItem("hbi-access-token");
}

export function saveTokens(access: string, refresh: string) {
  localStorage.setItem("hbi-access-token", access);
  localStorage.setItem("hbi-refresh-token", refresh);
}

export function clearTokens() {
  localStorage.removeItem("hbi-access-token");
  localStorage.removeItem("hbi-refresh-token");
}

async function parseError(response: Response): Promise<ApiError> {
  let detail = requestFailedText(response.status);
  try {
    const body = await response.json();
    if (body && typeof body.detail === "string") {
      detail = body.detail;
    } else if (body && Array.isArray(body.detail)) {
      // FastAPI request-validation errors (422) carry a list of per-field
      // problems; flatten them into one readable message so the UI can show
      // the real cause (e.g. "new_password: …") instead of a generic failure.
      const parts = (body.detail as Array<{ loc?: Array<string | number>; msg?: string }>)
        .map((item) => {
          const field = Array.isArray(item.loc) ? item.loc.join(".") : "";
          return field ? `${field}: ${item.msg}` : item.msg;
        })
        .filter(Boolean);
      if (parts.length > 0) detail = parts.join("; ");
    }
  } catch {
    // keep default message
  }
  return new ApiError(response.status, detail);
}

/** Current UI locale used for default error text (set by I18nProvider). */
let errorLocale = "en";

export function setErrorLocale(locale: string) {
  errorLocale = locale;
}

/** Localized default text for a failed HTTP request (shown when the backend
 *  sends no detail). Used by client.ts and the multipart upload helpers. */
export function requestFailedText(status: number): string {
  return errorLocale === "ar" ? `فشل الطلب (${status})` : errorLocale === "fr" ? `Échec de la requête (${status})` : `Request failed (${status})`;
}

export async function api<T>(path: string, options: RequestInit = {}, retried = false): Promise<T> {
  const token = readToken();
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...options.headers
      }
    });
  } catch {
    throw new ApiError(0, "network-unreachable");
  }

  if (response.status === 401 && !retried && !path.startsWith("/auth/")) {
    const newToken = await runRefresh();
    if (newToken) {
      return api<T>(path, options, true);
    }
    onSessionExpired?.();
    throw await parseError(response);
  }

  if (!response.ok) {
    throw await parseError(response);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

/**
 * Fetch a token-protected file and save it through a transient object URL.
 * A plain anchor cannot attach the bearer token, so private documents are
 * downloaded with the same access token (and refresh handling) as the API.
 */
export async function downloadFile(path: string, filename: string, retried = false): Promise<void> {
  const token = readToken();
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {}
    });
  } catch {
    throw new ApiError(0, "network-unreachable");
  }

  if (response.status === 401 && !retried && !path.startsWith("/auth/")) {
    const newToken = await runRefresh();
    if (newToken) {
      return downloadFile(path, filename, true);
    }
    onSessionExpired?.();
    throw await parseError(response);
  }

  if (!response.ok) {
    throw await parseError(response);
  }

  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  // Revoke after the click is processed so slower browsers can start the save.
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
}
