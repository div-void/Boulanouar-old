import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CalendarCheck, Send } from "lucide-react";
import { publicFormsApi, type FormType } from "../api/endpoints";
import { ApiError } from "../api/client";
import { useI18n } from "../contexts/I18nContext";
import { useToast } from "../contexts/ToastContext";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { Field, Input, Select } from "../components/ui/Input";
import { Modal } from "../components/ui/Modal";
import { EmptyState, ErrorState } from "../components/ui/States";

const FORM_TYPES: FormType[] = ["competition", "activity", "trip", "event"];

export function PublicFormsPage() {
  const { t } = useI18n();
  const [typeFilter, setTypeFilter] = useState<FormType | "">("");
  const [submitFor, setSubmitFor] = useState<string | null>(null);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["public", "forms", typeFilter],
    queryFn: () => publicFormsApi.list(typeFilter || undefined),
    retry: 1
  });

  return (
    <div className="mx-auto max-w-7xl px-4 py-10">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-3xl font-semibold text-heading">{t("publicForms.title")}</h1>
          <p className="mt-2 text-sm text-muted">{t("publicForms.subtitle")}</p>
        </div>
        <div className="w-full sm:w-56">
          <Select value={typeFilter} onChange={(event) => setTypeFilter(event.target.value as FormType | "")} aria-label={t("teacher.forms.type")}>
            <option value="">{t("publicForms.allTypes")}</option>
            {FORM_TYPES.map((type) => (
              <option key={type} value={type}>
                {t(`teacher.forms.type.${type}`)}
              </option>
            ))}
          </Select>
        </div>
      </div>

      <div className="mt-8">
        {isError ? (
          <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
        ) : isLoading ? (
          <div className="p-5 text-sm text-muted">{t("common.loading")}</div>
        ) : !data || data.length === 0 ? (
          <EmptyState icon={<CalendarCheck className="h-7 w-7" aria-hidden="true" />} title={t("publicForms.empty")} body={t("publicForms.emptyBody")} />
        ) : (
          <ul className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {data.map((form) => {
              const remaining = form.max_participants != null ? Math.max(form.max_participants - (form.submission_count ?? 0), 0) : null;
              const full = remaining != null && remaining <= 0;
              return (
                <li key={form.id}>
                  <Card className="flex h-full flex-col justify-between">
                    <div className="p-5">
                      <p className="text-xs uppercase tracking-wide text-accent">{t(`teacher.forms.type.${form.form_type}`)}</p>
                      <h2 className="mt-1 text-lg font-semibold text-heading">{form.title}</h2>
                      <p className="mt-2 line-clamp-3 text-sm text-muted">{form.description ?? ""}</p>
                      <dl className="mt-4 space-y-1 text-xs text-muted">
                        <div className="flex justify-between">
                          <dt>{t("column.date")}</dt>
                          <dd>{form.event_date}{form.event_time ? ` — ${form.event_time}` : ""}</dd>
                        </div>
                        {form.location ? (
                          <div className="flex justify-between">
                            <dt>{t("teacher.forms.location")}</dt>
                            <dd>{form.location}</dd>
                          </div>
                        ) : null}
                        {form.registration_deadline ? (
                          <div className="flex justify-between">
                            <dt>{t("teacher.forms.deadline")}</dt>
                            <dd>{form.registration_deadline.slice(0, 10)}</dd>
                          </div>
                        ) : null}
                        {form.max_participants != null ? (
                          <div className="flex justify-between">
                            <dt>{t("teacher.forms.maxParticipants")}</dt>
                            <dd>{full ? t("publicForms.full") : `${form.submission_count ?? 0}/${form.max_participants}`}</dd>
                          </div>
                        ) : null}
                      </dl>
                    </div>
                    <div className="border-t border-line p-4">
                      <Button
                        className="w-full justify-center"
                        icon={<Send className="h-4 w-4 rtl:-scale-x-100" />}
                        disabled={full}
                        onClick={() => setSubmitFor(form.id)}
                      >
                        {full ? t("publicForms.full") : t("publicForms.register")}
                      </Button>
                    </div>
                  </Card>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {submitFor ? <SubmitModal formId={submitFor} onClose={() => setSubmitFor(null)} /> : null}
    </div>
  );
}

function SubmitModal({ formId, onClose }: { formId: string; onClose: () => void }) {
  const { t } = useI18n();
  const { toast } = useToast();
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    student_first_name: "",
    student_last_name: "",
    date_of_birth: "",
    age: "",
    parent_full_name: "",
    parent_contact: "",
    academic_level: ""
  });
  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  const submit = useMutation({
    mutationFn: () =>
      publicFormsApi.submit(formId, {
        student_first_name: form.student_first_name,
        student_last_name: form.student_last_name,
        date_of_birth: form.date_of_birth || null,
        age: form.age ? Number(form.age) : null,
        parent_full_name: form.parent_full_name,
        parent_contact: form.parent_contact,
        academic_level: form.academic_level
      }),
    onSuccess: () => {
      toast(t("publicForms.submitted"), "success");
      onClose();
    },
    onError: (err) => {
      if (err instanceof ApiError && (err.status === 409 || err.status === 410)) {
        setError(err.message);
      } else {
        setError(t("state.error.body"));
      }
    }
  });

  return (
    <Modal open onClose={onClose} title={t("publicForms.register")}>
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("form.studentFirstName")} htmlFor="pf-first">
            <Input id="pf-first" value={form.student_first_name} onChange={set("student_first_name")} />
          </Field>
          <Field label={t("form.studentLastName")} htmlFor="pf-last">
            <Input id="pf-last" value={form.student_last_name} onChange={set("student_last_name")} />
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("form.dateOfBirth")} htmlFor="pf-dob" optional>
            <Input id="pf-dob" type="date" value={form.date_of_birth} onChange={set("date_of_birth")} />
          </Field>
          <Field label={t("form.age")} htmlFor="pf-age" optional>
            <Input id="pf-age" type="number" min={3} max={100} value={form.age} onChange={set("age")} />
          </Field>
        </div>
        <Field label={t("form.parentFullName")} htmlFor="pf-parent">
          <Input id="pf-parent" value={form.parent_full_name} onChange={set("parent_full_name")} />
        </Field>
        <Field label={t("form.parentContact")} htmlFor="pf-contact">
          <Input id="pf-contact" value={form.parent_contact} onChange={set("parent_contact")} placeholder={t("publicForms.phonePlaceholder")} />
        </Field>
        <Field label={t("form.desiredLevel")} htmlFor="pf-level">
          <Input id="pf-level" value={form.academic_level} onChange={set("academic_level")} />
        </Field>
        {error ? <p role="alert" className="text-sm text-clay">{error}</p> : null}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={submit.isPending} onClick={() => submit.mutate()}>
            {t("publicForms.register")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
