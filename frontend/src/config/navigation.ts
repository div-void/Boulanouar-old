import {
  Activity,
  Bell,
  BookOpen,
  Building2,
  CalendarDays,
  ClipboardCheck,
  ClipboardList,
  FileBarChart,
  FileText,
  GraduationCap,
  Home,
  Images,
  KeyRound,
  LayoutDashboard,
  ListChecks,
  type LucideIcon,
  Megaphone,
  Newspaper,
  School,
  ScrollText,
  Settings,
  ShieldCheck,
  Trophy,
  User,
  Users
} from "lucide-react";
import type { UiRole } from "../contexts/AuthContext";

export interface NavItem {
  labelKey: string;
  to: string;
  icon: LucideIcon;
}

export interface NavGroup {
  titleKey: string;
  items: NavItem[];
}

function activityCategories(base: string): NavItem[] {
  return [
    { labelKey: "item.activities", to: `${base}/activities`, icon: Activity },
    { labelKey: "item.sports", to: `${base}/activities/sports`, icon: Activity },
    { labelKey: "item.cultural", to: `${base}/activities/cultural`, icon: ScrollText },
    { labelKey: "item.competitions", to: `${base}/activities/competitions`, icon: Trophy },
    { labelKey: "item.trips", to: `${base}/activities/trips`, icon: CalendarDays },
    { labelKey: "item.graduation", to: `${base}/activities/graduation`, icon: GraduationCap }
  ];
}

export function navigationFor(role: UiRole): NavGroup[] {
  switch (role) {
    case "GENERAL_ADMIN":
      return [
        {
          titleKey: "side.main",
          items: [
            { labelKey: "item.overview", to: "/admin", icon: LayoutDashboard },
            { labelKey: "item.institutions", to: "/admin/institutions", icon: Building2 },
            { labelKey: "item.users", to: "/admin/users", icon: Users },
            { labelKey: "item.directors", to: "/admin/managers", icon: ShieldCheck }
          ]
        },
        {
          titleKey: "side.academics",
          items: [
            { labelKey: "item.students", to: "/admin/students", icon: GraduationCap },
            { labelKey: "item.teachers", to: "/admin/teachers", icon: User },
            { labelKey: "item.academic", to: "/admin/academic", icon: School },
            { labelKey: "item.classes", to: "/admin/classes", icon: ClipboardList },
            { labelKey: "item.subjects", to: "/admin/subjects", icon: FileText },
            { labelKey: "item.classrooms", to: "/admin/classrooms", icon: Building2 }
          ]
        },
        { titleKey: "side.activities", items: activityCategories("/admin") },
        {
          titleKey: "side.community",
          items: [
            { labelKey: "item.events", to: "/admin/events", icon: CalendarDays },
            { labelKey: "item.news", to: "/admin/news", icon: Newspaper },
            { labelKey: "item.announcements", to: "/admin/announcements", icon: Megaphone },
            { labelKey: "item.facilities", to: "/admin/facilities", icon: Building2 },
            { labelKey: "item.media", to: "/admin/media", icon: Images }
          ]
        },
        {
          titleKey: "side.platform",
          items: [
            { labelKey: "item.reports", to: "/admin/reports", icon: FileBarChart },
            { labelKey: "item.audit", to: "/admin/audit", icon: ScrollText },
            { labelKey: "item.invitations", to: "/admin/invitations", icon: KeyRound },
            { labelKey: "item.registrationRequests", to: "/admin/registration-requests", icon: ClipboardCheck },
            { labelKey: "item.notifications", to: "/notifications", icon: Bell },
            { labelKey: "item.profile", to: "/profile", icon: User },
            { labelKey: "item.settings", to: "/settings", icon: Settings }
          ]
        }
      ];
    case "MANAGER":
      return [
        {
          titleKey: "side.main",
          items: [{ labelKey: "item.overview", to: "/manager", icon: LayoutDashboard }]
        },
        {
          titleKey: "side.academics",
          items: [
            { labelKey: "item.students", to: "/manager/students", icon: GraduationCap },
            { labelKey: "item.teachers", to: "/manager/teachers", icon: User },
            { labelKey: "item.classes", to: "/manager/classes", icon: ClipboardList },
            { labelKey: "item.subjects", to: "/manager/subjects", icon: FileText },
            { labelKey: "item.classrooms", to: "/manager/classrooms", icon: Building2 }
          ]
        },
        { titleKey: "side.activities", items: activityCategories("/manager") },
        {
          titleKey: "side.community",
          items: [
            { labelKey: "item.events", to: "/manager/events", icon: CalendarDays },
            { labelKey: "item.news", to: "/manager/news", icon: Newspaper },
            { labelKey: "item.announcements", to: "/manager/announcements", icon: Megaphone },
            { labelKey: "item.facilities", to: "/manager/facilities", icon: Building2 },
            { labelKey: "item.registrationRequests", to: "/manager/registration-requests", icon: ClipboardCheck }
          ]
        },
        {
          titleKey: "side.platform",
          items: [
            { labelKey: "item.reports", to: "/manager/reports", icon: FileBarChart },
            { labelKey: "item.notifications", to: "/notifications", icon: Bell },
            { labelKey: "item.profile", to: "/profile", icon: User },
            { labelKey: "item.settings", to: "/settings", icon: Settings }
          ]
        }
      ];
    case "TEACHER":
      return [
        {
          titleKey: "side.main",
          items: [{ labelKey: "item.overview", to: "/teacher", icon: LayoutDashboard }]
        },
        {
          titleKey: "side.academics",
          items: [
            { labelKey: "item.myClasses", to: "/teacher/classes", icon: ClipboardList },
            { labelKey: "item.students", to: "/teacher/students", icon: GraduationCap },
            { labelKey: "item.assignments", to: "/teacher/assignments", icon: ListChecks },
            { labelKey: "item.attendance", to: "/teacher/attendance", icon: ClipboardCheck },
            { labelKey: "item.schedule", to: "/teacher/schedule", icon: CalendarDays },
            { labelKey: "item.resources", to: "/teacher/resources", icon: FileText }
          ]
        },
        {
          titleKey: "side.teaching",
          items: [
            { labelKey: "item.myForms", to: "/teacher/forms", icon: FileBarChart },
            { labelKey: "item.materials", to: "/teacher/materials", icon: FileText },
            { labelKey: "item.assessments", to: "/teacher/assessments", icon: ClipboardCheck }
          ]
        },
        {
          titleKey: "side.community",
          items: [{ labelKey: "item.announcements", to: "/teacher/announcements", icon: Megaphone }]
        },
        {
          titleKey: "side.account",
          items: [
            { labelKey: "item.notifications", to: "/notifications", icon: Bell },
            { labelKey: "item.teacherProfile", to: "/teacher/profile", icon: User },
            { labelKey: "item.settings", to: "/settings", icon: Settings }
          ]
        }
      ];
    case "STUDENT":
      return [
        {
          titleKey: "side.main",
          items: [{ labelKey: "item.overview", to: "/student", icon: LayoutDashboard }]
        },
        {
          titleKey: "side.academics",
          items: [
            { labelKey: "item.classes", to: "/student/classes", icon: ClipboardList },
            { labelKey: "item.courses", to: "/student/courses", icon: FileText },
            { labelKey: "item.schedule", to: "/student/schedule", icon: CalendarDays },
            { labelKey: "item.assignments", to: "/student/assignments", icon: ListChecks },
            { labelKey: "item.grades", to: "/student/grades", icon: FileBarChart }
          ]
        },
        {
          titleKey: "side.services",
          items: [{ labelKey: "item.certificateRequest", to: "/certificate-request", icon: BookOpen }]
        },
        {
          titleKey: "side.activities",
          items: [
            { labelKey: "item.sports", to: "/student/activities/sports", icon: Activity },
            { labelKey: "item.cultural", to: "/student/activities/cultural", icon: ScrollText },
            { labelKey: "item.competitions", to: "/student/activities/competitions", icon: Trophy },
            { labelKey: "item.trips", to: "/student/activities/trips", icon: CalendarDays },
            { labelKey: "item.graduation", to: "/student/activities/graduation", icon: GraduationCap }
          ]
        },
        {
          titleKey: "side.account",
          items: [
            { labelKey: "item.notifications", to: "/notifications", icon: Bell },
            { labelKey: "item.profile", to: "/profile", icon: User },
            { labelKey: "item.settings", to: "/settings", icon: Settings }
          ]
        }
      ];
    case "PARENT":
      return [
        {
          titleKey: "side.main",
          items: [{ labelKey: "item.overview", to: "/parent", icon: LayoutDashboard }]
        },
        {
          titleKey: "side.account",
          items: [
            { labelKey: "item.notifications", to: "/notifications", icon: Bell },
            { labelKey: "item.profile", to: "/profile", icon: User },
            { labelKey: "item.settings", to: "/settings", icon: Settings }
          ]
        }
      ];
    default:
      // Ordinary USER: land on the public homepage (not a profile-only trap),
      // with links to their eligible services (certificate request) and account.
      return [
        {
          titleKey: "side.main",
          items: [{ labelKey: "nav.home", to: "/", icon: Home }]
        },
        {
          titleKey: "side.services",
          items: [{ labelKey: "item.certificateRequest", to: "/certificate-request", icon: BookOpen }]
        },
        {
          titleKey: "side.account",
          items: [
            { labelKey: "item.profile", to: "/profile", icon: User },
            { labelKey: "item.settings", to: "/settings", icon: Settings },
            { labelKey: "item.notifications", to: "/notifications", icon: Bell }
          ]
        }
      ];
  }
}
