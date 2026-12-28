import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FilePlus2, FileText, Trash2, Upload } from "lucide-react";
import { materialsApi, teacherApi, type MaterialType, type TeacherMaterial } from "../../api/endpoints";
import { resolveAssetUrl } from "../../api/client";
import { PageHeader } from "./shared";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Field, Input, Select, Textarea } from "../../components/ui/Input";
import { Modal } from "../../components/ui/Modal";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { StatusBadge } from "../../components/ui/Badge";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";

const MATERIAL_TYPES: MaterialType[] = ["homework", "assignment", "exam", "test", "revision", "material"];
const TERMS = ["term1", "term2", "term3"];

export function TeacherMaterialsPage() {
  const { t } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [uploadOpen, setUploadOpen] = useState(false);

  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["teacher", "materials"], queryFn: teacherApi.listMaterials, retry: 1 });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["teacher", "materials"] });

  const publish = useMutation({ mutationFn: teacherApi.publishMaterial, onSuccess: () => { invalidate(); toast(t("content.published"), "success"); }, onError: () => toast(t("state.error.body"), "error") });
  const unpublish = useMutation({ mutationFn: teacherApi.unpublishMaterial, onSuccess: () => { invalidate(); toast(t("content.unpublished"), "success"); }, onError: () => toast(t("state.error.body"), "error") });
  const remove = useMutation({
    mutationFn: teacherApi.removeMaterial,
    onSuccess: () => {
      invalidate();
      toast(t("content.deleted"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });
  const download = useMutation({
    mutationFn: (row: TeacherMaterial) => materialsApi.download(row.id, row.filename),
    onError: () => toast(t("state.error.body"), "error")
  });

  const rows: TeacherMaterial[] = data ?? [];

  return (
    <>
      <PageHeader
        title={t("teacher.materials.title")}
        subtitle={t("teacher.materials.subtitle")}
        action={
          <Button size="sm" icon={<Upload className="h-4 w-4" />} onClick={() => setUploadOpen(true)}>
            {t("teacher.materials.upload")}
          </Button>
        }
      />
      <Card>
        {isError ? (
          <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
        ) : isLoading ? (
          <div className="p-5 text-sm text-muted">{t("common.loading")}</div>
        ) : rows.length === 0 ? (
          <EmptyState icon={<FilePlus2 className="h-7 w-7" aria-hidden="true" />} title={t("teacher.materials.empty")} body={t("teacher.materials.emptyBody")} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
                  <th className="px-5 py-3 text-start font-medium">{t("column.title")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("teacher.materials.type")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("teacher.materials.term")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("teacher.materials.due")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("column.status")}</th>
                  <th className="px-5 py-3 text-end font-medium">{t("column.action")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60">
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td className="px-5 py-3">
                      <p className="font-medium text-heading">{row.title}</p>
                      {row.filename ? (
                        <button
                          type="button"
                          onClick={() => download.mutate(row)}
                          className="focus-ring mt-1 inline-flex items-center gap-1 text-xs text-accent hover:underline"
                        >
                          <Download className="h-3 w-3" aria-hidden="true" />
                          {t("common.download")}
                        </button>
                      ) : row.url ? (
                        <a href={resolveAssetUrl(row.url)} className="focus-ring text-xs text-accent hover:underline" target="_blank" rel="noreferrer">
                          {row.url}
                        </a>
                      ) : null}
                    </td>
                    <td className="px-5 py-3 text-muted">{t(`teacher.materials.type.${row.material_type}`)}</td>
                    <td className="px-5 py-3 text-muted">{row.term ? t(`teacher.materials.term.${row.term}`) : "—"}</td>
                    <td className="px-5 py-3 text-muted">{row.due_at ? row.due_at.slice(0, 10) : "—"}</td>
                    <td className="px-5 py-3">
                      <StatusBadge status={row.is_published ? t("status.published") : t("status.draft")} />
                    </td>
                    <td className="px-5 py-3">
                      <div className="flex flex-wrap justify-end gap-2">
                        {row.is_published ? (
                          <Button variant="outline" size="sm" onClick={() => unpublish.mutate(row.id)}>
                            {t("content.unpublish")}
                          </Button>
                        ) : (
                          <Button variant="outline" size="sm" onClick={() => publish.mutate(row.id)}>
                            {t("content.publish")}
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

      {uploadOpen ? <UploadMaterialModal onClose={() => setUploadOpen(false)} onUploaded={() => { invalidate(); setUploadOpen(false); }} /> : null}
    </>
  );
}

function UploadMaterialModal({ onClose, onUploaded }: { onClose: () => void; onUploaded: () => void }) {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const { data: subjects } = useQuery({ queryKey: ["teacher", "subjects"], queryFn: teacherApi.subjects, retry: 1 });
  const { data: assignments } = useQuery({ queryKey: ["teacher", "assignments"], queryFn: teacherApi.listAssignments, retry: 1 });
  const [form, setForm] = useState({
    title: "",
    description: "",
    material_type: "homework" as MaterialType,
    subject_id: "",
    target_class_id: "",
    term: "term1",
    due_at: "",
    is_public: false,
    is_published: false
  });
  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  const subjectLabel = (s: { name_en: string; name_ar: string }) => (locale === "ar" ? s.name_ar : s.name_en);
  const levelName = (l: { name_en: string; name_ar: string }) => (locale === "ar" ? l.name_ar : l.name_en);
  const eligibleClasses = (assignments ?? []).filter((a) => !form.subject_id || a.subject?.id === form.subject_id);

  async function submit() {
    if (!file) {
      setError(t("form.required"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await teacherApi.uploadMaterial(file, {
        title: form.title,
        material_type: form.material_type,
        description: form.description || undefined,
        subject_id: form.subject_id || undefined,
        term: form.term || undefined,
        due_at: form.due_at ? new Date(form.due_at).toISOString() : undefined,
        target_class_id: form.target_class_id || undefined,
        is_public: form.is_public,
        is_published: form.is_published
      });
      toast(t("teacher.materials.uploaded"), "success");
      onUploaded();
    } catch (err) {
      const message = err instanceof Error && "status" in err && err.status === 403 ? t("teacher.assessments.notAssigned") : t("state.error.body");
      setError(message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title={t("teacher.materials.upload")}>
      <div className="space-y-4">
        <Field label={t("content.file")} htmlFor="tm-file">
          <input
            id="tm-file"
            type="file"
            accept="application/pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.zip,image/jpeg,image/png"
            className="focus-ring w-full rounded-md border border-line bg-surface px-3 py-2 text-sm"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </Field>
        <Field label={t("column.title")} htmlFor="tm-title">
          <Input id="tm-title" value={form.title} onChange={set("title")} />
        </Field>
        <Field label={t("teacher.materials.type")} htmlFor="tm-type">
          <Select id="tm-type" value={form.material_type} onChange={set("material_type")}>
            {MATERIAL_TYPES.map((type) => (
              <option key={type} value={type}>
                {t(`teacher.materials.type.${type}`)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("teacher.forms.subject")} htmlFor="tm-subject">
          <Select id="tm-subject" value={form.subject_id} onChange={set("subject_id")}>
            <option value="">{t("teacher.forms.noSubject")}</option>
            {(subjects ?? []).map((subject) => (
              <option key={subject.id} value={subject.id}>
                {subjectLabel(subject)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("teacher.assessments.targetClass")} htmlFor="tm-class" hint={t("teacher.assessments.targetHint")}>
          <Select id="tm-class" value={form.target_class_id} onChange={set("target_class_id")}>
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
          <Field label={t("teacher.materials.term")} htmlFor="tm-term">
            <Select id="tm-term" value={form.term} onChange={set("term")}>
              {TERMS.map((term) => (
                <option key={term} value={term}>
                  {t(`teacher.materials.term.${term}`)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t("teacher.assessments.visibility")} htmlFor="tm-public">
            <Select id="tm-public" value={form.is_public ? "public" : "private"} onChange={(event) => setForm((c) => ({ ...c, is_public: event.target.value === "public" }))}>
              <option value="private">{t("teacher.assessments.visibilityPrivate")}</option>
              <option value="public">{t("teacher.assessments.visibilityPublic")}</option>
            </Select>
          </Field>
        </div>
        <Field label={t("teacher.materials.due")} htmlFor="tm-due">
          <Input id="tm-due" type="datetime-local" value={form.due_at} onChange={set("due_at")} />
        </Field>
        <Field label={t("column.description")} htmlFor="tm-description">
          <Textarea id="tm-description" value={form.description} onChange={set("description")} />
        </Field>
        {error ? <p role="alert" className="text-sm text-clay">{error}</p> : null}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={busy} icon={<FileText className="h-4 w-4" />} onClick={() => void submit()}>{t("teacher.materials.upload")}</Button>
        </div>
      </div>
    </Modal>
  );
}
