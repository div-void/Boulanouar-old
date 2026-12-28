import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, Plus, Trash2 } from "lucide-react";
import { teacherApi, type AssessmentType, type Subject, type TeachingAssignment } from "../../api/endpoints";
import { PageHeader } from "./shared";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Field, Input, Select, Textarea } from "../../components/ui/Input";
import { Modal } from "../../components/ui/Modal";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { StatusBadge } from "../../components/ui/Badge";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";

const ASSESSMENT_TYPES: AssessmentType[] = ["exam", "test", "quiz", "oral", "homework"];
const TERMS = ["term1", "term2", "term3"] as const;

export function TeacherAssessmentsPage() {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);

  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["teacher", "assessments"], queryFn: teacherApi.listAssessments, retry: 1 });
  const { data: assignments } = useQuery({ queryKey: ["teacher", "assignments"], queryFn: teacherApi.listAssignments, retry: 1 });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["teacher", "assessments"] });

  const publish = useMutation({ mutationFn: teacherApi.publishAssessment, onSuccess: () => { invalidate(); toast(t("content.published"), "success"); }, onError: () => toast(t("state.error.body"), "error") });
  const unpublish = useMutation({ mutationFn: teacherApi.unpublishAssessment, onSuccess: () => { invalidate(); toast(t("content.unpublished"), "success"); }, onError: () => toast(t("state.error.body"), "error") });
  const remove = useMutation({
    mutationFn: teacherApi.removeAssessment,
    onSuccess: () => {
      invalidate();
      toast(t("content.deleted"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  const classById = new Map<string, TeachingAssignment>((assignments ?? []).map((a) => [a.class.id, a]));
  const levelName = (l: { name_en: string; name_ar: string }) => (locale === "ar" ? l.name_ar : l.name_en);

  return (
    <>
      <PageHeader
        title={t("teacher.assessments.title")}
        subtitle={t("teacher.assessments.subtitle")}
        action={
          <Button size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => setCreateOpen(true)}>
            {t("teacher.assessments.create")}
          </Button>
        }
      />
      <Card>
        {isError ? (
          <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
        ) : isLoading ? (
          <div className="p-5 text-sm text-muted">{t("common.loading")}</div>
        ) : !data || data.length === 0 ? (
          <EmptyState icon={<ClipboardCheck className="h-7 w-7" aria-hidden="true" />} title={t("teacher.assessments.empty")} body={t("teacher.assessments.emptyBody")} />
        ) : (
          <ul className="divide-y divide-line/60">
            {data.map((row) => {
              const assignment = row.target_class_id ? classById.get(row.target_class_id) : undefined;
              const targetLabel = row.is_public
                ? t("content.target.all")
                : assignment
                  ? `${assignment.level ? `${levelName(assignment.level)} — ` : ""}${assignment.class.name}`
                  : t("teacher.assessments.noTarget");
              return (
                <li key={row.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <p className="font-medium text-heading">{row.title}</p>
                    <p className="text-xs text-muted">
                      {row.assessment_type ? t(`teacher.assessments.type.${row.assessment_type}`) : ""}
                      {row.event_date}{row.event_time ? ` — ${row.event_time}` : ""}
                      {row.term ? ` · ${t(`teacher.materials.term.${row.term}`)}` : ""}
                      {` · ${targetLabel}`}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <StatusBadge status={row.is_published ? t("status.published") : t("status.draft")} />
                    {row.is_published ? (
                      <Button variant="outline" size="sm" onClick={() => unpublish.mutate(row.id)}>
                        {t("content.unpublish")}
                      </Button>
                    ) : (
                      <Button variant="outline" size="sm" onClick={() => publish.mutate(row.id)}>
                        {t("content.publish")}
                      </Button>
                    )}
                    <Button variant="danger" size="sm" icon={<Trash2 className="h-4 w-4" />} onClick={() => remove.mutate(row.id)} aria-label={t("common.delete")}>
                      {t("common.delete")}
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      {createOpen ? <CreateAssessmentModal onClose={() => setCreateOpen(false)} onCreated={() => { invalidate(); setCreateOpen(false); }} /> : null}
    </>
  );
}

/** Level display name helper for the current locale (no hooks). */
function levelNameFor(locale: string, level: { name_en: string; name_ar: string }) {
  return locale === "ar" ? level.name_ar : level.name_en;
}

function CreateAssessmentModal({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { data: subjects } = useQuery({ queryKey: ["teacher", "subjects"], queryFn: teacherApi.subjects, retry: 1 });
  const { data: assignments } = useQuery({ queryKey: ["teacher", "assignments"], queryFn: teacherApi.listAssignments, retry: 1 });
  const [form, setForm] = useState({
    title: "",
    description: "",
    assessment_type: "test" as AssessmentType,
    subject_id: "",
    target_class_id: "",
    term: "term1" as (typeof TERMS)[number],
    event_date: "",
    event_time: "",
    instructions: "",
    is_public: false,
    is_published: false
  });
  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  const subjectLabel = (s: Subject) => (locale === "ar" ? s.name_ar : s.name_en);
  const levelName = (l: { name_en: string; name_ar: string }) => levelNameFor(locale, l);

  // Only classes where the teacher teaches the selected subject are offered.
  const eligibleClasses = (assignments ?? []).filter((a) => !form.subject_id || a.subject?.id === form.subject_id);

  async function submit() {
    if (!form.title || !form.subject_id || !form.event_date) {
      setError(t("form.required"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await teacherApi.createAssessment({
        title: form.title,
        description: form.description || null,
        assessment_type: form.assessment_type,
        subject_id: form.subject_id,
        term: form.term || null,
        event_date: form.event_date,
        event_time: form.event_time || null,
        instructions: form.instructions || null,
        target_class_id: form.target_class_id || null,
        is_public: form.is_public,
        is_published: form.is_published
      });
      toast(t("teacher.assessments.created"), "success");
      onCreated();
    } catch (err) {
      const message = err instanceof Error && "status" in err && err.status === 403 ? t("teacher.assessments.notAssigned") : t("state.error.body");
      setError(message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title={t("teacher.assessments.create")}>
      <div className="space-y-4">
        <Field label={t("column.title")} htmlFor="ta-title">
          <Input id="ta-title" value={form.title} onChange={set("title")} />
        </Field>
        <Field label={t("teacher.assessments.type")} htmlFor="ta-type">
          <Select id="ta-type" value={form.assessment_type} onChange={set("assessment_type")}>
            {ASSESSMENT_TYPES.map((type) => (
              <option key={type} value={type}>
                {t(`teacher.assessments.type.${type}`)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("teacher.forms.subject")} htmlFor="ta-subject" error={form.subject_id ? undefined : t("form.required")}>
          <Select id="ta-subject" value={form.subject_id} onChange={set("subject_id")}>
            <option value="">{t("form.required")}</option>
            {(subjects ?? []).map((subject) => (
              <option key={subject.id} value={subject.id}>
                {subjectLabel(subject)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("teacher.assessments.targetClass")} htmlFor="ta-class" hint={t("teacher.assessments.targetHint")}>
          <Select id="ta-class" value={form.target_class_id} onChange={set("target_class_id")}>
            <option value="">{t("teacher.assessments.noTarget")}</option>
            {eligibleClasses.map((assignment) => (
              <option key={assignment.id} value={assignment.class.id}>
                {assignment.class.name}
                {assignment.level ? ` — ${levelName(assignment.level)}` : ""}
                {assignment.academic_year ? ` (${assignment.academic_year.name})` : ""}
              </option>
            ))}
          </Select>
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("column.date")} htmlFor="ta-date">
            <Input id="ta-date" type="date" value={form.event_date} onChange={set("event_date")} />
          </Field>
          <Field label={t("column.time")} htmlFor="ta-time">
            <Input id="ta-time" type="time" value={form.event_time} onChange={set("event_time")} />
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("teacher.materials.term")} htmlFor="ta-term">
            <Select id="ta-term" value={form.term} onChange={set("term")}>
              {TERMS.map((term) => (
                <option key={term} value={term}>
                  {t(`teacher.materials.term.${term}`)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t("teacher.assessments.visibility")} htmlFor="ta-public">
            <Select id="ta-public" value={form.is_public ? "public" : "private"} onChange={(event) => setForm((c) => ({ ...c, is_public: event.target.value === "public" }))}>
              <option value="private">{t("teacher.assessments.visibilityPrivate")}</option>
              <option value="public">{t("teacher.assessments.visibilityPublic")}</option>
            </Select>
          </Field>
        </div>
        <Field label={t("teacher.forms.instructions")} htmlFor="ta-instructions">
          <Textarea id="ta-instructions" value={form.instructions} onChange={set("instructions")} />
        </Field>
        {error ? <p role="alert" className="text-sm text-clay">{error}</p> : null}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={busy} icon={<Plus className="h-4 w-4" />} onClick={() => void submit()}>{t("teacher.assessments.create")}</Button>
        </div>
      </div>
    </Modal>
  );
}
