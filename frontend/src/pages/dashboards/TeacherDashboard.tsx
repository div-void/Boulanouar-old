import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ClipboardCheck, ClipboardList, GraduationCap, Users } from "lucide-react";
import { dashboardApi } from "../../api/endpoints";
import { PageHeader, useGreeting } from "./shared";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { StatCard } from "../../components/ui/StatCard";
import { DataTable } from "../../components/ui/DataTable";
import { useI18n } from "../../contexts/I18nContext";
import { useAuth } from "../../contexts/AuthContext";

export function TeacherDashboard() {
  const { t } = useI18n();
  const greeting = useGreeting();
  const { user } = useAuth();
  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["teacher", "overview"], queryFn: dashboardApi.teacherOverview });

  return (
    <>
      <PageHeader title={`${greeting}, ${user?.full_name ?? ""}`} subtitle={t("dash.scope.personal")} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard loading={isLoading} icon={GraduationCap} label={t("stats.myStudents")} value={data?.stats.my_students ?? "—"} />
        <StatCard loading={isLoading} icon={ClipboardList} label={t("item.myClasses")} value={data?.stats.classes ?? "—"} />
        <StatCard loading={isLoading} icon={ClipboardCheck} label={t("pending.grading")} value={data?.stats.pending_grading ?? "—"} />
        <StatCard loading={isLoading} icon={Users} label={t("stats.avgGrade")} value={data ? data.stats.avg_grade.toFixed(1) : "—"} />
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title={t("item.myClasses")} />
          <DataTable
            rowKey={(row) => row.id}
            loading={isLoading}
            error={isError}
            onRetry={() => refetch()}
            rows={data?.classes ?? []}
            columns={[
              { key: "name", header: t("column.class") },
              { key: "students", header: t("stats.students") },
              { key: "room", header: t("column.room") },
              { key: "next", header: t("column.next") }
            ]}
          />
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader title={t("today.schedule")} />
            <CardBody>
              <ul className="space-y-4">
                {(data?.schedule_today ?? []).map((slot) => (
                  <li key={slot.id} className="flex items-start justify-between gap-3 text-sm">
                    <div>
                      <p className="font-medium text-heading">{slot.subject}</p>
                      <p className="mt-0.5 text-xs text-muted">{slot.class} — {slot.room}</p>
                    </div>
                    <span className="whitespace-nowrap text-xs text-muted">{slot.time}</span>
                  </li>
                ))}
                {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
                {data && data.schedule_today.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
              </ul>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title={t("upcoming.deadlines")} action={<CalendarDays className="h-4 w-4 text-muted" aria-hidden="true" />} />
            <CardBody>
              <ul className="space-y-4">
                {(data?.pending_grading ?? []).map((task) => (
                  <li key={task.id} className="text-sm">
                    <p className="font-medium text-heading">{task.title}</p>
                    <p className="mt-0.5 text-xs text-muted">
                      {task.class}
                      {task.due ? ` — ${t("column.due")}: ${task.due}` : ""}
                    </p>
                  </li>
                ))}
                {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
                {data && data.pending_grading.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
              </ul>
            </CardBody>
          </Card>
        </div>
      </div>
    </>
  );
}
