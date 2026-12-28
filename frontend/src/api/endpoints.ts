import { api, API_URL, ApiError, downloadFile, requestFailedText } from "./client";

export type Role = "GENERAL_ADMIN" | "MANAGER" | "TEACHER" | "STUDENT" | "PARENT" | "USER" | "SUPER_ADMIN" | "ADMIN";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  institution: string | null;
}

export interface TokenPairResponse {
  access_token: string;
  refresh_token: string;
  token_type?: string;
}

/** Response when an account has 2FA enabled: login returns a short-lived
 *  challenge instead of a token pair until the second factor is proven. */
export interface LoginChallengeResponse {
  requires_2fa: true;
  challenge: string;
}

export type LoginResult = TokenPairResponse | LoginChallengeResponse;

export interface TOTPStatus {
  enabled: boolean;
  has_recovery_codes: boolean;
  totp_enabled_at?: string | null;
}

export interface TOTPSetupResult {
  provisioning_uri: string;
  secret: string;
  enabled: boolean;
}

export interface RecoveryCodesResult {
  codes: string[];
}

export interface OAuthStatus {
  configured: boolean;
}

export const OAUTH_CALLBACK_PATH = "/auth/callback";

/** OTP-gated registration: the account is only created after email
 *  verification. `register` answers with either a token pair (USER/PARENT)
 *  or an otp_required handle (STUDENT). */
export type RegisterResult = TokenPairResponse | { status: "otp_required"; email: string; pending_token: string };

export const authApi = {
  login: (email: string, password: string) =>
    api<LoginResult>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  /** Staff-portal login — hits the staff-only endpoint (TEACHER/ADMIN/SUPER_ADMIN). */
  staffLogin: (email: string, password: string) =>
    api<LoginResult>("/auth/staff/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  register: (payload: {
    full_name: string;
    email: string;
    password: string;
    requested_role: "STUDENT" | "PARENT" | "USER";
    /** Class enrollment for student accounts (active academic year). */
    level_id?: string;
    class_id?: string;
    /** Required when the selected level uses academic branches. */
    branch_id?: string;
  }) => api<RegisterResult>("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  /** Complete student registration after the emailed OTP verifies. */
  registerVerify: (code: string, pending_token: string) =>
    api<TokenPairResponse>("/auth/register/verify", { method: "POST", body: JSON.stringify({ code, pending_token }) }),
  me: () => api<AuthUser>("/auth/me"),
  refresh: (refresh_token: string) =>
    api<TokenPairResponse>("/auth/refresh", { method: "POST", body: JSON.stringify({ refresh_token }) }),
  logout: () => api<{ status: string }>("/auth/logout", { method: "POST" }).catch(() => ({ status: "ok" })),
  forgotPassword: (email: string) =>
    api<{ status: string }>("/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) }),
  /** Reset a password with a verified OTP. On success the backend returns a
   *  token pair (the OTP is the authentication proof), so the user is signed
   *  in directly. */
  resetPassword: (email: string, code: string, new_password: string) =>
    api<TokenPairResponse>("/auth/reset-password", { method: "POST", body: JSON.stringify({ email, code, new_password }) }),
  changePassword: (current_password: string, new_password: string) =>
    api<{ status: string }>("/auth/change-password", { method: "POST", body: JSON.stringify({ current_password, new_password }) }),
  changeEmail: (new_email: string) =>
    api<{ status: string; email: string }>("/auth/change-email", { method: "POST", body: JSON.stringify({ new_email }) }),
  verifyEmailChange: (new_email: string, code: string) =>
    api<{ status: string }>("/auth/email-change/verify", { method: "POST", body: JSON.stringify({ new_email, code }) }),
  oauthStatus: (provider: "google" | "facebook") => api<OAuthStatus>(`/auth/oauth/${provider}/status`),
  subjects: () => api<Subject[]>("/subjects"),
};

/** Email OTP endpoints (public self-service purposes). */
export const otpApi = {
  /** Request (or resend) a password-reset code. Enforces the 60s cooldown
   *  and the rolling issuance limit server-side. */
  requestPasswordReset: (email: string) =>
    api<{ status: string }>("/auth/otp/request", { method: "POST", body: JSON.stringify({ email, purpose: "password_reset" }) }),
  verify: (email: string, purpose: "password_reset", code: string) =>
    api<{ status: string }>("/auth/otp/verify", { method: "POST", body: JSON.stringify({ email, purpose, code }) }),
};

/** School certificate request workflow (USER / STUDENT). */
export interface CertificateRequest {
  id: string;
  full_name: string;
  phone: string;
  place_of_birth: string;
  date_of_birth: string;
  student_reference?: string | null;
  status: string;
  reason?: string | null;
  created_at: string;
  reviewed_at?: string;
}

export const certificateApi = {
  submit: (payload: {
    full_name: string;
    phone: string;
    place_of_birth: string;
    date_of_birth: string;
    student_reference?: string;
  }) => api<CertificateRequest>("/certificate-requests", { method: "POST", body: JSON.stringify(payload) }),
  mine: () => api<CertificateRequest[]>("/certificate-requests/mine"),
  list: (status?: string) =>
    api<CertificateRequest[]>(`/certificate-requests${status ? `?status=${status}` : ""}`),
  review: (id: string, decision: "approved" | "rejected" | "pending", reason?: string) =>
    api<CertificateRequest>(`/certificate-requests/${id}/review`, { method: "POST", body: JSON.stringify({ decision, reason }) }),
};

/** Social-login student onboarding (Google only; Facebook is blocked). */
export const studentOnboardingApi = {
  sendCode: (onboarding_token: string) =>
    api<{ status: string; email?: string }>("/auth/student-onboarding/send-code", { method: "POST", body: JSON.stringify({ onboarding_token }) }),
  complete: (payload: {
    onboarding_token: string;
    code: string;
    first_name: string;
    last_name: string;
    level_id: string;
    branch_id?: string | null;
    class_id: string;
  }) => api<TokenPairResponse>("/auth/student-onboarding/complete", { method: "POST", body: JSON.stringify(payload) }),
};

export const mfaApi = {
  status: () => api<TOTPStatus>("/auth/2fa/status"),
  setup: () => api<TOTPSetupResult>("/auth/2fa/setup", { method: "POST" }),
  verifySetup: (code: string) => api<RecoveryCodesResult>("/auth/2fa/setup/verify", { method: "POST", body: JSON.stringify({ code }) }),
  verifyLogin: (challenge: string, code: string) =>
    api<TokenPairResponse>("/auth/2fa/verify", { method: "POST", body: JSON.stringify({ challenge, code }) }),
  recoveryLogin: (challenge: string, recovery_code: string) =>
    api<TokenPairResponse>("/auth/2fa/recovery", { method: "POST", body: JSON.stringify({ challenge, recovery_code }) }),
  disable: (password: string, code: string) =>
    api<{ status: string }>("/auth/2fa/disable", { method: "POST", body: JSON.stringify({ password, code }) }),
  regenerateRecovery: (password: string, code: string) =>
    api<RecoveryCodesResult>("/auth/2fa/recovery-codes", { method: "POST", body: JSON.stringify({ password, code }) }),
};

export const profileApi = {
  update: (payload: { full_name: string }) => api<AuthUser>("/me", { method: "PATCH", body: JSON.stringify(payload) }),
};

export interface AdminOverview {
  stats: {
    institutions: number;
    students: number;
    teachers: number;
    managers: number;
    classes: number;
    active_users: number;
    pending_registrations: number;
    upcoming_events: number;
  };
  users_by_role: Array<{ label: string; value: number }>;
  registrations_trend: number[];
  recent_registrations: Array<{ id: string; name: string; level: string; date: string; status: string }>;
  activity: Array<{ id: string; action: string; time: string }>;
  system: { database: string; api_version: string };
}

export interface ManagerOverview {
  stats: { students: number; teachers: number; classrooms: number; classes: number; attendance_rate: number; upcoming_events: number; facilities: number };
  enrollments_by_level: Array<{ label: string; value: number }>;
  attendance_split: Array<{ label: string; value: number }>;
  announcements: Array<{ id: string; title_en: string; title_ar: string; date: string }>;
  events: Array<{ id: string; title_en: string; title_ar: string; date: string; location: string }>;
}

export interface TeacherOverview {
  stats: { my_students: number; classes: number; pending_grading: number; avg_grade: number };
  classes: Array<{ id: string; name: string; students: number; room: string; next: string }>;
  schedule_today: Array<{ id: string; time: string; subject: string; class: string; room: string }>;
  pending_grading: Array<{ id: string; title: string; class: string; due: string; submitted: number }>;
}

export interface StudentOverview {
  average: number;
  progress: number[];
  schedule_today: Array<{ id: string; time: string; subject: string; room: string }>;
  assignments_due: Array<{ id: string; title: string; subject: string; due: string }>;
  activities: Array<{ category: string; title: string; date: string }>;
  notifications: Array<{ id: string; title: string; body: string; read: boolean }>;
}

export interface NotificationItem {
  id: string;
  title: string;
  body: string;
  read: boolean;
  date?: string;
}

export interface ActivityCategoryMap {
  [category: string]: Array<Record<string, unknown>>;
}

export interface SiteSettings {
  institution_name: string;
  tagline: string;
  logo_url: string | null;
  favicon_url: string | null;
  hero_image_url: string | null;
  social_instagram: string | null;
  instagram_url: string | null;
  instagram_username: string | null;
  github_url: string | null;
  github_username: string | null;
  facebook_url: string | null;
  youtube_url: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  address: string | null;
  opening_hours: string | null;
}

export interface MediaItem {
  id: string;
  url: string;
  category: string;
  caption_en: string | null;
  caption_ar: string | null;
  alt_en: string | null;
  alt_ar: string | null;
  is_hero: boolean;
  is_featured: boolean;
}

export interface NewsItem {
  id: string;
  slug: string;
  title_en: string;
  title_ar: string;
  body_en: string;
  body_ar: string;
  category: string;
  status: string;
  published_at: string | null;
}

export interface AnnouncementItem {
  id: string;
  title_en: string;
  title_ar: string;
  body_en: string;
  body_ar: string;
  status: string;
  target_role: string;
  published_at: string | null;
}

export interface PublicEvent {
  id: string;
  title_en: string;
  title_ar: string;
  description_en: string | null;
  description_ar: string | null;
  event_date: string;
  event_time: string | null;
  location: string | null;
  category: string;
  status: string;
}

export interface PublicActivityItem {
  id: string;
  title_en: string;
  title_ar: string;
  description_en: string | null;
  description_ar: string | null;
}

export const dashboardApi = {
  adminOverview: () => api<AdminOverview>("/admin/dashboard"),
  managerOverview: () => api<ManagerOverview>("/manager/dashboard"),
  teacherOverview: () => api<TeacherOverview>("/teacher/dashboard"),
  studentOverview: () => api<StudentOverview>("/student/dashboard"),
};

/** Public API helpers */
export const publicApi = {
  settings: () => api<SiteSettings>("/settings"),
  media: (category?: string) => api<MediaItem[]>(`/media${category ? `?category=${encodeURIComponent(category)}` : ""}`),
  news: (search?: string) => api<NewsItem[]>(`/news${search ? `?search=${encodeURIComponent(search)}` : ""}`),
  announcements: () => api<AnnouncementItem[]>("/announcements"),
  events: () => api<PublicEvent[]>("/events"),
  activities: () => api<Record<string, PublicActivityItem[]>>("/activities"),
};

/** Public levels + active-year classes for registration pickers. */
export interface AcademicOptionLevel {
  id: string;
  name_en: string;
  name_ar: string;
  /** Stable institutional code used to build class names ("2BAC"). */
  code: string | null;
  /** Levels with requires_branch=True need an explicit branch selection. */
  requires_branch: boolean;
}

export interface AcademicOptionBranch {
  id: string;
  name_en: string;
  name_ar: string;
  code: string | null;
  level_id: string;
  parent_branch_id: string | null;
}

export interface AcademicOptionClass {
  id: string;
  name: string;
  room: string | null;
  level_id: string;
  branch_id: string | null;
}

export interface AcademicRegistrationOptions {
  academic_year: { id: string; name: string } | null;
  levels: AcademicOptionLevel[];
  branches: AcademicOptionBranch[];
  classes: AcademicOptionClass[];
}

export const academicPublicApi = {
  registrationOptions: () => api<AcademicRegistrationOptions>("/academic/registration-options"),
};

/** Institution identity settings (admin-editable). */
export const settingsApi = {
  update: (payload: Partial<SiteSettings>) =>
    api<{ id: string; updated: string[] }>("/settings", { method: "PATCH", body: JSON.stringify(payload) }),
};

/** Content management (SUPER_ADMIN / ADMIN) */
export interface ContentEventPayload {
  title_en: string;
  title_ar: string;
  description_en?: string | null;
  description_ar?: string | null;
  event_date: string;
  event_time?: string | null;
  location?: string | null;
  category: string;
  status?: string;
}

export interface ContentNewsPayload {
  slug: string;
  title_en: string;
  title_ar: string;
  body_en: string;
  body_ar: string;
  category: string;
  status?: string;
}

export interface ContentAnnouncementPayload {
  title_en: string;
  title_ar: string;
  body_en: string;
  body_ar: string;
  status?: string;
  target_role?: string | null;
}

export interface ContentActivityPayload {
  title_en: string;
  title_ar: string;
  description_en?: string | null;
  description_ar?: string | null;
  category: string;
}

export const contentApi = {
  listEvents: () => api<Array<{ id: string; title_en: string; title_ar: string; event_date: string; location: string | null; category: string; status: string }>>("/content/events"),
  createEvent: (payload: ContentEventPayload) => api<{ id: string; status: string }>("/content/events", { method: "POST", body: JSON.stringify(payload) }),
  updateEvent: (id: string, payload: ContentEventPayload) => api<{ id: string; status: string }>(`/content/events/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  publishEvent: (id: string) => api<{ id: string; status: string }>(`/content/events/${id}/publish`, { method: "POST" }),
  unpublishEvent: (id: string) => api<{ id: string; status: string }>(`/content/events/${id}/unpublish`, { method: "POST" }),
  deleteEvent: (id: string) => api<{ detail: string }>(`/content/events/${id}`, { method: "DELETE" }),

  listNews: () => api<Array<{ id: string; title_en: string; title_ar: string; category: string; status: string; published_at: string | null }>>("/content/news"),
  createNews: (payload: ContentNewsPayload) => api<{ id: string; status: string }>("/content/news", { method: "POST", body: JSON.stringify(payload) }),
  deleteNews: (id: string) => api<{ detail: string }>(`/content/news/${id}`, { method: "DELETE" }),

  listAnnouncements: () => api<Array<{ id: string; title_en: string; title_ar: string; target_role: string | null; status: string; published_at: string | null }>>("/content/announcements"),
  createAnnouncement: (payload: ContentAnnouncementPayload) => api<{ id: string; status: string }>("/content/announcements", { method: "POST", body: JSON.stringify(payload) }),
  deleteAnnouncement: (id: string) => api<{ detail: string }>(`/content/announcements/${id}`, { method: "DELETE" }),

  listActivities: () => api<Array<{ id: string; title_en: string; title_ar: string; category: string | null; status: string }>>("/content/activities"),
  createActivity: (payload: ContentActivityPayload) => api<{ id: string }>("/content/activities", { method: "POST", body: JSON.stringify(payload) }),
  deleteActivity: (id: string) => api<{ detail: string }>(`/content/activities/${id}`, { method: "DELETE" }),
};

/** Media management (SUPER_ADMIN / ADMIN) */
export interface MediaManageItem {
  id: string;
  url: string;
  filename: string;
  category: string;
  caption_en: string | null;
  caption_ar: string | null;
  is_hero: boolean;
  is_featured: boolean;
  published: boolean;
}

export const mediaApi = {
  list: () => api<MediaManageItem[]>("/media/manage"),
  upload: (file: File, meta: { category?: string; caption_en?: string; caption_ar?: string; alt_en?: string; alt_ar?: string; is_hero?: boolean; is_featured?: boolean }) => {
    const form = new FormData();
    form.append("file", file);
    for (const [key, value] of Object.entries(meta)) {
      if (value !== undefined && value !== null && value !== "") form.append(key, String(value));
    }
    return fetch(`${API_URL}/media/upload`, { method: "POST", body: form, headers: { Authorization: `Bearer ${localStorage.getItem("hbi-access-token") ?? ""}` } }).then(async (response) => {
      if (!response.ok) {
        let detail = requestFailedText(response.status);
        try {
          const body = await response.json();
          if (body?.detail) detail = typeof body.detail === "string" ? body.detail : detail;
        } catch {
          // keep default
        }
        throw new ApiError(response.status, detail);
      }
      return response.json();
    });
  },
  updateMeta: (id: string, payload: { category: string; caption_en?: string | null; caption_ar?: string | null; alt_en?: string | null; alt_ar?: string | null; is_hero?: boolean; is_featured?: boolean }) =>
    api<{ id: string; status: string }>(`/media/${id}/meta`, { method: "PATCH", body: JSON.stringify(payload) }),
  publish: (id: string) => api<{ id: string; status: string }>(`/media/${id}/publish`, { method: "POST" }),
  unpublish: (id: string) => api<{ id: string; status: string }>(`/media/${id}/unpublish`, { method: "POST" }),
  remove: (id: string) => api<{ detail: string }>(`/media/${id}`, { method: "DELETE" }),
};

/** Invitation codes (SUPER_ADMIN) */
export interface InvitationItem {
  id: string;
  display_prefix: string;
  authorized_role: string;
  status: string;
  expires_at: string;
  used_at: string | null;
  used_by_email: string | null;
  note: string | null;
  created_at: string;
}

export interface InvitationCreateResult {
  id: string;
  code: string;
  role: string;
  expires_at: string;
}

export interface InvitationRedeemPayload {
  code: string;
  full_name: string;
  email: string;
  password: string;
  /** Teacher specialization subject (UUID from the canonical subject list). */
  subject_id?: string;
  /** Step 1 — every subject the teacher teaches. The backend validates each
   *  and expands them across the requested classes. */
  subject_ids?: string[];
  /** Education levels the teacher teaches (validated server-side). */
  level_ids?: string[];
  /** Step 3 — class assignments. Each class receives every selected subject
   *  (a per-class subject override is optional and also validated). */
  assignments?: Array<{ class_id: string; subject_id?: string }>;
  /** Branches the teacher teaches (required for branch-based levels). */
  branch_ids?: string[];
}

export type InvitationRedeemResult = TokenPairResponse | { status: "otp_required"; email: string; pending_token: string };

export const invitationApi = {
  list: () => api<InvitationItem[]>("/invitations"),
  create: (payload: { role: string; note?: string; expires_in_days?: number }) =>
    api<InvitationCreateResult>("/invitations", { method: "POST", body: JSON.stringify(payload) }),
  revoke: (id: string) => api<InvitationItem>(`/invitations/${id}/revoke`, { method: "POST" }),
  /** Phase 1 — validate the invitation and email an OTP. The account is only
   *  created after redeemVerify. Role and authorization are decided entirely
   *  server-side. */
  redeem: (payload: InvitationRedeemPayload) =>
    api<InvitationRedeemResult>("/invitations/redeem", { method: "POST", body: JSON.stringify(payload) }),
  /** Phase 2 — verify the emailed OTP and create the account atomically. */
  redeemVerify: (pending_token: string, code: string, password: string) =>
    api<TokenPairResponse>("/invitations/redeem/verify", { method: "POST", body: JSON.stringify({ pending_token, code, password }) }),
};

/** Teacher self-service API (TEACHER only, ownership enforced server-side) */
export interface TeacherProfile {
  full_name: string;
  email: string;
  employee_number: string | null;
  specialization_subject: { id: string; name_en: string; name_ar: string } | null;
}

export interface Subject {
  id: string;
  name_en: string;
  name_ar: string;
  code: string;
}

export type FormType = "competition" | "activity" | "trip" | "event";

export interface TeacherForm {
  id: string;
  title: string;
  description: string | null;
  form_type: FormType;
  event_date: string;
  event_time: string | null;
  location: string | null;
  registration_deadline: string | null;
  max_participants: number | null;
  instructions: string | null;
  is_published: boolean;
  is_open: boolean;
  subject_id: string | null;
  created_at: string | null;
  submission_count: number | null;
}

export interface FormSubmissionItem {
  id: string;
  form_id: string;
  student_first_name: string;
  student_last_name: string;
  date_of_birth: string | null;
  age: number | null;
  parent_full_name: string;
  parent_contact: string;
  academic_level: string;
  status: string;
  created_at: string | null;
}

export interface TeacherFormPayload {
  title: string;
  description?: string | null;
  form_type: FormType;
  event_date: string;
  event_time?: string | null;
  location?: string | null;
  registration_deadline?: string | null;
  max_participants?: number | null;
  instructions?: string | null;
  is_published: boolean;
  subject_id?: string | null;
  is_open?: boolean | null;
  target_class_id?: string | null;
  is_public?: boolean;
}

export type MaterialType = "homework" | "assignment" | "exam" | "test" | "revision" | "material";

export interface TeacherMaterial {
  id: string;
  title: string;
  description: string | null;
  material_type: MaterialType;
  url: string | null;
  subject_id: string | null;
  academic_level: string | null;
  term: string | null;
  due_at: string | null;
  is_published: boolean;
  target_class_id: string | null;
  is_public: boolean;
  filename: string | null;
  size_bytes: number | null;
  created_at: string | null;
}

export interface TeacherMaterialPayload {
  title: string;
  description?: string | null;
  material_type: MaterialType;
  subject_id?: string | null;
  academic_level?: string | null;
  term?: string | null;
  due_at?: string | null;
  is_published: boolean;
  url?: string | null;
  target_class_id?: string | null;
  is_public?: boolean;
}

export type AssessmentType = "exam" | "test" | "quiz" | "oral" | "homework";

export interface TeacherAssessment {
  id: string;
  title: string;
  description: string | null;
  assessment_type: AssessmentType;
  subject_id: string | null;
  academic_level: string | null;
  term: string | null;
  event_date: string;
  event_time: string | null;
  instructions: string | null;
  is_published: boolean;
  is_open: boolean;
  target_class_id: string | null;
  is_public: boolean;
}

/** Teaching assignment: subject + level + class + academic year scope. */
export interface TeachingAssignment {
  id: string;
  subject: { id: string; name_en: string; name_ar: string } | null;
  class: { id: string; name: string };
  level: { name_en: string; name_ar: string } | null;
  academic_year: { id: string; name: string };
}

/** Student-visible assessment (server-filtered by enrollment). */
export interface StudentAssessment {
  id: string;
  title: string;
  description: string | null;
  assessment_type: AssessmentType;
  subject: { name_en: string; name_ar: string } | null;
  event_date: string;
  event_time: string | null;
  term: string | null;
  instructions: string | null;
  is_public: boolean;
  target_class_id: string | null;
}

/** Student-visible material (server-filtered by enrollment). */
export interface StudentMaterial {
  id: string;
  title: string;
  description: string | null;
  material_type: MaterialType;
  url: string | null;
  subject: { name_en: string; name_ar: string } | null;
  term: string | null;
  due_at: string | null;
  is_public: boolean;
  target_class_id: string | null;
  filename: string | null;
  size_bytes: number | null;
}

/** Private-document download helper. The backend checks visibility again. */
export const materialsApi = {
  download: (id: string, filename?: string | null) =>
    downloadFile(`/materials/${id}/download`, filename || "document")
};

/** Admin academic structure reference data. */
export interface AcademicStructure {
  academic_years: Array<{ id: string; name: string; is_active: boolean; starts_on: string | null; ends_on: string | null }>;
  levels: Array<{
    id: string;
    name_en: string;
    name_ar: string;
    stage: string;
    /** Stable institutional code ("2BAC"); null for legacy rows. */
    code: string | null;
    /** Levels with requires_branch=True need an explicit branch selection. */
    requires_branch: boolean;
    /** Server-suggested next class name for this level (code + next group). */
    next_class_name: string | null;
  }>;
  classes: Array<{
    id: string;
    name: string;
    room: string | null;
    level: { id: string; name_en: string; name_ar: string } | null;
    academic_year: { id: string; name: string } | null;
    branch: { id: string; name_en: string; name_ar: string; code: string | null } | null;
  }>;
}

export interface AdminAssignment {
  id: string;
  teacher: { id: string; name: string };
  subject: { id: string; name_en: string; name_ar: string } | null;
  class: AcademicStructure["classes"][number] | null;
}

export interface ParentChild {
  id: string;
  full_name: string | null;
  student_number: string;
  date_of_birth: string | null;
  classes: Array<{
    id: string;
    name: string;
    level: { name_en: string; name_ar: string } | null;
    academic_year: string | null;
  }>;
}

export interface ParentDashboardData {
  children: ParentChild[];
  assessments: StudentAssessment[];
  materials: StudentMaterial[];
}

export interface PublicForm {
  id: string;
  title: string;
  description: string | null;
  form_type: FormType;
  event_date: string;
  event_time: string | null;
  location: string | null;
  registration_deadline: string | null;
  max_participants: number | null;
  submission_count: number | null;
  instructions: string | null;
}

export interface PublicFormSubmissionPayload {
  student_first_name: string;
  student_last_name: string;
  date_of_birth?: string | null;
  age?: number | null;
  parent_full_name: string;
  parent_contact: string;
  academic_level: string;
}

export const teacherApi = {
  profile: () => api<TeacherProfile>("/teacher/profile"),
  subjects: () => api<Subject[]>("/teacher/subjects"),
  setSpecialization: (subject_id: string) =>
    api<{ id: string; specialization_subject: { id: string; name_en: string } }>("/teacher/specialization", { method: "PUT", body: JSON.stringify({ subject_id }) }),

  listForms: () => api<TeacherForm[]>("/teacher/forms"),
  createForm: (payload: TeacherFormPayload) => api<TeacherForm>("/teacher/forms", { method: "POST", body: JSON.stringify(payload) }),
  updateForm: (id: string, payload: TeacherFormPayload) => api<TeacherForm>(`/teacher/forms/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  publishForm: (id: string) => api<{ id: string; is_published: boolean }>(`/teacher/forms/${id}/publish`, { method: "POST" }),
  unpublishForm: (id: string) => api<{ id: string; is_published: boolean }>(`/teacher/forms/${id}/unpublish`, { method: "POST" }),
  openForm: (id: string) => api<{ id: string; is_open: boolean }>(`/teacher/forms/${id}/open`, { method: "POST" }),
  closeForm: (id: string) => api<{ id: string; is_open: boolean }>(`/teacher/forms/${id}/close`, { method: "POST" }),
  deleteForm: (id: string) => api<{ detail: string }>(`/teacher/forms/${id}`, { method: "DELETE" }),
  listSubmissions: (formId: string) => api<FormSubmissionItem[]>(`/teacher/forms/${formId}/submissions`),
  setSubmissionStatus: (formId: string, submissionId: string, status: "accepted" | "rejected" | "submitted") =>
    api<{ id: string; status: string }>(`/teacher/forms/${formId}/submissions/${submissionId}/status`, { method: "POST", body: JSON.stringify({ status }) }),

  listMaterials: () => api<TeacherMaterial[]>("/teacher/materials"),
  createMaterial: (payload: TeacherMaterialPayload) => api<TeacherMaterial>("/teacher/materials", { method: "POST", body: JSON.stringify(payload) }),
  updateMaterial: (id: string, payload: TeacherMaterialPayload) => api<TeacherMaterial>(`/teacher/materials/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  publishMaterial: (id: string) => api<{ id: string; is_published: boolean }>(`/teacher/materials/${id}/publish`, { method: "POST" }),
  unpublishMaterial: (id: string) => api<{ id: string; is_published: boolean }>(`/teacher/materials/${id}/unpublish`, { method: "POST" }),
  removeMaterial: (id: string) => api<{ detail: string }>(`/teacher/materials/${id}`, { method: "DELETE" }),
  uploadMaterial: (
    file: File,
    meta: { title: string; material_type: MaterialType; description?: string; subject_id?: string; academic_level?: string; term?: string; due_at?: string; is_published?: boolean; target_class_id?: string; is_public?: boolean }
  ) => {
    const form = new FormData();
    form.append("file", file);
    for (const [key, value] of Object.entries(meta)) {
      if (value !== undefined && value !== null && value !== "") form.append(key, String(value));
    }
    return fetch(`${API_URL}/teacher/materials/upload`, { method: "POST", body: form, headers: { Authorization: `Bearer ${localStorage.getItem("hbi-access-token") ?? ""}` } }).then(async (response) => {
      if (!response.ok) {
        let detail = requestFailedText(response.status);
        try {
          const body = await response.json();
          if (body?.detail) detail = typeof body.detail === "string" ? body.detail : detail;
        } catch {
          // keep default
        }
        throw new ApiError(response.status, detail);
      }
      return response.json();
    });
  },

  listAssignments: () => api<TeachingAssignment[]>("/teacher/assignments"),

  listAssessments: () => api<TeacherAssessment[]>("/teacher/assessments"),
  createAssessment: (payload: {
    title: string;
    description?: string | null;
    assessment_type: AssessmentType;
    subject_id: string;
    academic_level?: string | null;
    term?: string | null;
    event_date: string;
    event_time?: string | null;
    instructions?: string | null;
    is_published: boolean;
    target_class_id?: string | null;
    is_public?: boolean;
  }) => api<TeacherAssessment>("/teacher/assessments", { method: "POST", body: JSON.stringify(payload) }),
  publishAssessment: (id: string) => api<{ id: string; is_published: boolean }>(`/teacher/assessments/${id}/publish`, { method: "POST" }),
  unpublishAssessment: (id: string) => api<{ id: string; is_published: boolean }>(`/teacher/assessments/${id}/unpublish`, { method: "POST" }),
  removeAssessment: (id: string) => api<{ detail: string }>(`/teacher/assessments/${id}`, { method: "DELETE" }),
};

/** Student academic API (server-filtered by the student's enrollments). */
export const studentApi = {
  assessments: () => api<StudentAssessment[]>("/student/assessments"),
  materials: () => api<StudentMaterial[]>("/student/materials"),
};

/** Parent portal API (scoped to linked children via student_parents). */
export const parentApi = {
  dashboard: () => api<ParentDashboardData>("/parent/dashboard"),
  children: () => api<{ students: ParentChild[] }>("/parent/children"),
  assessments: () => api<StudentAssessment[]>("/parent/assessments"),
  materials: () => api<StudentMaterial[]>("/parent/materials"),
};

/** Academic structure management (SUPER_ADMIN / ADMIN). */
export const academicAdminApi = {
  structure: () => api<AcademicStructure>("/academic/structure"),
  listBranches: (levelId?: string) =>
    api<Array<{ id: string; name_en: string; name_ar: string; code: string | null; level_id: string; parent_branch_id: string | null; is_active: boolean }>>(
      `/academic/branches${levelId ? `?level_id=${levelId}` : ""}`
    ),
  createBranch: (payload: { name_en: string; name_ar: string; code?: string | null; level_id: string; parent_branch_id?: string | null }) =>
    api<{ id: string }>("/academic/branches", { method: "POST", body: JSON.stringify(payload) }),
  updateBranch: (id: string, payload: { name_en?: string; name_ar?: string; code?: string | null; parent_branch_id?: string | null; is_active?: boolean }) =>
    api<{ id: string }>(`/academic/branches/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  deleteBranch: (id: string) => api<{ detail: string }>(`/academic/branches/${id}`, { method: "DELETE" }),
  people: () => api<{
    students: Array<{ id: string; name: string; student_number: string }>;
    parents: Array<{ id: string; name: string; email: string }>;
    teachers: Array<{ id: string; name: string; email: string; employee_number: string | null }>;
    subjects: Array<{ id: string; name_en: string; name_ar: string }>;
  }>("/academic/people"),
  listAssignments: (teacherId?: string) =>
    api<AdminAssignment[]>(`/academic/assignments${teacherId ? `?teacher_id=${teacherId}` : ""}`),
  createAssignment: (payload: { teacher_id: string; subject_id: string; class_id: string }) =>
    api<{ id: string }>("/academic/assignments", { method: "POST", body: JSON.stringify(payload) }),
  deleteAssignment: (id: string) => api<{ detail: string }>(`/academic/assignments/${id}`, { method: "DELETE" }),
  placeStudent: (payload: { student_id: string; class_id: string; academic_year_id?: string }) =>
    api<{ id: string }>("/academic/placements", { method: "POST", body: JSON.stringify(payload) }),
  createClass: (payload: { name: string; level_id: string; room?: string; branch_id?: string }) =>
    api<AcademicStructure["classes"][number]>("/academic/classes", { method: "POST", body: JSON.stringify(payload) }),
  updateClass: (id: string, payload: { name?: string; room?: string }) =>
    api<AcademicStructure["classes"][number]>(`/academic/classes/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  deleteClass: (id: string) =>
    api<{ detail: string }>(`/academic/classes/${id}`, { method: "DELETE" }),
  listParentLinks: () =>
    api<Array<{ student_id: string; student_name: string; parent_id: string; parent_name: string; relationship: string | null }>>("/academic/parent-links"),
  linkParent: (payload: { parent_id: string; student_id: string; relationship?: string | null }) =>
    api<{ parent_id: string; student_id: string }>("/academic/parent-links", { method: "POST", body: JSON.stringify(payload) }),
  unlinkParent: (parentId: string, studentId: string) =>
    api<{ detail: string }>(`/academic/parent-links?parent_id=${parentId}&student_id=${studentId}`, { method: "DELETE" }),
};

/** Registration requests (SUPER_ADMIN / ADMIN) — retained for the admin
 *  review workflow over existing records. */
export interface RegistrationRequestItem {
  id: string;
  student_full_name: string;
  date_of_birth: string;
  parent_full_name: string;
  desired_level: string;
  previous_school: string | null;
  phone: string;
  email: string | null;
  address: string | null;
  status: string;
  created_at: string;
}

export const registrationApi = {
  list: () => api<RegistrationRequestItem[]>("/admin/registration-requests"),
  setStatus: (id: string, status: "accepted" | "rejected" | "pending") =>
    api<{ id: string; status: string }>(`/admin/registration-requests/${id}/status`, { method: "POST", body: JSON.stringify({ status }) }),
};

/** Public registration forms (published, open teacher forms) */
export const publicFormsApi = {
  list: (formType?: FormType) =>
    api<PublicForm[]>(`/forms${formType ? `?form_type=${encodeURIComponent(formType)}` : ""}`),
  submit: (formId: string, payload: PublicFormSubmissionPayload) =>
    api<{ id: string; status: string }>(`/forms/${formId}/submit`, { method: "POST", body: JSON.stringify(payload) })
};

/** Generic list-section loader used by the sidebar management pages.
  * Routes to real backend endpoints. */
export function sectionList<T>(path: string): Promise<T> {
  return api<T>(path);
}
