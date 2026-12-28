import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GraduationCap, Link2, Pencil, Plus, School, Trash2, Users } from "lucide-react";
import { academicAdminApi, type AcademicStructure } from "../../api/endpoints";
import { PageHeader } from "./shared";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Field, Input, Select } from "../../components/ui/Input";
import { Modal } from "../../components/ui/Modal";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";

/** Admin academic structure management: teaching assignments, student
 * placement, parent-student links. All mutations run against the
 * admin-guarded /academic endpoints; the backend re-validates every FK. */
export function AcademicManagePage() {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const structure = useQuery({ queryKey: ["admin", "academic", "structure"], queryFn: academicAdminApi.structure, retry: 1 });
  const people = useQuery({ queryKey: ["admin", "academic", "people"], queryFn: academicAdminApi.people, retry: 1 });
  const assignments = useQuery({ queryKey: ["admin", "academic", "assignments"], queryFn: () => academicAdminApi.listAssignments(), retry: 1 });
  const parentLinks = useQuery({ queryKey: ["admin", "academic", "parent-links"], queryFn: academicAdminApi.listParentLinks, retry: 1 });
  const branches = useQuery({ queryKey: ["admin", "academic", "branches"], queryFn: () => academicAdminApi.listBranches(), retry: 1 });

  const [assignmentOpen, setAssignmentOpen] = useState(false);
  const [placementOpen, setPlacementOpen] = useState(false);
  const [linkOpen, setLinkOpen] = useState(false);
  const [classLevelId, setClassLevelId] = useState<string | null>(null);
  const [editingClass, setEditingClass] = useState<AcademicStructure["classes"][number] | null>(null);
  const [branchModal, setBranchModal] = useState<{ levelId: string; branch?: { id: string; name_en: string; name_ar: string; code: string | null } } | null>(null);
  const [branchNameEn, setBranchNameEn] = useState("");
  const [branchNameAr, setBranchNameAr] = useState("");
  const [branchCode, setBranchCode] = useState("");

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["admin", "academic"] });
    queryClient.invalidateQueries({ queryKey: ["teacher", "assignments"] });
    queryClient.invalidateQueries({ queryKey: ["section"] });
  };

  const createAssignment = useMutation({
    mutationFn: academicAdminApi.createAssignment,
    onSuccess: () => {
      invalidateAll();
      setAssignmentOpen(false);
      toast(t("academic.assignmentCreated"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });
  const deleteAssignment = useMutation({
    mutationFn: academicAdminApi.deleteAssignment,
    onSuccess: invalidateAll,
    onError: () => toast(t("state.error.body"), "error")
  });
  const placeStudent = useMutation({
    mutationFn: academicAdminApi.placeStudent,
    onSuccess: () => {
      invalidateAll();
      setPlacementOpen(false);
      toast(t("academic.placementCreated"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });
  const linkParent = useMutation({
    mutationFn: academicAdminApi.linkParent,
    onSuccess: () => {
      invalidateAll();
      setLinkOpen(false);
      toast(t("academic.parentLinkCreated"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });
  const unlinkParent = useMutation({
    mutationFn: (ids: { parentId: string; studentId: string }) => academicAdminApi.unlinkParent(ids.parentId, ids.studentId),
    onSuccess: invalidateAll,
    onError: () => toast(t("state.error.body"), "error")
  });
  const createClass = useMutation({
    mutationFn: academicAdminApi.createClass,
    onSuccess: () => {
      invalidateAll();
      setClassLevelId(null);
      toast(t("academic.classCreated"), "success");
    },
    onError: (error: unknown) => {
      const message = error instanceof Error && "status" in error && error.status === 409 ? t("academic.classDuplicate") : t("state.error.body");
      toast(message, "error");
    }
  });
  const updateClass = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: { name?: string; room?: string } }) =>
      academicAdminApi.updateClass(id, payload),
    onSuccess: () => {
      invalidateAll();
      setEditingClass(null);
      toast(t("academic.classUpdated"), "success");
    },
    onError: (error: unknown) => {
      const message = error instanceof Error && "status" in error && error.status === 409 ? t("academic.classDuplicate") : t("state.error.body");
      toast(message, "error");
    }
  });
  const deleteClass = useMutation({
    mutationFn: (id: string) => academicAdminApi.deleteClass(id),
    onSuccess: () => {
      invalidateAll();
      toast(t("academic.classDeleted"), "success");
    },
    onError: (error: unknown) => {
      const status = error instanceof Error && "status" in error ? (error.status as number) : 0;
      const message = [404, 409].includes(status) ? (error as Error).message : t("state.error.body");
      toast(message, "error");
    }
  });
  const saveBranch = useMutation({
    mutationFn: () => {
      if (!branchModal) return Promise.reject(new Error("no level"));
      const payload = {
        name_en: branchNameEn.trim(),
        name_ar: branchNameAr.trim(),
        code: branchCode.trim().toUpperCase() || null,
        level_id: branchModal.levelId
      };
      return branchModal.branch
        ? academicAdminApi.updateBranch(branchModal.branch.id, payload)
        : academicAdminApi.createBranch(payload);
    },
    onSuccess: () => {
      invalidateAll();
      setBranchModal(null);
      setBranchNameEn("");
      setBranchNameAr("");
      setBranchCode("");
      toast(t("academic.branchCreated"), "success");
    },
    onError: (error: unknown) => {
      const status = error instanceof Error && "status" in error ? (error.status as number) : 0;
      const message = status === 409 ? t("academic.classDuplicate") : t("state.error.body");
      toast(message, "error");
    }
  });
  const deactivateBranch = useMutation({
    mutationFn: (id: string) => academicAdminApi.updateBranch(id, { is_active: false }),
    onSuccess: () => {
      invalidateAll();
      toast(t("academic.branchCreated"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  const name = (s: { name_en: string; name_ar: string }) => (locale === "ar" ? s.name_ar : s.name_en);

  if (structure.isError || people.isError) {
    return <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void structure.refetch()} />;
  }

  const classLabel = (c: { name: string; level: { name_en: string; name_ar: string } | null; academic_year: { id: string; name: string } | null }) =>
    `${c.level ? `${name(c.level)} — ` : ""}${c.name}${c.academic_year ? ` (${c.academic_year.name})` : ""}`;

  const levels = structure.data?.levels ?? [];
  const classes = structure.data?.classes ?? [];
  const classesByLevel = new Map<string, typeof classes>();
  for (const klass of classes) {
    const list = classesByLevel.get(klass.level?.id ?? "") ?? [];
    list.push(klass);
    classesByLevel.set(klass.level?.id ?? "", list);
  }

  return (
    <>
      <PageHeader title={t("academic.title")} subtitle={t("academic.subtitle")} />

      <Card>
        <CardHeader title={t("academic.levelsClasses")} subtitle={t("academic.levelsClassesHint")} />
        <CardBody>
          {levels.length === 0 ? (
            <EmptyState icon={<School className="h-7 w-7" aria-hidden="true" />} title={t("state.empty.title")} body={t("state.empty.body")} />
          ) : (
            <ul className="divide-y divide-line/60">
              {levels.map((level) => {
                const levelClasses = classesByLevel.get(level.id) ?? [];
                return (
                  <li key={level.id} className="py-4 first:pt-0 last:pb-0">
                    <div className="flex items-center justify-between gap-3">
                      <p className="font-medium text-heading">{name(level)}</p>
                      <Button size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => setClassLevelId(level.id)}>
                        {t("academic.addClass")}
                      </Button>
                    </div>
                    {levelClasses.length === 0 ? (
                      <p className="mt-1 text-xs text-muted">{t("academic.noClassesYet")}</p>
                    ) : (
                      <ul className="mt-2 flex flex-wrap items-center gap-2">
                        {levelClasses.map((klass) => (
                          <li key={klass.id} className="flex items-center gap-1 rounded-md border border-line bg-surface py-1 pe-1 ps-3 text-sm text-heading">
                            <span>
                              {name(level)} — {klass.name}
                              {klass.branch ? <span className="text-muted"> · {name(klass.branch)}</span> : null}
                              {klass.room ? <span className="text-muted"> · {klass.room}</span> : null}
                            </span>
                            <Button
                              variant="outline"
                              size="sm"
                              icon={<Pencil className="h-3.5 w-3.5" />}
                              aria-label={t("common.edit")}
                              onClick={() => setEditingClass(klass)}
                            />
                            <Button
                              variant="danger"
                              size="sm"
                              icon={<Trash2 className="h-3.5 w-3.5" />}
                              aria-label={t("common.delete")}
                              onClick={() => deleteClass.mutate(klass.id)}
                            >
                              <span className="sr-only">{t("common.delete")}</span>
                            </Button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title={t("academic.branches")}
          subtitle={t("academic.levelsClassesHint")}
          action={
            <Button
              size="sm"
              icon={<Plus className="h-4 w-4" />}
              onClick={() => {
                const firstLevel = levels[0];
                if (!firstLevel) return;
                setBranchModal({ levelId: firstLevel.id });
              }}
              disabled={levels.length === 0}
            >
              {t("content.create")}
            </Button>
          }
        />
        <CardBody>
          {branches.isLoading ? (
            <p className="text-sm text-muted">{t("common.loading")}</p>
          ) : (branches.data ?? []).length === 0 ? (
            <EmptyState icon={<School className="h-7 w-7" aria-hidden="true" />} title={t("state.empty.title")} body={t("staff.branchesEmpty")} />
          ) : (
            <ul className="divide-y divide-line/60">
              {(branches.data ?? []).map((branch) => (
                <li key={branch.id} className="flex items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="font-medium text-heading">
                      {name(branch)}
                      {branch.code ? <span className="ms-1.5 rounded bg-line/50 px-1.5 py-0.5 text-[11px] font-semibold text-muted" dir="ltr">{branch.code}</span> : null}
                    </p>
                    <p className="text-xs text-muted">
                      {levels.find((l) => l.id === branch.level_id) ? name(levels.find((l) => l.id === branch.level_id)!) : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-1">
                    <Button
                      variant="outline"
                      size="sm"
                      icon={<Pencil className="h-3.5 w-3.5" />}
                      aria-label={t("common.edit")}
                      onClick={() => {
                        setBranchModal({ levelId: branch.level_id, branch });
                        setBranchNameEn(branch.name_en);
                        setBranchNameAr(branch.name_ar);
                        setBranchCode(branch.code ?? "");
                      }}
                    />
                    <Button
                      variant="danger"
                      size="sm"
                      icon={<Trash2 className="h-3.5 w-3.5" />}
                      aria-label={t("common.deactivate")}
                      onClick={() => deactivateBranch.mutate(branch.id)}
                    >
                      <span className="sr-only">{t("common.deactivate")}</span>
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader
            title={t("academic.assignments")}
            action={
              <Button size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => setAssignmentOpen(true)}>
                {t("content.create")}
              </Button>
            }
          />
          <CardBody>
            {assignments.isLoading ? (
              <p className="text-sm text-muted">{t("common.loading")}</p>
            ) : (assignments.data ?? []).length === 0 ? (
              <EmptyState icon={<School className="h-7 w-7" aria-hidden="true" />} title={t("state.empty.title")} body={t("academic.assignmentsEmpty")} />
            ) : (
              <ul className="divide-y divide-line/60">
                {(assignments.data ?? []).map((row) => (
                  <li key={row.id} className="flex items-center justify-between gap-3 py-3">
                    <div className="min-w-0">
                      <p className="font-medium text-heading">
                        {row.teacher.name} — {row.subject ? name(row.subject) : ""}
                      </p>
                      <p className="text-xs text-muted">{row.class ? classLabel(row.class) : ""}</p>
                    </div>
                    <Button variant="danger" size="sm" icon={<Trash2 className="h-4 w-4" />} aria-label={t("common.delete")} onClick={() => deleteAssignment.mutate(row.id)}>
                      {t("common.delete")}
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title={t("academic.placements")}
            action={
              <Button size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => setPlacementOpen(true)}>
                {t("content.create")}
              </Button>
            }
          />
          <CardBody>
            <p className="text-sm text-muted">{t("academic.placementsHint")}</p>
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title={t("academic.parentLinks")}
            action={
              <Button size="sm" icon={<Link2 className="h-4 w-4" />} onClick={() => setLinkOpen(true)}>
                {t("content.create")}
              </Button>
            }
          />
          <CardBody>
            {parentLinks.isLoading ? (
              <p className="text-sm text-muted">{t("common.loading")}</p>
            ) : (parentLinks.data ?? []).length === 0 ? (
              <EmptyState icon={<Users className="h-7 w-7" aria-hidden="true" />} title={t("state.empty.title")} body={t("academic.parentLinksEmpty")} />
            ) : (
              <ul className="divide-y divide-line/60">
                {(parentLinks.data ?? []).map((row) => (
                  <li key={`${row.parent_id}-${row.student_id}`} className="flex items-center justify-between gap-3 py-3">
                    <div className="min-w-0">
                      <p className="font-medium text-heading">{row.parent_name} → {row.student_name}</p>
                      {row.relationship ? <p className="text-xs text-muted">{row.relationship}</p> : null}
                    </div>
                    <Button
                      variant="danger"
                      size="sm"
                      icon={<Trash2 className="h-4 w-4" />}
                      aria-label={t("common.delete")}
                      onClick={() => unlinkParent.mutate({ parentId: row.parent_id, studentId: row.student_id })}
                    >
                      {t("common.delete")}
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      </div>

      {assignmentOpen ? (
        <AssignmentModal
          onClose={() => setAssignmentOpen(false)}
          classes={structure.data?.classes ?? []}
          teachers={people.data?.teachers ?? []}
          subjects={people.data?.subjects ?? []}
          busy={createAssignment.isPending}
          onSubmit={(payload) => createAssignment.mutate(payload)}
        />
      ) : null}

      {placementOpen ? (
        <PlacementModal
          onClose={() => setPlacementOpen(false)}
          classes={structure.data?.classes ?? []}
          students={people.data?.students ?? []}
          busy={placeStudent.isPending}
          onSubmit={(payload) => placeStudent.mutate(payload)}
        />
      ) : null}

      {linkOpen ? (
        <ParentLinkModal
          onClose={() => setLinkOpen(false)}
          parents={people.data?.parents ?? []}
          students={people.data?.students ?? []}
          busy={linkParent.isPending}
          onSubmit={(payload) => linkParent.mutate(payload)}
        />
      ) : null}

      {classLevelId ? (
        <ClassModal
          levelId={classLevelId}
          levelName={name(levels.find((l) => l.id === classLevelId) ?? { name_en: "", name_ar: "" })}
          suggestedName={levels.find((l) => l.id === classLevelId)?.next_class_name ?? undefined}
          branches={(branches.data ?? []).filter((b) => b.level_id === classLevelId)}
          requiresBranch={levels.find((l) => l.id === classLevelId)?.requires_branch ?? false}
          onClose={() => setClassLevelId(null)}
          busy={createClass.isPending}
          onSubmit={(payload) => createClass.mutate(payload)}
        />
      ) : null}

      {editingClass ? (
        <ClassModal
          key={editingClass.id}
          levelId={editingClass.level?.id ?? ""}
          levelName={name(editingClass.level ?? { name_en: "", name_ar: "" })}
          target={editingClass}
          branches={(branches.data ?? []).filter((b) => b.level_id === editingClass.level?.id)}
          requiresBranch={levels.find((l) => l.id === editingClass.level?.id)?.requires_branch ?? false}
          onClose={() => setEditingClass(null)}
          busy={updateClass.isPending}
          onSubmit={(payload) => updateClass.mutate({ id: editingClass.id, payload: { name: payload.name, room: payload.room } })}
        />
      ) : null}

      {branchModal ? (
        <BranchModal
          key={branchModal.branch?.id ?? "new"}
          levelName={name(levels.find((l) => l.id === branchModal.levelId) ?? { name_en: "", name_ar: "" })}
          branch={branchModal.branch}
          nameEn={branchNameEn}
          nameAr={branchNameAr}
          code={branchCode}
          onNameEn={setBranchNameEn}
          onNameAr={setBranchNameAr}
          onCode={setBranchCode}
          onClose={() => setBranchModal(null)}
          busy={saveBranch.isPending}
          onSubmit={() => saveBranch.mutate()}
        />
      ) : null}
    </>
  );
}

function BranchModal({
  levelName,
  branch,
  nameEn,
  nameAr,
  code,
  onNameEn,
  onNameAr,
  onCode,
  onClose,
  busy,
  onSubmit
}: {
  levelName: string;
  branch?: { id: string; name_en: string; name_ar: string; code: string | null };
  nameEn: string;
  nameAr: string;
  code: string;
  onNameEn: (value: string) => void;
  onNameAr: (value: string) => void;
  onCode: (value: string) => void;
  onClose: () => void;
  busy: boolean;
  onSubmit: () => void;
}) {
  const { t } = useI18n();
  return (
    <Modal open onClose={onClose} title={branch ? `${t("common.edit")} — ${levelName}` : `${t("academic.branch")} — ${levelName}`}>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
      >
        <Field label={t("form.fullName")} htmlFor="branch-name-en">
          <Input id="branch-name-en" value={nameEn} onChange={(e) => onNameEn(e.target.value)} dir="ltr" />
        </Field>
        <Field label={t("form.studentFullName")} htmlFor="branch-name-ar">
          <Input id="branch-name-ar" value={nameAr} onChange={(e) => onNameAr(e.target.value)} dir="rtl" />
        </Field>
        <Field label={t("column.code")} htmlFor="branch-code" optional>
          <Input id="branch-code" value={code} onChange={(e) => onCode(e.target.value)} dir="ltr" placeholder="SCI" />
        </Field>
        <Button type="submit" size="lg" loading={busy} className="w-full justify-center">
          {t("common.save")}
        </Button>
      </form>
    </Modal>
  );
}

function ClassModal({
  onClose,
  onSubmit,
  levelId,
  levelName,
  suggestedName,
  target,
  branches,
  requiresBranch,
  busy
}: {
  onClose: () => void;
  onSubmit: (payload: { name: string; level_id: string; room?: string; branch_id?: string }) => void;
  levelId: string;
  levelName: string;
  suggestedName?: string;
  /** Existing class being edited; null creates a new one. */
  target?: { id: string; name: string; room: string | null; branch: { id: string; name_en: string; name_ar: string; code: string | null } | null };
  branches: Array<{ id: string; name_en: string; name_ar: string; code: string | null }>;
  requiresBranch: boolean;
  busy: boolean;
}) {
  const { t, locale } = useI18n();
  const [name, setName] = useState(target?.name ?? suggestedName ?? "");
  const [room, setRoom] = useState(target?.room ?? "");
  const [branchId, setBranchId] = useState(target?.branch?.id ?? "");
  const branchName = (branch: { name_en: string; name_ar: string }) => (locale === "ar" ? branch.name_ar : branch.name_en);
  const targetBranchMissing = target?.branch && !branches.some((branch) => branch.id === target.branch!.id);

  return (
    <Modal open onClose={onClose} title={target ? `${t("common.edit")} — ${levelName}` : `${t("academic.addClass")} — ${levelName}`}>
      <div className="space-y-4">
        <Field label={t("academic.className")} htmlFor="cm-name" error={name.trim() ? undefined : t("form.required")}>
          <Input id="cm-name" value={name} onChange={(e) => setName(e.target.value)} placeholder={t("academic.classNamePlaceholder")} />
        </Field>
        {requiresBranch ? (
          <Field
            label={t("register.branch")}
            htmlFor="cm-branch"
            error={!target && !branchId ? t("form.required") : undefined}
            hint={target ? t("academic.branchLocked") : undefined}
          >
            <Select id="cm-branch" value={branchId} onChange={(e) => setBranchId(e.target.value)} disabled={Boolean(target)}>
              <option value="">{t("academic.selectBranch")}</option>
              {targetBranchMissing && target?.branch ? (
                <option value={target.branch.id}>{branchName(target.branch)}</option>
              ) : null}
              {branches.map((branch) => (
                <option key={branch.id} value={branch.id}>
                  {branchName(branch)}
                  {branch.code ? ` (${branch.code})` : ""}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        <Field label={t("column.room")} htmlFor="cm-room" optional>
          <Input id="cm-room" value={room} onChange={(e) => setRoom(e.target.value)} />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button
            loading={busy}
            disabled={!name.trim() || (requiresBranch && !branchId)}
            icon={<Plus className="h-4 w-4" />}
            onClick={() =>
              onSubmit({
                name: name.trim(),
                level_id: levelId,
                room: room.trim() || undefined,
                branch_id: requiresBranch ? branchId || undefined : undefined
              })
            }
          >
            {t("common.save")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function AssignmentModal({
  onClose,
  onSubmit,
  classes,
  teachers,
  subjects,
  busy
}: {
  onClose: () => void;
  onSubmit: (payload: { teacher_id: string; subject_id: string; class_id: string }) => void;
  classes: Array<{ id: string; name: string; room: string | null; level: { id: string; name_en: string; name_ar: string } | null; branch?: { id: string; name_en: string; name_ar: string; code: string | null } | null }>;
  teachers: Array<{ id: string; name: string; email: string }>;
  subjects: Array<{ id: string; name_en: string; name_ar: string }>;
  busy: boolean;
}) {
  const { t, locale } = useI18n();
  const [teacherId, setTeacherId] = useState("");
  const [subjectId, setSubjectId] = useState("");
  const [levelId, setLevelId] = useState("");
  const [branchId, setBranchId] = useState("");
  const [classId, setClassId] = useState("");
  const name = (s: { name_en: string; name_ar: string }) => (locale === "ar" ? s.name_ar : s.name_en);

  // Derive the configured levels and, per level, the available streams from the
  // real academic structure. A level uses streams only when its classes carry a
  // branch; otherwise the stream selector is skipped entirely.
  const levels = useMemo(() => {
    const map = new Map<string, { id: string; name_en: string; name_ar: string; classes: typeof classes }>();
    for (const c of classes) {
      if (!c.level) continue;
      const list = map.get(c.level.id) ?? { ...c.level, classes: [] as typeof classes };
      list.classes.push(c);
      map.set(c.level.id, list);
    }
    return [...map.values()];
  }, [classes]);

  const branchesForLevel = useMemo(() => {
    if (!levelId) return [];
    const set = new Map<string, { id: string; name_en: string; name_ar: string; code: string | null }>();
    for (const c of classes) {
      if (c.level?.id === levelId && c.branch) set.set(c.branch.id, c.branch);
    }
    return [...set.values()];
  }, [classes, levelId]);

  const usesStreams = branchesForLevel.length > 0;
  const classesForSelection = useMemo(
    () =>
      (levelId ? classes.filter((c) => c.level?.id === levelId) : classes).filter(
        (c) => !usesStreams || !branchId || c.branch?.id === branchId
      ),
    [classes, levelId, usesStreams, branchId]
  );

  function changeLevel(value: string) {
    setLevelId(value);
    setBranchId("");
    setClassId("");
  }
  function changeBranch(value: string) {
    setBranchId(value);
    setClassId("");
  }

  return (
    <Modal open onClose={onClose} title={t("academic.createAssignment")}>
      <div className="space-y-4">
        <Field label={t("item.teachers")} htmlFor="am-teacher">
          <Select id="am-teacher" value={teacherId} onChange={(e) => setTeacherId(e.target.value)}>
            <option value="">{t("form.required")}</option>
            {teachers.map((tch) => (
              <option key={tch.id} value={tch.id}>
                {tch.name} {tch.email ? `(${tch.email})` : ""}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("item.subjects")} htmlFor="am-subject">
          <Select id="am-subject" value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
            <option value="">{t("form.required")}</option>
            {subjects.map((s) => (
              <option key={s.id} value={s.id}>
                {name(s)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("column.level")} htmlFor="am-level">
          <Select id="am-level" value={levelId} onChange={(e) => changeLevel(e.target.value)}>
            <option value="">{t("staff.selectLevel")}</option>
            {levels.map((l) => (
              <option key={l.id} value={l.id}>
                {name(l)}
              </option>
            ))}
          </Select>
        </Field>
        {usesStreams ? (
          <Field label={t("register.branch")} htmlFor="am-branch">
            <Select id="am-branch" value={branchId} onChange={(e) => changeBranch(e.target.value)}>
              <option value="">{t("staff.selectClass")}</option>
              {branchesForLevel.map((b) => (
                <option key={b.id} value={b.id}>
                  {name(b)}
                  </option>
              ))}
            </Select>
          </Field>
        ) : null}
        <Field label={t("item.classes")} htmlFor="am-class">
          <Select id="am-class" value={classId} onChange={(e) => setClassId(e.target.value)} disabled={!levelId || (usesStreams && !branchId)}>
            <option value="">{levelId ? t("staff.selectClass") : t("staff.selectLevelFirst")}</option>
            {classesForSelection.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
                {c.room ? ` (${c.room})` : ""}
              </option>
            ))}
          </Select>
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button
            loading={busy}
            disabled={!teacherId || !subjectId || !classId}
            onClick={() => onSubmit({ teacher_id: teacherId, subject_id: subjectId, class_id: classId })}
          >
            {t("content.create")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function PlacementModal({
  onClose,
  onSubmit,
  classes,
  students,
  busy
}: {
  onClose: () => void;
  onSubmit: (payload: { student_id: string; class_id: string }) => void;
  classes: Array<{ id: string; name: string; level: { name_en: string; name_ar: string } | null }>;
  students: Array<{ id: string; name: string; student_number: string }>;
  busy: boolean;
}) {
  const { t, locale } = useI18n();
  const [studentId, setStudentId] = useState("");
  const [classId, setClassId] = useState("");
  const name = (s: { name_en: string; name_ar: string }) => (locale === "ar" ? s.name_ar : s.name_en);
  const classLabel = (c: { name: string; level: { name_en: string; name_ar: string } | null }) =>
    `${c.level ? `${name(c.level)} — ` : ""}${c.name}`;

  return (
    <Modal open onClose={onClose} title={t("academic.createPlacement")}>
      <div className="space-y-4">
        <Field label={t("item.students")} htmlFor="pm-student">
          <Select id="pm-student" value={studentId} onChange={(e) => setStudentId(e.target.value)}>
            <option value="">{t("form.required")}</option>
            {students.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.student_number})
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("item.classes")} htmlFor="pm-class">
          <Select id="pm-class" value={classId} onChange={(e) => setClassId(e.target.value)}>
            <option value="">{t("form.required")}</option>
            {classes.map((c) => (
              <option key={c.id} value={c.id}>
                {classLabel(c)}
              </option>
            ))}
          </Select>
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={busy} disabled={!studentId || !classId} icon={<GraduationCap className="h-4 w-4" />} onClick={() => onSubmit({ student_id: studentId, class_id: classId })}>
            {t("content.create")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function ParentLinkModal({
  onClose,
  onSubmit,
  parents,
  students,
  busy
}: {
  onClose: () => void;
  onSubmit: (payload: { parent_id: string; student_id: string }) => void;
  parents: Array<{ id: string; name: string; email: string }>;
  students: Array<{ id: string; name: string; student_number: string }>;
  busy: boolean;
}) {
  const { t } = useI18n();
  const [parentId, setParentId] = useState("");
  const [studentId, setStudentId] = useState("");

  return (
    <Modal open onClose={onClose} title={t("academic.createParentLink")}>
      <div className="space-y-4">
        <Field label={t("roles.PARENT")} htmlFor="pl-parent">
          <Select id="pl-parent" value={parentId} onChange={(e) => setParentId(e.target.value)}>
            <option value="">{t("form.required")}</option>
            {parents.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} {p.email ? `(${p.email})` : ""}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("item.students")} htmlFor="pl-student">
          <Select id="pl-student" value={studentId} onChange={(e) => setStudentId(e.target.value)}>
            <option value="">{t("form.required")}</option>
            {students.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.student_number})
              </option>
            ))}
          </Select>
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={busy} disabled={!parentId || !studentId} onClick={() => onSubmit({ parent_id: parentId, student_id: studentId })}>
            {t("content.create")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
