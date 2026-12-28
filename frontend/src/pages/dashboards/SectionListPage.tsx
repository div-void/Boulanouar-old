import { useQuery } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import type { ReactNode } from "react";
import { sectionList } from "../../api/endpoints";
import { PageHeader } from "./shared";
import { Card, CardBody } from "../../components/ui/Card";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { EmptyState } from "../../components/ui/States";
import { StatusBadge } from "../../components/ui/Badge";
import { useI18n } from "../../contexts/I18nContext";

type Row = Record<string, unknown>;
type SectionKind = "table" | "activities" | "info";

interface SectionDef {
  apiPath?: string;
  kind?: SectionKind;
  titleKey: string;
  bodyKey?: string;
}

/** Sections shared by General Admin and Institution Manager. */
const SHARED_SECTIONS: Record<string, SectionDef> = {
  institutions: { apiPath: "/admin/institutions", titleKey: "item.institutions" },
  users: { apiPath: "/admin/users", titleKey: "item.users" },
  managers: { apiPath: "/admin/managers", titleKey: "item.directors" },
  students: { apiPath: "/admin/students", titleKey: "item.students" },
  teachers: { apiPath: "/admin/teachers", titleKey: "item.teachers" },
  classes: { apiPath: "/admin/classes", titleKey: "item.classes" },
  subjects: { apiPath: "/admin/subjects", titleKey: "item.subjects" },
  classrooms: { apiPath: "/admin/classrooms", titleKey: "item.classrooms" },
  facilities: { apiPath: "/admin/facilities", titleKey: "item.facilities" },
  activities: { apiPath: "/admin/activities", kind: "activities", titleKey: "item.activities" },
  events: { apiPath: "/admin/events", titleKey: "item.events" },
  news: { apiPath: "/admin/news", titleKey: "item.news" },
  announcements: { apiPath: "/admin/announcements", titleKey: "item.announcements" }
};

const REPORTS_SECTION: SectionDef = { kind: "info", titleKey: "page.reports.title", bodyKey: "page.reports.desc" };

const ADMIN_SECTIONS: Record<string, SectionDef> = {
  ...SHARED_SECTIONS,
  audit: { apiPath: "/admin/audit", titleKey: "item.audit" },
  reports: REPORTS_SECTION,
  media: { kind: "info", titleKey: "admin.media", bodyKey: "page.media.desc" }
};

const MANAGER_SECTIONS: Record<string, SectionDef> = {
  institutions: { apiPath: "/admin/institutions", titleKey: "item.institutions" },
  students: { apiPath: "/manager/students", titleKey: "item.students" },
  teachers: { apiPath: "/manager/teachers", titleKey: "item.teachers" },
  classes: { apiPath: "/manager/classes", titleKey: "item.classes" },
  subjects: { apiPath: "/manager/subjects", titleKey: "item.subjects" },
  classrooms: { apiPath: "/manager/classrooms", titleKey: "item.classrooms" },
  facilities: { apiPath: "/manager/facilities", titleKey: "item.facilities" },
  activities: { apiPath: "/manager/activities", kind: "activities", titleKey: "item.activities" },
  events: { apiPath: "/manager/events", titleKey: "item.events" },
  announcements: { apiPath: "/manager/announcements", titleKey: "item.announcements" },
  reports: REPORTS_SECTION
};

const TEACHER_SECTIONS: Record<string, SectionDef> = {
  classes: { apiPath: "/teacher/classes", titleKey: "item.myClasses" },
  students: { apiPath: "/teacher/students", titleKey: "item.myStudents" },
  assignments: { apiPath: "/teacher/assignments", titleKey: "item.assignments" },
  attendance: { apiPath: "/teacher/attendance", titleKey: "item.attendance" },
  schedule: { apiPath: "/teacher/schedule", titleKey: "item.schedule" },
  resources: { apiPath: "/teacher/resources", titleKey: "item.resources" },
  announcements: { apiPath: "/teacher/announcements", titleKey: "item.announcements" }
};

const STUDENT_SECTIONS: Record<string, SectionDef> = {
  classes: { apiPath: "/student/classes", titleKey: "item.classes" },
  courses: { apiPath: "/student/classes", titleKey: "item.courses" },
  schedule: { apiPath: "/student/schedule", titleKey: "item.schedule" },
  assignments: { apiPath: "/student/assignments", titleKey: "item.assignments" },
  grades: { apiPath: "/student/grades", titleKey: "item.grades" },
  activities: { apiPath: "/student/activities", kind: "activities", titleKey: "item.activities" }
};

function registryFor(prefix: string): Record<string, SectionDef> {
  switch (prefix) {
    case "/admin":
      return ADMIN_SECTIONS;
    case "/manager":
      return MANAGER_SECTIONS;
    case "/teacher":
      return TEACHER_SECTIONS;
    case "/student":
      return STUDENT_SECTIONS;
    default:
      return {};
  }
}

const KNOWN_STATUSES = ["active", "inactive", "pending", "accepted", "rejected", "published", "draft", "present", "absent", "late", "used", "expired", "revoked", "cancelled", "submitted", "ok", "error", "transferred"];
const ACTIVITY_CATEGORIES = ["sports", "cultural", "competitions", "trips", "graduation"];
const ROLE_VALUES = ["USER", "STUDENT", "PARENT", "TEACHER", "ADMIN", "SUPER_ADMIN"];

function prettify(key: string): string {
  return key.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

function renderCell(columnKey: string, value: unknown, t: (key: string) => string): ReactNode {
  if (value === null || value === undefined || value === "") return "—";
  if (columnKey === "status" && typeof value === "string") {
    return <StatusBadge status={KNOWN_STATUSES.includes(value) ? t(`status.${value}`) : prettify(value)} />;
  }
  if (columnKey === "category" && typeof value === "string" && ACTIVITY_CATEGORIES.includes(value)) {
    return t(`item.${value}`);
  }
  if (columnKey === "role" && typeof value === "string" && ROLE_VALUES.includes(value)) {
    return value === "ADMIN" || value === "SUPER_ADMIN" ? t("roles.MANAGER") : t(`roles.${value}`);
  }
  if (columnKey === "target" && typeof value === "string") {
    return ROLE_VALUES.includes(value) ? (value === "ADMIN" || value === "SUPER_ADMIN" ? t("roles.MANAGER") : t(`roles.${value}`)) : t("content.target.all");
  }
  if (columnKey === "term" && typeof value === "string") {
    return t(`teacher.materials.term.${value}`);
  }
  if (columnKey === "type" && typeof value === "string") {
    // Material types are backend enums — map them to localized labels.
    return t(`teacher.materials.type.${value}`);
  }
  if (typeof value === "boolean") return value ? "✓" : "✗";
  return String(value);
}

export function SectionListPage() {
  const { t } = useI18n();
  const location = useLocation();
  const segments = location.pathname.split("/").filter(Boolean);
  const [prefix, sectionName, sub] = segments;

  const registry = registryFor(`/${prefix ?? ""}`);
  const def = sectionName ? registry[sectionName] : undefined;

  // Resolve a human-readable section title. Never surface a raw technical path
  // or an unresolved translation key as a visible label — if a section has no
  // registered translation, fall back to a proper "not found" message.
  const title = (() => {
    if (def?.titleKey) return t(def.titleKey);
    const key = sub && ACTIVITY_CATEGORIES.includes(sub) ? `item.${sub}` : sectionName ? `item.${sectionName}` : null;
    if (!key) return t("state.notFound.title");
    const translated = t(key);
    return translated === key ? t("state.notFound.title") : translated;
  })();

  const activitiesQuery = useQuery({
    queryKey: ["section", location.pathname],
    queryFn: () => sectionList<Record<string, Row[]>>(def?.apiPath ?? location.pathname),
    enabled: def?.kind === "activities" && Boolean(def?.apiPath),
    retry: 1
  });

  const tableQuery = useQuery({
    queryKey: ["section", location.pathname],
    queryFn: () => sectionList<Row[]>(def?.apiPath ?? location.pathname),
    enabled: (def?.kind ?? "table") === "table" && Boolean(def?.apiPath),
    retry: 1
  });

  if (!def) {
    return (
      <>
        <PageHeader title={title} />
        <Card>
          <EmptyState title={t("state.empty.title")} body={t("page.comingSoon")} />
        </Card>
      </>
    );
  }

  if (def.kind === "info") {
    return (
      <>
        <PageHeader title={t(def.titleKey)} />
        <Card>
          <CardBody>
            <p className="text-sm leading-relaxed text-muted">{t(def.bodyKey ?? "page.comingSoon")}</p>
          </CardBody>
        </Card>
      </>
    );
  }

  let rows: Row[] = [];
  let isLoading = true;
  let isError = false;
  let refetch: () => void = () => undefined;

  if (def.kind === "activities") {
    isLoading = activitiesQuery.isLoading;
    isError = activitiesQuery.isError;
    refetch = () => void activitiesQuery.refetch();
    const grouped = activitiesQuery.data;
    if (grouped) {
      if (sub && grouped[sub]) {
        rows = grouped[sub];
      } else {
        rows = Object.entries(grouped).flatMap(([category, items]) => items.map((item) => ({ ...item, category })));
      }
    }
  } else {
    isLoading = tableQuery.isLoading;
    isError = tableQuery.isError;
    refetch = () => void tableQuery.refetch();
    rows = tableQuery.data ?? [];
  }

  const columns: Array<Column<Row>> = rows.length
    ? Object.keys(rows[0])
        .filter((key) => key !== "id")
        .map((key) => ({
          key,
          header: (() => {
            const translated = t(`column.${key}`);
            return translated !== `column.${key}` ? translated : prettify(key);
          })(),
          render: (row) => renderCell(key, row[key], t)
        }))
    : [];

  return (
    <>
      <PageHeader title={title} />
      <Card>
        <DataTable<Row>
          rowKey={(row) => String(row.id ?? row.name ?? JSON.stringify(row))}
          rows={rows}
          columns={columns}
          loading={isLoading}
          error={isError}
          onRetry={() => refetch()}
        />
      </Card>
    </>
  );
}
