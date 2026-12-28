import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GraduationCap, School } from "lucide-react";
import { teacherApi } from "../../api/endpoints";
import { PageHeader } from "./shared";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Field, Select } from "../../components/ui/Input";
import { ErrorState } from "../../components/ui/States";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";

export function TeacherProfilePage() {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [selectedSubject, setSelectedSubject] = useState<string | null>(null);

  const profile = useQuery({ queryKey: ["teacher", "profile"], queryFn: teacherApi.profile, retry: 1 });
  const subjects = useQuery({ queryKey: ["teacher", "subjects"], queryFn: teacherApi.subjects, retry: 1 });
  const assignments = useQuery({ queryKey: ["teacher", "assignments"], queryFn: teacherApi.listAssignments, retry: 1 });

  // Derived: the working selection is the explicit choice, or the saved value.
  const savedSubjectId = profile.data?.specialization_subject?.id ?? "";
  const subjectId = selectedSubject ?? savedSubjectId;
  const setSubjectId = (value: string) => setSelectedSubject(value);

  const save = useMutation({
    mutationFn: () => teacherApi.setSpecialization(subjectId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["teacher", "profile"] });
      setSelectedSubject(null);
      toast(t("teacher.profile.saved"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  if (profile.isError) {
    return <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void profile.refetch()} />;
  }

  const name = (s: { name_en: string; name_ar: string }) => (locale === "ar" ? s.name_ar : s.name_en);

  return (
    <>
      <PageHeader title={t("teacher.profile.title")} subtitle={t("teacher.profile.subtitle")} />
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <div className="space-y-6 p-5">
            <div className="flex items-center gap-4">
              <span className="flex h-12 w-12 items-center justify-center rounded-full bg-accent-soft text-accent">
                <GraduationCap className="h-6 w-6" aria-hidden="true" />
              </span>
              <div>
                <p className="font-semibold text-heading">{profile.data?.full_name}</p>
                <p className="text-sm text-muted">{profile.data?.email}</p>
                {profile.data?.employee_number ? <p className="text-xs text-muted">{profile.data.employee_number}</p> : null}
              </div>
            </div>
            <Field label={t("teacher.profile.specialization")} htmlFor="tp-subject">
              <Select id="tp-subject" value={subjectId} onChange={(event) => setSubjectId(event.target.value)}>
                <option value="">{t("teacher.forms.noSubject")}</option>
                {(subjects.data ?? []).map((subject) => (
                  <option key={subject.id} value={subject.id}>
                    {name(subject)}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="flex justify-end">
              <Button loading={save.isPending} onClick={() => save.mutate()}>{t("common.save")}</Button>
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader title={t("teacher.assignments.title")} />
          <CardBody>
            <ul className="space-y-4">
              {(assignments.data ?? []).map((assignment) => (
                <li key={assignment.id} className="flex items-start gap-3">
                  <span className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent">
                    <School className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <p className="font-medium text-heading">
                      {assignment.subject ? name(assignment.subject) : ""}
                      {" — "}
                      {assignment.class.name}
                    </p>
                    <p className="mt-0.5 text-xs text-muted">
                      {assignment.level ? name(assignment.level) : ""}
                      {assignment.academic_year ? ` · ${assignment.academic_year.name}` : ""}
                    </p>
                  </div>
                </li>
              ))}
              {assignments.isLoading ? <li className="text-sm text-muted">{t("common.loading")}</li> : null}
              {assignments.data && assignments.data.length === 0 ? (
                <li className="text-sm text-muted">{t("teacher.assignments.empty")}</li>
              ) : null}
            </ul>
          </CardBody>
        </Card>
      </div>
    </>
  );
}
