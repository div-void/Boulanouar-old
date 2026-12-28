import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useForm } from "react-hook-form";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Check, GraduationCap, Plus, RotateCcw, Trash2 } from "lucide-react";
import { ApiError } from "../../api/client";
import { authApi, academicPublicApi, type AcademicOptionBranch, type AcademicOptionLevel, type Subject } from "../../api/endpoints";
import { useAuth } from "../../contexts/AuthContext";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";
import { Button } from "../../components/ui/Button";
import { Field, Input, Select } from "../../components/ui/Input";
import { SelectionBanner } from "../../components/ui/SelectionBanner";
import { AuthShell, BackToHomeLink } from "./AuthShell";
import { OtpVerificationForm, otpErrorFromApiError, type OtpReason } from "./OtpVerificationForm";

const registerSchema = z
  .object({
    first_name: z.string().min(2, "form.nameMin"),
    last_name: z.string().min(2, "form.nameMin"),
    email: z.string().email("form.invalidEmail"),
    password: z.string().min(8, "form.passwordMin"),
    confirm: z.string().min(8, "form.passwordMin"),
    invitation_code: z.string().min(1, "auth.invitationRequired")
  })
  .refine((values) => values.password === values.confirm, {
    message: "auth.passwordMismatch",
    path: ["confirm"]
  });
type RegisterForm = z.infer<typeof registerSchema>;

interface ClassAssignment {
  class_id: string;
}

export function StaffRegisterPage() {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const { redeemInvitation, redeemInvitationVerify } = useAuth();
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Step 1 — subjects, step 2 — levels, step 2b — branches (for branch-based
  // levels), step 3 — classes. Nothing is preselected; every choice is
  // explicit.
  const [selectedSubjects, setSelectedSubjects] = useState<Set<string>>(new Set());
  const [selectedLevels, setSelectedLevels] = useState<Set<string>>(new Set());
  const [selectedBranches, setSelectedBranches] = useState<Set<string>>(new Set());
  const [assignments, setAssignments] = useState<ClassAssignment[]>([]);
  const [classPicker, setClassPicker] = useState<Record<string, string>>({});
  // OTP step state (phase 2 of staff onboarding).
  const [otp, setOtp] = useState<{ email: string; pending_token: string; password: string } | null>(null);
  const [otpError, setOtpError] = useState<{ message: string; reason?: OtpReason } | null>(null);

  const registerForm = useForm<RegisterForm>({ resolver: zodResolver(registerSchema) });

  const {
    data: subjects = [],
    isLoading: subjectsLoading,
    isError: subjectsError,
    refetch: refetchSubjects
  } = useQuery<Subject[]>({
    queryKey: ["public", "subjects"],
    queryFn: authApi.subjects,
    staleTime: 300_000,
    retry: 1
  });

  const {
    data: options,
    isLoading: optionsLoading,
    isError: optionsError,
    refetch: refetchOptions
  } = useQuery({
    queryKey: ["public", "academic-registration-options"],
    queryFn: academicPublicApi.registrationOptions,
    staleTime: 300_000,
    retry: 1
  });

  const subjectLabel = (s: Subject) => (locale === "ar" ? s.name_ar : s.name_en);
  const levelLabel = (l: AcademicOptionLevel) => (locale === "ar" ? l.name_ar : l.name_en);
  const branchLabel = (b: AcademicOptionBranch) => (locale === "ar" ? b.name_ar : b.name_en);

  const levels = useMemo(() => options?.levels ?? [], [options]);
  const branches = useMemo(() => options?.branches ?? [], [options]);
  const classesByLevel = useMemo(() => {
    const map = new Map<string, { id: string; name: string; room: string | null; branch_id: string | null }[]>();
    for (const klass of options?.classes ?? []) {
      const list = map.get(klass.level_id) ?? [];
      list.push(klass);
      map.set(klass.level_id, list);
    }
    return map;
  }, [options]);

  const assignedClassIds = useMemo(() => new Set(assignments.map((a) => a.class_id)), [assignments]);
  // A level's classes are filtered by the selected branches for that level
  // (only relevant for branch-based levels).
  const branchesForLevel = (levelId: string) => branches.filter((b) => b.level_id === levelId);
  const classesForLevel = (levelId: string) => {
    const level = levels.find((l) => l.id === levelId);
    const selectedForLevel = new Set(
      [...selectedBranches].filter((id) => branchesForLevel(levelId).some((b) => b.id === id))
    );
    return (classesByLevel.get(levelId) ?? []).filter((klass) => {
      if (assignedClassIds.has(klass.id)) return false;
      if (level?.requires_branch && selectedForLevel.size > 0) {
        return klass.branch_id !== null && selectedForLevel.has(klass.branch_id);
      }
      return true;
    });
  };
  const selectedLevelList = levels.filter((level) => selectedLevels.has(level.id));
  const selectedBranchNamesForLevel = (levelId: string) =>
    branchesForLevel(levelId)
      .filter((branch) => selectedBranches.has(branch.id))
      .map(branchLabel);

  function toggleSubject(id: string) {
    setSelectedSubjects((current) => {
      const next = new Set(current);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }

  function toggleLevel(id: string) {
    setSelectedLevels((current) => {
      const next = new Set(current);
      if (next.has(id)) {
        next.delete(id);
        // Drop assignments that belonged to the deselected level.
        setAssignments((rows) =>
          rows.filter((row) => options?.classes.find((c) => c.id === row.class_id)?.level_id !== id)
        );
      } else {
        next.add(id);
      }
      return next;
    });
  }

  function toggleBranch(id: string) {
    setSelectedBranches((current) => {
      const next = new Set(current);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }

  function addAssignment(levelId: string) {
    const classId = classPicker[levelId];
    if (!classId || assignedClassIds.has(classId)) return;
    setAssignments((current) => [...current, { class_id: classId }]);
    setClassPicker((current) => ({ ...current, [levelId]: "" }));
  }

  function removeAssignment(classId: string) {
    setAssignments((current) => current.filter((a) => a.class_id !== classId));
  }

  const formValid = registerForm.formState.isValid;
  const dataLoading = subjectsLoading || optionsLoading;

  async function onRegister(values: RegisterForm) {
    setBusy(true);
    setFormError(null);
    try {
      const result = await redeemInvitation({
        code: values.invitation_code.trim(),
        full_name: `${values.first_name.trim()} ${values.last_name.trim()}`,
        email: values.email,
        password: values.password,
        subject_ids: [...selectedSubjects],
        level_ids: [...selectedLevels],
        assignments: assignments.map((a) => ({ class_id: a.class_id })),
        branch_ids: [...selectedBranches]
      });
      if ("status" in result) {
        // Email OTP required: show the verification step. The invitation
        // stays protected until the code verifies.
        setOtp({ email: result.email, pending_token: result.pending_token, password: values.password });
        return;
      }
      toast(t("auth.registerSuccess"), "success");
    } catch (error) {
      if (error instanceof ApiError && [400, 401, 404, 409, 410, 422].includes(error.status)) {
        setFormError(error.message);
      } else {
        setFormError(t("state.error.body"));
      }
    } finally {
      setBusy(false);
    }
  }

  async function onVerifyOtp(code: string) {
    if (!otp) return;
    setBusy(true);
    setOtpError(null);
    try {
      await redeemInvitationVerify(otp.pending_token, code, otp.password);
      toast(t("auth.registerSuccess"), "success");
    } catch (error) {
      if (error instanceof ApiError) {
        setOtpError(otpErrorFromApiError((key) => t(key), error));
      } else {
        setOtpError({ message: t("state.error.body") });
      }
    } finally {
      setBusy(false);
    }
  }

  const steps = [
    { n: 1, label: t("staff.stepSubjects"), count: selectedSubjects.size },
    { n: 2, label: t("staff.stepLevels"), count: selectedLevels.size },
    { n: 3, label: t("staff.stepClasses"), count: assignments.length }
  ];

  if (otp) {
    return (
      <AuthShell>
        <BackToHomeLink />
        <OtpVerificationForm
          email={otp.email}
          actionLabel={t("otp.verifyAndCreate")}
          onSubmit={onVerifyOtp}
          onResend={() => {
            // Re-submit the invitation redemption to request a fresh code
            // (the backend enforces the 60s cooldown and the issuance limit).
            void registerForm.handleSubmit(onRegister)();
          }}
          busy={busy}
          error={otpError}
          ttlSeconds={300}
          resendCooldownSeconds={60}
        />
      </AuthShell>
    );
  }

  return (
    <AuthShell>
      <BackToHomeLink />

      <div className="mb-6 rounded-md bg-accent-soft px-4 py-3">
        <p className="text-sm font-medium text-accent">{t("auth.staffPortal")}</p>
        <p className="mt-1 text-xs text-muted">{t("auth.staffRegisterHint")}</p>
      </div>

      <h2 className="text-2xl font-semibold text-heading">{t("auth.staffRegisterTitle")}</h2>
      <p className="mt-1 text-sm text-muted">{t("auth.staffRegisterSub")}</p>

      <form onSubmit={registerForm.handleSubmit(onRegister)} className="mt-6 space-y-8" noValidate>
        {/* Teaching assignment — compact stepper over three ordered steps */}
        <section className="rounded-md border border-line p-4" aria-label={t("staff.assignmentTitle")}>
          <SelectionBanner
            icon={GraduationCap}
            title={t("staff.assignmentTitle")}
            hint={t("staff.assignmentHint")}
          />
          {/* Stepper progress: done steps get a check, the current step its number */}
          <div className="mt-4 flex justify-end">
            <ol className="flex flex-wrap items-center gap-1.5" aria-label={t("staff.stepperLabel")}>
              {steps.map((step, index) => {
                const done = step.count > 0;
                const active = index === 0 ? !done : steps[index - 1].count > 0 && !done;
                return (
                  <li key={step.n} className="flex items-center gap-1.5">
                    {index > 0 ? <span className="h-px w-4 bg-line sm:w-6" aria-hidden="true" /> : null}
                    <span
                      className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
                        done
                          ? "bg-accent-soft text-accent"
                          : active
                            ? "border border-accent text-accent"
                            : "text-muted"
                      }`}
                    >
                      <span
                        className={`flex h-[18px] w-[18px] items-center justify-center rounded-full text-[11px] font-bold ${
                          done ? "bg-accent text-white" : "bg-line/60 text-muted"
                        }`}
                        aria-hidden="true"
                      >
                        {done ? <Check className="h-3 w-3" /> : step.n}
                      </span>
                      {step.label}
                      {done ? <span className="font-semibold">{step.count}</span> : null}
                    </span>
                  </li>
                );
              })}
            </ol>
          </div>

          {/* Step 1 — subjects */}
          <div className="mt-5">
            <p className="text-sm font-medium text-heading">{t("staff.stepSubjects")}</p>
            <p className="mt-0.5 text-xs text-muted">{t("staff.stepSubjectsHint")}</p>
            {subjectsError ? (
              <div className="mt-3 flex items-center justify-between gap-3 rounded-md bg-clay/10 px-3 py-2.5">
                <p className="text-sm text-clay">{t("staff.loadError")}</p>
                <Button type="button" variant="outline" size="sm" icon={<RotateCcw className="h-4 w-4" />} onClick={() => void refetchSubjects()}>
                  {t("common.retry")}
                </Button>
              </div>
            ) : subjectsLoading ? (
              <p className="mt-3 text-sm text-muted">{t("common.loading")}</p>
            ) : subjects.length === 0 ? (
              <p className="mt-3 text-sm text-muted">{t("staff.subjectsEmpty")}</p>
            ) : (
              <ul className="mt-3 grid gap-2 sm:grid-cols-2">
                {subjects.map((subject) => {
                  const selected = selectedSubjects.has(subject.id);
                  return (
                    <li key={subject.id}>
                      <label
                        className={`flex min-h-[44px] cursor-pointer items-center gap-2.5 rounded-md border px-3 py-2.5 text-sm transition ${
                          selected
                            ? "border-accent bg-accent-soft font-medium text-heading"
                            : "border-line bg-surface text-heading hover:bg-accent-soft/50"
                        }`}
                      >
                        <input
                          type="checkbox"
                          className="sr-only"
                          checked={selected}
                          onChange={() => toggleSubject(subject.id)}
                        />
                        <span
                          className={`flex h-5 w-5 shrink-0 items-center justify-center rounded border transition ${
                            selected ? "border-accent bg-accent text-white" : "border-line bg-surface"
                          }`}
                          aria-hidden="true"
                        >
                          {selected ? <Check className="h-3.5 w-3.5" /> : null}
                        </span>
                        {subjectLabel(subject)}
                      </label>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          {/* Step 2 — education levels */}
          <div className="mt-6">
            <p className="text-sm font-medium text-heading">{t("staff.stepLevels")}</p>
            <p className="mt-0.5 text-xs text-muted">{t("staff.stepLevelsHint")}</p>
            {optionsError ? (
              <div className="mt-3 flex items-center justify-between gap-3 rounded-md bg-clay/10 px-3 py-2.5">
                <p className="text-sm text-clay">{t("staff.loadError")}</p>
                <Button type="button" variant="outline" size="sm" icon={<RotateCcw className="h-4 w-4" />} onClick={() => void refetchOptions()}>
                  {t("common.retry")}
                </Button>
              </div>
            ) : optionsLoading ? (
              <p className="mt-3 text-sm text-muted">{t("common.loading")}</p>
            ) : levels.length === 0 ? (
              <p className="mt-3 text-sm text-muted">{t("staff.levelsEmpty")}</p>
            ) : (
              <ul className="mt-3 grid gap-2 sm:grid-cols-2">
                {levels.map((level) => {
                  const selected = selectedLevels.has(level.id);
                  return (
                    <li key={level.id}>
                      <label
                        className={`flex min-h-[44px] cursor-pointer items-center gap-2.5 rounded-md border px-3 py-2.5 text-sm transition ${
                          selected
                            ? "border-accent bg-accent-soft font-medium text-heading"
                            : "border-line bg-surface text-heading hover:bg-accent-soft/50"
                        }`}
                      >
                        <input
                          type="checkbox"
                          className="sr-only"
                          checked={selected}
                          onChange={() => toggleLevel(level.id)}
                        />
                        <span
                          className={`flex h-5 w-5 shrink-0 items-center justify-center rounded border transition ${
                            selected ? "border-accent bg-accent text-white" : "border-line bg-surface"
                          }`}
                          aria-hidden="true"
                        >
                          {selected ? <Check className="h-3.5 w-3.5" /> : null}
                        </span>
                        <span className="min-w-0">
                          {levelLabel(level)}
                          {level.code ? (
                            <span className="ms-1.5 rounded bg-line/50 px-1.5 py-0.5 text-[11px] font-semibold text-muted" dir="ltr">
                              {level.code}
                            </span>
                          ) : null}
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          {/* Step 2b — academic branches (only for branch-based levels) */}
          {selectedLevelList.some((level) => level.requires_branch) ? (
            <div className="mt-6">
              <p className="text-sm font-medium text-heading">{t("staff.stepBranches")}</p>
              <p className="mt-0.5 text-xs text-muted">{t("staff.stepBranchesHint")}</p>
              {(() => {
                const branchLevels = selectedLevelList.filter((level) => level.requires_branch);
                const availableBranches = branchLevels.flatMap((level) => branchesForLevel(level.id));
                if (availableBranches.length === 0) {
                  return <p className="mt-3 text-sm text-muted">{t("staff.branchesEmpty")}</p>;
                }
                return (
                  <ul className="mt-3 grid gap-2 sm:grid-cols-2">
                    {availableBranches.map((branch) => {
                      const selected = selectedBranches.has(branch.id);
                      return (
                        <li key={branch.id}>
                          <label
                            className={`flex min-h-[44px] cursor-pointer items-center gap-2.5 rounded-md border px-3 py-2.5 text-sm transition ${
                              selected
                                ? "border-accent border-s-2 border-s-gold bg-accent-soft font-medium text-heading shadow-sm"
                                : "border-line bg-surface text-heading hover:bg-accent-soft/50"
                            }`}
                          >
                            <input
                              type="checkbox"
                              className="sr-only"
                              checked={selected}
                              onChange={() => toggleBranch(branch.id)}
                            />
                            <span
                              className={`flex h-5 w-5 shrink-0 items-center justify-center rounded border transition ${
                                selected ? "border-accent bg-accent text-white" : "border-line bg-surface"
                              }`}
                              aria-hidden="true"
                            >
                              {selected ? <Check className="h-3.5 w-3.5" /> : null}
                            </span>
                            <span className="min-w-0">
                              {branchLabel(branch)}
                              {branch.code ? (
                                <span className="ms-1.5 rounded bg-line/50 px-1.5 py-0.5 text-[11px] font-semibold text-muted" dir="ltr">
                                  {branch.code}
                                </span>
                              ) : null}
                            </span>
                          </label>
                        </li>
                      );
                    })}
                  </ul>
                );
              })()}
            </div>
          ) : null}

          {/* Step 3 — classes (only after a level is selected) */}
          <div className="mt-6">
            <p className="text-sm font-medium text-heading">{t("staff.stepClasses")}</p>
            <p className="mt-0.5 text-xs text-muted">{t("staff.stepClassesHint")}</p>

            {selectedLevelList.length === 0 ? (
              <p className="mt-3 rounded-md border border-dashed border-line px-3 py-2.5 text-sm text-muted">
                {t("staff.classesNeedLevel")}
              </p>
            ) : (
              <div className="mt-3 space-y-4">
                {selectedLevelList.map((level) => {
                  const available = classesForLevel(level.id);
                  const levelClasses = classesByLevel.get(level.id) ?? [];
                  return (
                    <div key={level.id} className="rounded-md border border-line bg-surface p-3">
                      <p className="flex flex-wrap items-center gap-1.5 text-sm font-medium text-heading">
                        {levelLabel(level)}
                        {level.code ? (
                          <span className="rounded bg-accent-soft px-1.5 py-0.5 text-[11px] font-semibold text-accent" dir="ltr">
                            {level.code}
                          </span>
                        ) : null}
                      </p>
                      {selectedBranchNamesForLevel(level.id).length > 0 ? (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          {selectedBranchNamesForLevel(level.id).map((name) => (
                            <span key={name} className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
                              {name}
                            </span>
                          ))}
                        </div>
                      ) : null}
                      {levelClasses.length === 0 ? (
                        <p className="mt-2 text-xs text-muted">{t("staff.levelNoClasses")}</p>
                      ) : available.length === 0 ? (
                        <p className="mt-2 text-xs text-muted">{t("staff.allClassesAdded")}</p>
                      ) : (
                        <div className="mt-2 grid gap-2 sm:grid-cols-[1.6fr_auto] sm:items-center">
                          <Select
                            aria-label={`${t("item.classes")} — ${levelLabel(level)}`}
                            value={classPicker[level.id] ?? ""}
                            onChange={(e) => setClassPicker((current) => ({ ...current, [level.id]: e.target.value }))}
                          >
                            <option value="">{t("staff.selectClass")}</option>
                            {available.map((klass) => (
                              <option key={klass.id} value={klass.id}>
                                {klass.name}
                                {klass.room ? ` (${klass.room})` : ""}
                              </option>
                            ))}
                          </Select>
                          <Button
                            type="button"
                            variant="outline"
                            icon={<Plus className="h-4 w-4" />}
                            disabled={!(classPicker[level.id] ?? "")}
                            onClick={() => addAssignment(level.id)}
                          >
                            {t("staff.addClass")}
                          </Button>
                        </div>
                      )}
                    </div>
                  );
                })}

                {assignments.length > 0 ? (
                  <ul className="space-y-2">
                    {assignments.map((assignment) => {
                      const klass = (options?.classes ?? []).find((c) => c.id === assignment.class_id);
                      const level = levels.find((l) => l.id === klass?.level_id);
                      return (
                        <li key={assignment.class_id} className="flex items-center justify-between gap-3 rounded-md border border-line bg-surface px-3 py-2.5 text-sm">
                          <span className="flex min-w-0 items-center gap-1.5 text-heading">
                            {level ? (
                              <span className="shrink-0 text-muted">
                                {levelLabel(level)}
                                {level.code ? ` (${level.code})` : ""}
                                {" — "}
                              </span>
                            ) : null}
                            <span className="truncate font-medium">{klass ? klass.name : assignment.class_id}</span>
                          </span>
                          <Button
                            type="button"
                            variant="danger"
                            size="sm"
                            icon={<Trash2 className="h-4 w-4" />}
                            aria-label={t("common.remove")}
                            onClick={() => removeAssignment(assignment.class_id)}
                          >
                            {t("common.remove")}
                          </Button>
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className="text-xs text-muted">{t("staff.assignmentsEmpty")}</p>
                )}
              </div>
            )}
          </div>
        </section>

        {/* Account details */}
        <section aria-label={t("staff.accountTitle")}>
          <h3 className="text-base font-semibold text-heading">{t("staff.accountTitle")}</h3>
          <p className="mt-1 text-xs text-muted">{t("staff.accountHint")}</p>
          <div className="mt-4 space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("staff.firstName")} htmlFor="staff-reg-first-name" error={t(registerForm.formState.errors.first_name?.message ?? "")}>
                <Input id="staff-reg-first-name" autoComplete="given-name" {...registerForm.register("first_name")} />
              </Field>
              <Field label={t("staff.lastName")} htmlFor="staff-reg-last-name" error={t(registerForm.formState.errors.last_name?.message ?? "")}>
                <Input id="staff-reg-last-name" autoComplete="family-name" {...registerForm.register("last_name")} />
              </Field>
            </div>
            <Field label={t("form.email")} htmlFor="staff-reg-email" error={t(registerForm.formState.errors.email?.message ?? "")}>
              <Input id="staff-reg-email" type="email" autoComplete="email" {...registerForm.register("email")} />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("form.password")} htmlFor="staff-reg-password" error={t(registerForm.formState.errors.password?.message ?? "")}>
                <Input id="staff-reg-password" type="password" autoComplete="new-password" {...registerForm.register("password")} />
              </Field>
              <Field label={t("auth.confirmPassword")} htmlFor="staff-reg-confirm" error={t(registerForm.formState.errors.confirm?.message ?? "")}>
                <Input id="staff-reg-confirm" type="password" autoComplete="new-password" {...registerForm.register("confirm")} />
              </Field>
            </div>
            <Field
              label={t("auth.invitationCode")}
              htmlFor="staff-reg-invitation-code"
              error={t(registerForm.formState.errors.invitation_code?.message ?? "")}
            >
              <Input
                id="staff-reg-invitation-code"
                autoComplete="off"
                placeholder={t("auth.invitationCodeHint")}
                {...registerForm.register("invitation_code")}
              />
            </Field>
          </div>
        </section>

        {formError ? (
          <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
            {formError}
          </p>
        ) : null}
        <p className="text-xs text-muted">{t("auth.termHint")}</p>
        <Button type="submit" size="lg" loading={busy} disabled={dataLoading || !formValid} className="w-full justify-center">
          {t("auth.tab.signUp")}
        </Button>
      </form>

      <div className="mt-8 border-t border-line pt-6 text-center">
        <Link to="/staff/login" className="focus-ring text-sm font-medium text-muted hover:text-heading">
          {t("auth.backToStaffLogin")}
        </Link>
      </div>
    </AuthShell>
  );
}
