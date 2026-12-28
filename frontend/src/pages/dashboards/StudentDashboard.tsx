import { useMutation, useQuery } from "@tanstack/react-query";
import { Bell, CalendarDays, ClipboardList, Download, GraduationCap, Trophy } from "lucide-react";
import { dashboardApi, materialsApi, studentApi, type StudentMaterial } from "../../api/endpoints";
import { resolveAssetUrl } from "../../api/client";
import { PageHeader, useGreeting } from "./shared";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { StatCard } from "../../components/ui/StatCard";
import { DataTable } from "../../components/ui/DataTable";
import { LineChart } from "../../components/charts/Charts";
import { StatusBadge } from "../../components/ui/Badge";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { useI18n } from "../../contexts/I18nContext";
import { useAuth } from "../../contexts/AuthContext";
import { useToast } from "../../contexts/ToastContext";

export function StudentDashboard() {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const greeting = useGreeting();
  const { user } = useAuth();
  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["student", "overview"], queryFn: dashboardApi.studentOverview, retry: 1 });
  const { data: assessments, isLoading: assessmentsLoading, isError: assessmentsError, refetch: refetchAssessments } = useQuery({ queryKey: ["student", "assessments"], queryFn: studentApi.assessments, retry: 1 });
  const { data: materials, isLoading: materialsLoading, isError: materialsError, refetch: refetchMaterials } = useQuery({ queryKey: ["student", "materials"], queryFn: studentApi.materials, retry: 1 });
  const download = useMutation({
    mutationFn: (item: StudentMaterial) => materialsApi.download(item.id, item.filename),
    onError: () => toast(t("state.error.body"), "error")
  });

  const subjectName = (s: { name_en: string; name_ar: string } | null) => (s ? (locale === "ar" ? s.name_ar : s.name_en) : "");

  return (
    <>
      <PageHeader title={`${greeting}, ${user?.full_name ?? ""}`} subtitle={t("dash.scope.personal")} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard loading={isLoading} icon={GraduationCap} label={t("stats.avgGrade")} value={data ? data.average.toFixed(1) : "—"} />
        <StatCard loading={isLoading} icon={ClipboardList} label={t("stats.todaySessions")} value={data?.schedule_today.length ?? "—"} hint={t("today.schedule")} />
        <StatCard loading={isLoading} icon={CalendarDays} label={t("upcoming.deadlines")} value={data?.assignments_due.length ?? "—"} />
        <StatCard loading={isLoading} icon={Trophy} label={t("section.activities")} value={data?.activities.length ?? "—"} />
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title={t("charts.gradeProgress")} />
          <CardBody>
            {data && data.progress.length > 0 ? (
              <LineChart points={data.progress} />
            ) : !isLoading ? (
              <EmptyState title={t("state.empty.title")} body={t("state.empty.body")} />
            ) : null}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title={t("today.schedule")} />
          <DataTable
            rowKey={(row) => row.id}
            loading={isLoading}
            error={isError}
            onRetry={() => refetch()}
            rows={data?.schedule_today ?? []}
            columns={[
              { key: "time", header: t("column.time") },
              { key: "subject", header: t("column.subject") },
              { key: "room", header: t("column.room") }
            ]}
          />
        </Card>
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-3">
        <Card>
          <CardHeader title={t("student.assessments.title")} />
          <CardBody>
            {assessmentsError ? (
              <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetchAssessments()} />
            ) : (
              <ul className="space-y-4">
                {(assessments ?? []).map((item) => (
                  <li key={item.id}>
                    <p className="font-medium text-heading">{item.title}</p>
                    <p className="mt-0.5 text-xs text-muted">
                      {item.assessment_type ? t(`teacher.assessments.type.${item.assessment_type}`) : ""}
                      {item.subject ? ` · ${subjectName(item.subject)}` : ""}
                      {` — ${item.event_date}${item.event_time ? ` ${item.event_time}` : ""}`}
                    </p>
                  </li>
                ))}
                {assessmentsLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
                {assessments && assessments.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
              </ul>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title={t("item.materials")} />
          <CardBody>
            {materialsError ? (
              <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetchMaterials()} />
            ) : (
              <ul className="space-y-4">
                {(materials ?? []).map((item) => (
                  <li key={item.id}>
                    <p className="font-medium text-heading">{item.title}</p>
                    <p className="mt-0.5 text-xs text-muted">
                      {t(`teacher.materials.type.${item.material_type}`)}
                      {item.subject ? ` · ${subjectName(item.subject)}` : ""}
                      {item.due_at ? ` — ${t("teacher.materials.due")}: ${item.due_at.slice(0, 10)}` : ""}
                    </p>
                    {item.filename ? (
                      <button
                        type="button"
                        onClick={() => download.mutate(item)}
                        className="focus-ring mt-1 inline-flex items-center gap-1 text-xs text-accent hover:underline"
                      >
                        <Download className="h-3 w-3" aria-hidden="true" />
                        {t("common.download")}
                      </button>
                    ) : item.url ? (
                      <a href={resolveAssetUrl(item.url)} className="focus-ring text-xs text-accent hover:underline" target="_blank" rel="noreferrer">
                        {t("common.download")}
                      </a>
                    ) : null}
                  </li>
                ))}
                {materialsLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
                {materials && materials.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
              </ul>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title={t("notifications.title")} action={<Bell className="h-4 w-4 text-muted" aria-hidden="true" />} />
          <CardBody>
            <ul className="space-y-4">
              {(data?.notifications ?? []).map((note) => (
                <li key={note.id} className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-medium text-heading">{note.title}</p>
                    <p className="mt-0.5 text-xs text-muted">{note.body}</p>
                  </div>
                  {note.read ? null : <StatusBadge status={t("notifications.unread")} />}
                </li>
              ))}
              {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
              {data && data.notifications.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
            </ul>
          </CardBody>
        </Card>
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title={t("upcoming.deadlines")} />
          <CardBody>
            <ul className="space-y-4">
              {(data?.assignments_due ?? []).map((task) => (
                <li key={task.id}>
                  <p className="font-medium text-heading">{task.title}</p>
                  <p className="mt-0.5 text-xs text-muted">{task.subject} — {task.due}</p>
                </li>
              ))}
              {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
              {data && data.assignments_due.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
            </ul>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title={t("section.activities")} />
          <CardBody>
            <ul className="space-y-4">
              {(data?.activities ?? []).map((item, index) => (
                <li key={`${item.title}-${index}`} className="flex items-start justify-between gap-3 text-sm">
                  <div>
                    <p className="font-medium text-heading">{item.title}</p>
                    <p className="mt-0.5 text-xs text-muted">{t(`item.${item.category}`)}</p>
                  </div>
                  <span className="whitespace-nowrap text-xs text-muted">{item.date}</span>
                </li>
              ))}
              {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
              {data && data.activities.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
            </ul>
          </CardBody>
        </Card>
      </div>
    </>
  );
}
