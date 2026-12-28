import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { PublicLayout } from "./layouts/PublicLayout";
import { RequireAuth } from "./components/layout/RequireAuth";
import { DashboardLayout } from "./components/layout/DashboardLayout";
import { HomePage } from "./pages/HomePage";

// Route-level code splitting: only the home page and the public shell ship in
// the initial bundle. Secondary public pages, auth flows, account pages and
// portal dashboards load on first visit. The three.js hero has its own lazy
// chunk (components/Hero3D).
const InfoPage = lazy(() => import("./pages/InfoPage").then((m) => ({ default: m.InfoPage })));
const InstitutionPage = lazy(() => import("./pages/InstitutionPage").then((m) => ({ default: m.InstitutionPage })));
const ActivitiesPage = lazy(() => import("./pages/ActivitiesPage").then((m) => ({ default: m.ActivitiesPage })));
const LoginPage = lazy(() => import("./pages/auth/LoginPage").then((m) => ({ default: m.LoginPage })));
const RegisterPage = lazy(() => import("./pages/auth/RegisterPage").then((m) => ({ default: m.RegisterPage })));
const ForgotPasswordPage = lazy(() => import("./pages/auth/ForgotPasswordPage").then((m) => ({ default: m.ForgotPasswordPage })));
const OAuthCallbackPage = lazy(() => import("./pages/auth/OAuthCallbackPage").then((m) => ({ default: m.OAuthCallbackPage })));
const StudentOnboardingPage = lazy(() => import("./pages/auth/StudentOnboardingPage").then((m) => ({ default: m.StudentOnboardingPage })));
const StaffLoginPage = lazy(() => import("./pages/auth/StaffLoginPage").then((m) => ({ default: m.StaffLoginPage })));
const StaffRegisterPage = lazy(() => import("./pages/auth/StaffRegisterPage").then((m) => ({ default: m.StaffRegisterPage })));
const PublicFormsPage = lazy(() => import("./pages/PublicFormsPage").then((m) => ({ default: m.PublicFormsPage })));
const CertificateRequestPage = lazy(() => import("./pages/CertificateRequestPage").then((m) => ({ default: m.CertificateRequestPage })));
const ProfilePage = lazy(() => import("./pages/ProfilePage").then((m) => ({ default: m.ProfilePage })));
const SettingsPage = lazy(() => import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage })));
const NotificationsPage = lazy(() => import("./pages/NotificationsPage").then((m) => ({ default: m.NotificationsPage })));
const AdminDashboard = lazy(() => import("./pages/dashboards/AdminDashboard").then((m) => ({ default: m.AdminDashboard })));
const ManagerDashboard = lazy(() => import("./pages/dashboards/ManagerDashboard").then((m) => ({ default: m.ManagerDashboard })));
const TeacherDashboard = lazy(() => import("./pages/dashboards/TeacherDashboard").then((m) => ({ default: m.TeacherDashboard })));
const StudentDashboard = lazy(() => import("./pages/dashboards/StudentDashboard").then((m) => ({ default: m.StudentDashboard })));
const ParentDashboard = lazy(() => import("./pages/dashboards/ParentDashboard").then((m) => ({ default: m.ParentDashboard })));
const SectionListPage = lazy(() => import("./pages/dashboards/SectionListPage").then((m) => ({ default: m.SectionListPage })));
const ContentManagePage = lazy(() => import("./pages/dashboards/ContentManagePage").then((m) => ({ default: m.ContentManagePage })));
const AcademicManagePage = lazy(() => import("./pages/dashboards/AcademicManagePage").then((m) => ({ default: m.AcademicManagePage })));
const InvitationsPage = lazy(() => import("./pages/dashboards/InvitationsPage").then((m) => ({ default: m.InvitationsPage })));
const RegistrationRequestsPage = lazy(() => import("./pages/dashboards/RegistrationRequestsPage").then((m) => ({ default: m.RegistrationRequestsPage })));
const TeacherFormsPage = lazy(() => import("./pages/dashboards/TeacherFormsPage").then((m) => ({ default: m.TeacherFormsPage })));
const TeacherMaterialsPage = lazy(() => import("./pages/dashboards/TeacherMaterialsPage").then((m) => ({ default: m.TeacherMaterialsPage })));
const TeacherAssessmentsPage = lazy(() => import("./pages/dashboards/TeacherAssessmentsPage").then((m) => ({ default: m.TeacherAssessmentsPage })));
const TeacherProfilePage = lazy(() => import("./pages/dashboards/TeacherProfilePage").then((m) => ({ default: m.TeacherProfilePage })));

/** Suspense fallback for lazily loaded portal pages. */
function RouteLoadingFallback() {
  return <div className="flex min-h-screen items-center justify-center text-sm text-muted" role="status">…</div>;
}

export function App() {
  return (
    <Routes>
      {/* Public institution site */}
      <Route element={<PublicLayout />}>
        <Route index element={<HomePage />} />
        <Route path="/institution" element={<InstitutionPage />} />
        <Route path="/activities" element={<ActivitiesPage />} />
        <Route path="/activities/:category" element={<ActivitiesPage />} />
        <Route path="/about" element={<InfoPage titleKey="nav.about" items={["about.overview", "about.history", "about.vision", "about.mission", "about.educationalValues", "about.administration", "about.teachingStaff", "about.facilities"]} />} />
        <Route path="/middle-school" element={<InfoPage titleKey="nav.middle" items={["level.middle_first", "level.middle_second", "level.middle_third", "about.subjects", "about.courses", "about.assignments", "about.exams", "about.timetable"]} />} />
        <Route path="/high-school" element={<InfoPage titleKey="nav.high" items={["level.common_core", "level.baccalaureate_first", "level.baccalaureate_second", "about.subjects", "about.courses", "about.assignments", "about.exams", "about.timetable"]} />} />
        <Route path="/school-life" element={<InfoPage titleKey="nav.life" items={["about.educationalClubs", "about.culturalActivities", "item.sports", "item.competitions", "about.workshops", "about.fieldTrips", "about.studentProjects", "about.graduationEvents"]} />} />
        <Route path="/news" element={<InfoPage titleKey="nav.news" items={["content.category.academic", "about.official", "item.activities", "about.exams", "about.registration", "item.events", "about.importantNotices"]} />} />
        <Route path="/news/:slug" element={<InfoPage titleKey="nav.news" items={["about.articleDetails", "about.author", "column.date", "about.featuredImage"]} />} />
        <Route path="/events" element={<InfoPage titleKey="nav.events" items={["content.category.academic", "item.sports", "item.cultural", "about.meetings", "about.workshops", "item.competitions"]} />} />
        <Route path="/gallery" element={<InfoPage titleKey="nav.gallery" items={["nav.institution", "item.facilities", "item.classrooms", "item.activities", "item.sports", "item.cultural", "item.trips", "item.competitions", "item.graduation"]} />} />
        <Route path="/resources" element={<InfoPage titleKey="nav.resources" items={["about.lessons", "about.pdfs", "nav.documents", "about.exercises", "about.assignments", "about.videos", "about.externalLinks"]} />} />
        <Route path="/documents" element={<InfoPage titleKey="nav.documents" items={["about.registrationForms", "about.administrativeForms", "about.internalRegulations", "about.officialNotices", "about.timetables", "about.certificates"]} />} />
        <Route path="/contact" element={<InfoPage titleKey="nav.contact" items={["form.address", "form.phone", "form.email", "about.openingHours", "about.map", "about.contactForm", "about.technicalSupport"]} />} />
        <Route path="/forms" element={<PublicFormsPage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        {/* Staff portal — separate authentication experience for TEACHER/MANAGER */}
        <Route path="/staff/login" element={<StaffLoginPage />} />
        <Route path="/staff/register" element={<StaffRegisterPage />} />
        {/* Finalizes the backend OAuth redirect (tokens arrive in the fragment) */}
        <Route path="/auth/callback" element={<OAuthCallbackPage />} />
        {/* Secure student onboarding for social-login accounts (fragment token) */}
        <Route path="/auth/student-onboarding" element={<StudentOnboardingPage />} />
      </Route>

      {/* Legacy portal URLs kept working via redirects to the role dashboards */}
      <Route path="/student/dashboard" element={<Navigate to="/student" replace />} />
      <Route path="/teacher/dashboard" element={<Navigate to="/teacher" replace />} />
      <Route path="/parent/dashboard" element={<Navigate to="/parent" replace />} />
      <Route path="/admin/dashboard" element={<Navigate to="/admin" replace />} />

      {/* Protected portal area (role-based navigation + guards).
          Portal pages are lazy-loaded — Suspense covers the first visit. */}
      <Route element={<RequireAuth />}>
        <Route
          element={
            <Suspense fallback={<RouteLoadingFallback />}>
              <DashboardLayout />
            </Suspense>
          }
        >
          {/* School certificates are requestable only by ordinary users and
              students — the same roles the backend accepts. */}
          <Route element={<RequireAuth roles={["USER", "STUDENT"]} />}>
            <Route path="/certificate-request" element={<CertificateRequestPage />} />
          </Route>

          {/* Shared account pages, available to every signed-in role */}
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/notifications" element={<NotificationsPage />} />

          {/* General Admin — full platform scope */}
          <Route element={<RequireAuth roles={["GENERAL_ADMIN"]} />}>
            <Route path="/admin" element={<AdminDashboard />} />
            <Route path="/admin/invitations" element={<InvitationsPage />} />
            <Route path="/admin/registration-requests" element={<RegistrationRequestsPage />} />
            <Route path="/admin/academic" element={<AcademicManagePage />} />
            <Route path="/admin/events" element={<ContentManagePage section="events" />} />
            <Route path="/admin/news" element={<ContentManagePage section="news" />} />
            <Route path="/admin/announcements" element={<ContentManagePage section="announcements" />} />
            <Route path="/admin/media" element={<ContentManagePage section="media" />} />
            <Route path="/admin/activities" element={<ContentManagePage section="activities" />} />
            <Route path="/admin/activities/:sub" element={<ContentManagePage section="activities" />} />
            <Route path="/admin/:section" element={<SectionListPage />} />
            <Route path="/admin/:section/:sub" element={<SectionListPage />} />
          </Route>

          {/* Institution Director / Manager — own institution scope */}
          <Route element={<RequireAuth roles={["MANAGER"]} />}>
            <Route path="/manager" element={<ManagerDashboard />} />
            <Route path="/manager/registration-requests" element={<RegistrationRequestsPage />} />
            <Route path="/manager/events" element={<ContentManagePage section="events" />} />
            <Route path="/manager/news" element={<ContentManagePage section="news" />} />
            <Route path="/manager/announcements" element={<ContentManagePage section="announcements" />} />
            <Route path="/manager/media" element={<ContentManagePage section="media" />} />
            <Route path="/manager/activities" element={<ContentManagePage section="activities" />} />
            <Route path="/manager/activities/:sub" element={<ContentManagePage section="activities" />} />
            <Route path="/manager/:section" element={<SectionListPage />} />
            <Route path="/manager/:section/:sub" element={<SectionListPage />} />
          </Route>

          {/* Teacher — assigned classes + own forms/materials/assessments */}
          <Route element={<RequireAuth roles={["TEACHER"]} />}>
            <Route path="/teacher" element={<TeacherDashboard />} />
            <Route path="/teacher/forms" element={<TeacherFormsPage />} />
            <Route path="/teacher/materials" element={<TeacherMaterialsPage />} />
            <Route path="/teacher/assessments" element={<TeacherAssessmentsPage />} />
            <Route path="/teacher/profile" element={<TeacherProfilePage />} />
            <Route path="/teacher/:section" element={<SectionListPage />} />
            <Route path="/teacher/:section/:sub" element={<SectionListPage />} />
          </Route>

          {/* Student — personal scope */}
          <Route element={<RequireAuth roles={["STUDENT"]} />}>
            <Route path="/student" element={<StudentDashboard />} />
            <Route path="/student/:section" element={<SectionListPage />} />
            <Route path="/student/:section/:sub" element={<SectionListPage />} />
          </Route>

          {/* Parent — linked children only */}
          <Route element={<RequireAuth roles={["PARENT"]} />}>
            <Route path="/parent" element={<ParentDashboard />} />
          </Route>
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
