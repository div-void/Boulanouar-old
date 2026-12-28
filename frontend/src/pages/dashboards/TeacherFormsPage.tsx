import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarPlus, Lock, LockOpen, Pencil, Plus, Trash2, Users } from "lucide-react";
import { teacherApi, type FormType, type TeacherForm, type TeacherFormPayload, type FormSubmissionItem, type Subject } from "../../api/endpoints";
import { PageHeader } from "./shared";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Field, Input, Select, Textarea } from "../../components/ui/Input";
import { Modal } from "../../components/ui/Modal";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { StatusBadge } from "../../components/ui/Badge";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";

const FORM_TYPES: FormType[] = ["competition", "activity", "trip", "event"];

export function TeacherFormsPage() {
  const { t } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [editTarget, setEditTarget] = useState<TeacherForm | null>(null);
  const [submissionsFor, setSubmissionsFor] = useState<string | null>(null);

  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["teacher", "forms"], queryFn: teacherApi.listForms, retry: 1 });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["teacher", "forms"] });

  const publish = useMutation({ mutationFn: teacherApi.publishForm, onSuccess: () => { invalidate(); toast(t("content.published"), "success"); }, onError: () => toast(t("state.error.body"), "error") });
  const unpublish = useMutation({ mutationFn: teacherApi.unpublishForm, onSuccess: () => { invalidate(); toast(t("content.unpublished"), "success"); }, onError: () => toast(t("state.error.body"), "error") });
  const open = useMutation({ mutationFn: teacherApi.openForm, onSuccess: invalidate, onError: () => toast(t("state.error.body"), "error") });
  const close = useMutation({ mutationFn: teacherApi.closeForm, onSuccess: invalidate, onError: () => toast(t("state.error.body"), "error") });
  const remove = useMutation({
    mutationFn: teacherApi.deleteForm,
    onSuccess: () => {
      invalidate();
      toast(t("content.deleted"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  return (
    <>
      <PageHeader
        title={t("teacher.forms.title")}
        subtitle={t("teacher.forms.subtitle")}
        action={
          <Button size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => setCreateOpen(true)}>
            {t("teacher.forms.create")}
          </Button>
        }
      />
      <Card>
        {isError ? (
          <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
        ) : isLoading ? (
          <div className="p-5 text-sm text-muted">{t("common.loading")}</div>
        ) : !data || data.length === 0 ? (
          <EmptyState icon={<CalendarPlus className="h-7 w-7" aria-hidden="true" />} title={t("teacher.forms.empty")} body={t("teacher.forms.emptyBody")} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
                  <th className="px-5 py-3 text-start font-medium">{t("column.title")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("teacher.forms.type")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("column.date")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("teacher.forms.deadline")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("column.status")}</th>
                  <th className="px-5 py-3 text-end font-medium">{t("column.action")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60">
                {data.map((row) => (
                  <tr key={row.id}>
                    <td className="px-5 py-3">
                      <p className="font-medium text-heading">{row.title}</p>
                      <p className="text-xs text-muted">
                        {row.location ?? "—"}
                        {row.max_participants != null
                          ? ` · ${row.submission_count ?? 0}/${row.max_participants}`
                          : row.submission_count != null
                            ? ` · ${row.submission_count}`
                            : ""}
                      </p>
                    </td>
                    <td className="px-5 py-3 text-muted">{t(`teacher.forms.type.${row.form_type}`)}</td>
                    <td className="px-5 py-3 text-muted">{row.event_date}</td>
                    <td className="px-5 py-3 text-muted">{row.registration_deadline ? row.registration_deadline.slice(0, 10) : "—"}</td>
                    <td className="px-5 py-3">
                      <div className="flex flex-wrap gap-1">
                        <StatusBadge status={row.is_published ? t("status.published") : t("status.draft")} />
                        <StatusBadge status={row.is_open ? t("teacher.forms.open") : t("teacher.forms.closed")} />
                      </div>
                    </td>
                    <td className="px-5 py-3">
                      <div className="flex flex-wrap justify-end gap-2">
                        <Button variant="outline" size="sm" icon={<Users className="h-4 w-4" />} onClick={() => setSubmissionsFor(row.id)}>
                          {t("teacher.forms.submissions")}
                        </Button>
                        <Button variant="outline" size="sm" icon={<Pencil className="h-4 w-4" />} onClick={() => setEditTarget(row)} aria-label={t("common.edit")}>
                          {t("common.edit")}
                        </Button>
                        {row.is_published ? (
                          <Button variant="outline" size="sm" onClick={() => unpublish.mutate(row.id)}>
                            {t("content.unpublish")}
                          </Button>
                        ) : (
                          <Button variant="outline" size="sm" onClick={() => publish.mutate(row.id)}>
                            {t("content.publish")}
                          </Button>
                        )}
                        {row.is_open ? (
                          <Button variant="outline" size="sm" icon={<Lock className="h-4 w-4" />} onClick={() => close.mutate(row.id)}>
                            {t("teacher.forms.closeRegistration")}
                          </Button>
                        ) : (
                          <Button variant="outline" size="sm" icon={<LockOpen className="h-4 w-4" />} onClick={() => open.mutate(row.id)}>
                            {t("teacher.forms.openRegistration")}
                          </Button>
                        )}
                        <Button variant="danger" size="sm" icon={<Trash2 className="h-4 w-4" />} onClick={() => remove.mutate(row.id)}>
                          {t("common.delete")}
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {createOpen ? <FormModal onClose={() => setCreateOpen(false)} onSaved={() => { invalidate(); setCreateOpen(false); }} /> : null}
      {editTarget ? (
        <FormModal
          target={editTarget}
          onClose={() => setEditTarget(null)}
          onSaved={() => {
            invalidate();
            setEditTarget(null);
          }}
        />
      ) : null}
      {submissionsFor ? <SubmissionsModal formId={submissionsFor} onClose={() => setSubmissionsFor(null)} /> : null}
    </>
  );
}

function FormModal({
  target,
  onClose,
  onSaved
}: {
  /** Existing form to edit; null creates a new one. */
  target?: TeacherForm;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { data: subjects } = useQuery({ queryKey: ["teacher", "subjects"], queryFn: teacherApi.subjects, retry: 1 });
  const [form, setForm] = useState({
    title: target?.title ?? "",
    description: target?.description ?? "",
    form_type: target?.form_type ?? ("competition" as FormType),
    event_date: target?.event_date ?? "",
    event_time: target?.event_time ?? "",
    location: target?.location ?? "",
    registration_deadline: target?.registration_deadline ? target.registration_deadline.slice(0, 16) : "",
    max_participants: target?.max_participants?.toString() ?? "",
    instructions: target?.instructions ?? "",
    subject_id: target?.subject_id ?? "",
    is_published: target?.is_published ?? false
  });
  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  const subjectLabel = (s: Subject) => (locale === "ar" ? s.name_ar : s.name_en);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      const payload: TeacherFormPayload = {
        title: form.title,
        description: form.description || null,
        form_type: form.form_type,
        event_date: form.event_date,
        event_time: form.event_time || null,
        location: form.location || null,
        registration_deadline: form.registration_deadline ? new Date(form.registration_deadline).toISOString() : null,
        max_participants: form.max_participants ? Number(form.max_participants) : null,
        instructions: form.instructions || null,
        is_published: form.is_published,
        subject_id: form.subject_id || null
      };
      if (target) {
        await teacherApi.updateForm(target.id, payload);
        toast(t("common.save"), "success");
      } else {
        await teacherApi.createForm(payload);
        toast(t("teacher.forms.created"), "success");
      }
      onSaved();
    } catch {
      setError(t("state.error.body"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title={target ? t("common.edit") : t("teacher.forms.create")}>
      <div className="space-y-4">
        <Field label={t("column.title")} htmlFor="tf-title">
          <Input id="tf-title" value={form.title} onChange={set("title")} />
        </Field>
        <Field label={t("teacher.forms.type")} htmlFor="tf-type">
          <Select id="tf-type" value={form.form_type} onChange={set("form_type")}>
            {FORM_TYPES.map((type) => (
              <option key={type} value={type}>
                {t(`teacher.forms.type.${type}`)}
              </option>
            ))}
          </Select>
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("column.date")} htmlFor="tf-date">
            <Input id="tf-date" type="date" value={form.event_date} onChange={set("event_date")} />
          </Field>
          <Field label={t("column.time")} htmlFor="tf-time">
            <Input id="tf-time" type="time" value={form.event_time} onChange={set("event_time")} />
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("teacher.forms.location")} htmlFor="tf-location">
            <Input id="tf-location" value={form.location} onChange={set("location")} />
          </Field>
          <Field label={t("teacher.forms.maxParticipants")} htmlFor="tf-max">
            <Input id="tf-max" type="number" min={1} value={form.max_participants} onChange={set("max_participants")} />
          </Field>
        </div>
        <Field label={t("teacher.forms.deadline")} htmlFor="tf-deadline">
          <Input id="tf-deadline" type="datetime-local" value={form.registration_deadline} onChange={set("registration_deadline")} />
        </Field>
        <Field label={t("teacher.forms.subject")} htmlFor="tf-subject">
          <Select id="tf-subject" value={form.subject_id} onChange={set("subject_id")}>
            <option value="">{t("teacher.forms.noSubject")}</option>
            {(subjects ?? []).map((subject) => (
              <option key={subject.id} value={subject.id}>
                {subjectLabel(subject)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("teacher.forms.instructions")} htmlFor="tf-instructions">
          <Textarea id="tf-instructions" value={form.instructions} onChange={set("instructions")} />
        </Field>
        <Field label={t("column.description")} htmlFor="tf-description">
          <Textarea id="tf-description" value={form.description} onChange={set("description")} />
        </Field>
        {error ? <p role="alert" className="text-sm text-clay">{error}</p> : null}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={busy} icon={<Plus className="h-4 w-4" />} onClick={() => void submit()}>{target ? t("common.save") : t("teacher.forms.create")}</Button>
        </div>
      </div>
    </Modal>
  );
}

function SubmissionsModal({ formId, onClose }: { formId: string; onClose: () => void }) {
  const { t } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["teacher", "forms", formId, "submissions"],
    queryFn: () => teacherApi.listSubmissions(formId),
    retry: 1
  });
  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: "accepted" | "rejected" }) => teacherApi.setSubmissionStatus(formId, id, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["teacher", "forms", formId, "submissions"] });
      toast(t("state.success"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  const rows: FormSubmissionItem[] = data ?? [];

  return (
    <Modal open onClose={onClose} title={t("teacher.forms.submissions")}>
      {isError ? (
        <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
      ) : isLoading ? (
        <p className="text-sm text-muted">{t("common.loading")}</p>
      ) : rows.length === 0 ? (
        <EmptyState icon={<Users className="h-7 w-7" aria-hidden="true" />} title={t("teacher.forms.noSubmissions")} body={t("teacher.forms.noSubmissionsBody")} />
      ) : (
        <ul className="divide-y divide-line/60">
          {rows.map((row) => (
            <li key={row.id} className="flex flex-col gap-2 px-1 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="font-medium text-heading">{row.student_first_name} {row.student_last_name}</p>
                <p className="text-xs text-muted">
                  {t("form.parentFullName")}: {row.parent_full_name} — {row.parent_contact}
                </p>
                <p className="text-xs text-muted">{row.academic_level}{row.date_of_birth ? ` — ${row.date_of_birth}` : row.age ? ` — ${row.age}${t("common.yearsShort")}` : ""}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <StatusBadge status={t(`status.${row.status}`)} />
                {row.status === "submitted" ? (
                  <>
                    <Button variant="outline" size="sm" onClick={() => setStatus.mutate({ id: row.id, status: "accepted" })}>
                      {t("content.accept")}
                    </Button>
                    <Button variant="danger" size="sm" onClick={() => setStatus.mutate({ id: row.id, status: "rejected" })}>
                      {t("content.reject")}
                    </Button>
                  </>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}
