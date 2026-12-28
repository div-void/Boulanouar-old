import { useQuery } from "@tanstack/react-query";
import { Building2, CalendarDays, ClipboardList, GraduationCap, ShieldCheck, UserCheck, Users } from "lucide-react";
import { dashboardApi } from "../../api/endpoints";
import { PageHeader, useGreeting } from "./shared";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { StatCard } from "../../components/ui/StatCard";
import { StatusBadge } from "../../components/ui/Badge";
import { DataTable } from "../../components/ui/DataTable";
import { BarChart, LineChart } from "../../components/charts/Charts";
import { EmptyState } from "../../components/ui/States";
import { useI18n } from "../../contexts/I18nContext";
import { useAuth } from "../../contexts/AuthContext";
import { InstitutionInfoCard } from "./InstitutionInfoCard";

export function AdminDashboard() {
  const { t } = useI18n();
  const greeting = useGreeting();
  const { user } = useAuth();
  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["admin", "overview"], queryFn: dashboardApi.adminOverview });

  const hasData = data && (
    data.stats.students > 0 ||
    data.stats.teachers > 0 ||
    data.stats.institutions > 0
  );

  return (
    <>
      <PageHeader
        title={`${greeting}, ${user?.full_name ?? ""}`}
        subtitle={t("dash.scope.platform")}
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard loading={isLoading} icon={Building2} label={t("stats.institutions")} value={data?.stats.institutions ?? "—"} />
        <StatCard loading={isLoading} icon={GraduationCap} label={t("stats.students")} value={data?.stats.students.toLocaleString() ?? "—"} />
        <StatCard loading={isLoading} icon={UserCheck} label={t("stats.teachers")} value={data?.stats.teachers ?? "—"} />
        <StatCard loading={isLoading} icon={ShieldCheck} label={t("stats.managers")} value={data?.stats.managers ?? "—"} />
        <StatCard loading={isLoading} icon={ClipboardList} label={t("stats.classes")} value={data?.stats.classes ?? "—"} />
        <StatCard loading={isLoading} icon={Users} label={t("stats.activeUsers")} value={data?.stats.active_users ?? "—"} />
        <StatCard loading={isLoading} icon={UserCheck} label={t("stats.registrations")} value={data?.stats.pending_registrations ?? "—"} />
        <StatCard loading={isLoading} icon={CalendarDays} label={t("stats.events")} value={data?.stats.upcoming_events ?? "—"} />
      </div>

      {hasData ? (
        <div className="mt-6 grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader title={t("charts.usersByRole")} />
            <CardBody>
              {data ? (
                <BarChart data={data.users_by_role.map((item) => ({ label: t(item.label), value: item.value }))} />
              ) : null}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title={t("charts.registrationsTrend")} />
            <CardBody>{data ? <LineChart points={data.registrations_trend} /> : null}</CardBody>
          </Card>
        </div>
      ) : !isLoading ? (
        <div className="mt-6">
          <Card>
            <EmptyState
              title={t("state.empty.title")}
              body={t("state.empty.body")}
            />
          </Card>
        </div>
      ) : null}

      <div className="mt-6 grid gap-4 xl:grid-cols-[1.4fr_1fr]">
        <div className="space-y-4">
          <Card>
            <CardHeader title={t("recent.registrations")} action={data?.recent_registrations?.length ? <StatusBadge status={t("status.pending")} /> : undefined} />
            <DataTable
              rowKey={(row) => row.id}
              loading={isLoading}
              error={isError}
              onRetry={() => refetch()}
              rows={data?.recent_registrations ?? []}
              columns={[
                { key: "name", header: t("column.name") },
                { key: "level", header: t("column.level"), render: (row) => (row.level.startsWith?.("level.") ? t(row.level) : row.level) },
                { key: "date", header: t("column.date") },
                {
                  key: "status",
                  header: t("column.status"),
                  render: (row) => <StatusBadge status={t(`status.${row.status}`)} />
                }
              ]}
            />
          </Card>
          <InstitutionInfoCard />
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title={t("recent.activity")} />
            <CardBody>
              <ul className="space-y-3">
                {(data?.activity ?? []).map((item) => (
                  <li key={item.id} className="flex items-start justify-between gap-3 text-sm">
                    <span className="text-heading">{item.action}</span>
                    <span className="whitespace-nowrap text-xs text-muted">{item.time}</span>
                  </li>
                ))}
                {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
                {data && data.activity.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
              </ul>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title={t("system.status")} />
            <CardBody>
              <dl className="space-y-3 text-sm">
                <div className="flex items-center justify-between">
                  <dt className="text-muted">{t("system.db")}</dt>
                  <dd>{data ? <StatusBadge status={t(data.system.database)} /> : "—"}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-muted">{t("system.api")}</dt>
                  <dd className="font-medium text-heading">{data ? "v" + data.system.api_version : "—"}</dd>
                </div>
              </dl>
            </CardBody>
          </Card>
        </div>
      </div>
    </>
  );
}
