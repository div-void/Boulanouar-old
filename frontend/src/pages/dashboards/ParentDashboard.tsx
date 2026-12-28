import { useMutation, useQuery } from "@tanstack/react-query";
import { CalendarCheck, Download, FileText, Users } from "lucide-react";
import { materialsApi, parentApi, type StudentMaterial } from "../../api/endpoints";
import { resolveAssetUrl } from "../../api/client";
import { PageHeader, useGreeting } from "./shared";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { StatCard } from "../../components/ui/StatCard";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { useI18n } from "../../contexts/I18nContext";
import { useAuth } from "../../contexts/AuthContext";
import { useToast } from "../../contexts/ToastContext";

/** Parent portal home: linked children only. Every card renders data the
 * backend already authorization-filtered through the student_parents link
 * and the children's enrollments. */
export function ParentDashboard() {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const greeting = useGreeting();
  const { user } = useAuth();
  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["parent", "dashboard"], queryFn: parentApi.dashboard, retry: 1 });
  const download = useMutation({
    mutationFn: (item: StudentMaterial) => materialsApi.download(item.id, item.filename),
    onError: () => toast(t("state.error.body"), "error")
  });

  const levelName = (l: { name_en: string; name_ar: string } | null) => (l ? (locale === "ar" ? l.name_ar : l.name_en) : "");
  const subjectName = (s: { name_en: string; name_ar: string } | null) => (s ? (locale === "ar" ? s.name_ar : s.name_en) : "");

  return (
    <>
      <PageHeader title={`${greeting}, ${user?.full_name ?? ""}`} subtitle={t("parent.subtitle")} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <StatCard loading={isLoading} icon={Users} label={t("parent.children")} value={data ? String(data.children.length) : "—"} />
        <StatCard loading={isLoading} icon={CalendarCheck} label={t("student.assessments.title")} value={data ? String(data.assessments.length) : "—"} />
        <StatCard loading={isLoading} icon={FileText} label={t("item.materials")} value={data ? String(data.materials.length) : "—"} />
      </div>

      {isError ? (
        <div className="mt-6">
          <Card>
            <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
          </Card>
        </div>
      ) : (
        <>
        <div className="mt-6 grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader title={t("parent.children")} />
            <CardBody>
              <ul className="space-y-4">
                {(data?.children ?? []).map((child) => (
                  <li key={child.id}>
                    <p className="font-medium text-heading">{child.full_name ?? child.student_number}</p>
                    <p className="mt-0.5 text-xs text-muted">
                      {child.classes
                        .map(
                          (c) =>
                            `${c.level ? `${levelName(c.level)} — ` : ""}${c.name}${c.academic_year ? ` · ${c.academic_year}` : ""}`
                        )
                        .join(" | ") || child.student_number}
                    </p>
                  </li>
                ))}
                {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
                {data && data.children.length === 0 ? (
                  <EmptyState title={t("parent.noChildren")} body={t("parent.noChildrenBody")} />
                ) : null}
              </ul>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title={t("parent.childAssessments")} />
            <CardBody>
              <ul className="space-y-4">
                {(data?.assessments ?? []).map((item) => (
                  <li key={item.id}>
                    <p className="font-medium text-heading">{item.title}</p>
                    <p className="mt-0.5 text-xs text-muted">
                      {item.assessment_type ? t(`teacher.assessments.type.${item.assessment_type}`) : ""}
                      {item.subject ? ` · ${subjectName(item.subject)}` : ""}
                      {` — ${item.event_date}${item.event_time ? ` ${item.event_time}` : ""}`}
                    </p>
                  </li>
                ))}
                {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
                {data && data.assessments.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
              </ul>
            </CardBody>
          </Card>
        </div>

        <div className="mt-6 grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader title={t("parent.childMaterials")} />
            <CardBody>
              <ul className="space-y-4">
                {(data?.materials ?? []).map((item) => (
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
                {!data && isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
                {data && data.materials.length === 0 ? <li className="text-sm text-muted">{t("state.empty.body")}</li> : null}
              </ul>
            </CardBody>
          </Card>
        </div>
        </>
      )}
    </>
  );
}
