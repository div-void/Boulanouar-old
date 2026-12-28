import { useQuery } from "@tanstack/react-query";
import { Building2, CalendarDays, ClipboardList, GraduationCap, UserCheck, Users } from "lucide-react";
import { dashboardApi } from "../../api/endpoints";
import { PageHeader, useGreeting } from "./shared";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { StatCard } from "../../components/ui/StatCard";
import { BarChart, DonutChart } from "../../components/charts/Charts";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { useI18n } from "../../contexts/I18nContext";
import { useAuth } from "../../contexts/AuthContext";
import { InstitutionInfoCard } from "./InstitutionInfoCard";

export function ManagerDashboard() {
  const { t, locale } = useI18n();
  const greeting = useGreeting();
  const { user } = useAuth();
  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["manager", "overview"], queryFn: dashboardApi.managerOverview, retry: 1 });

  const hasData = data && (
    data.stats.students > 0 ||
    data.stats.teachers > 0
  );

  return (
    <>
      <PageHeader title={`${greeting}, ${user?.full_name ?? ""}`} subtitle={`${t("dash.scope.institution")} — ${user?.institution ?? t("institution.name")}`} />

      {isError ? (
        <div className="mt-6">
          <Card>
            <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
          </Card>
        </div>
      ) : (
        <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard loading={isLoading} icon={GraduationCap} label={t("stats.students")} value={data?.stats.students.toLocaleString() ?? "—"} />
        <StatCard loading={isLoading} icon={UserCheck} label={t("stats.teachers")} value={data?.stats.teachers ?? "—"} />
        <StatCard loading={isLoading} icon={Building2} label={t("item.classrooms")} value={data?.stats.classrooms ?? "—"} />
        <StatCard loading={isLoading} icon={ClipboardList} label={t("stats.classes")} value={data?.stats.classes ?? "—"} />
        <StatCard loading={isLoading} icon={Users} label={t("stats.attendanceRate")} value={data ? `${data.stats.attendance_rate}%` : "—"} />
        <StatCard loading={isLoading} icon={CalendarDays} label={t("stats.events")} value={data?.stats.upcoming_events ?? "—"} />
        <StatCard loading={isLoading} icon={Building2} label={t("stats.facilities")} value={data?.stats.facilities ?? "—"} />
      </div>

      {hasData ? (
        <div className="mt-6 grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader title={t("charts.enrollmentsByLevel")} />
            <CardBody>{data ? <BarChart data={data.enrollments_by_level} /> : null}</CardBody>
          </Card>
          <Card>
            <CardHeader title={t("charts.attendanceSplit")} />
            <CardBody>{data ? <DonutChart segments={data.attendance_split.map((s) => ({ label: t(s.label), value: s.value }))} /> : null}</CardBody>
          </Card>
        </div>
      ) : !isLoading ? (
        <div className="mt-6">
          <Card>
            <EmptyState title={t("state.empty.title")} body={t("state.empty.body")} />
          </Card>
        </div>
      ) : null}

      <div className="mt-6 grid gap-4 xl:grid-cols-2">
        <InstitutionInfoCard />
        <Card>
          <CardHeader title={t("recent.announcements")} />
          <CardBody>
            <ul className="space-y-4">
              {(data?.announcements ?? []).map((item) => (
                <li key={item.id}>
                  <p className="font-medium text-heading">{locale === "ar" ? item.title_ar : item.title_en}</p>
                  <p className="mt-0.5 text-xs text-muted">{item.date}</p>
                </li>
              ))}
              {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
              {data && data.announcements.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
            </ul>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title={t("recent.events")} />
          <CardBody>
            <ul className="space-y-4">
              {(data?.events ?? []).map((item) => (
                <li key={item.id} className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-medium text-heading">{locale === "ar" ? item.title_ar : item.title_en}</p>
                    <p className="mt-0.5 text-xs text-muted">{item.location}</p>
                  </div>
                  <span className="whitespace-nowrap text-xs text-muted">{item.date}</span>
                </li>
              ))}
              {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
              {data && data.events.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
            </ul>
          </CardBody>
        </Card>
      </div>
        </>
      )}
    </>
  );
}
