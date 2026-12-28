import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { GraduationCap } from "lucide-react";
import { useForm } from "react-hook-form";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { API_URL, ApiError } from "../../api/client";
import { academicPublicApi } from "../../api/endpoints";
import { useAuth } from "../../contexts/AuthContext";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";
import { Button } from "../../components/ui/Button";
import { Field, Input, Select } from "../../components/ui/Input";
import { SelectionBanner } from "../../components/ui/SelectionBanner";
import { AuthShell, BackToHomeLink } from "./AuthShell";
import { OtpVerificationForm, otpErrorFromApiError, type OtpReason } from "./OtpVerificationForm";

type RequestableRole = "STUDENT" | "PARENT" | "USER";

const registerSchema = z
  .object({
    full_name: z.string().min(2, "form.nameMin"),
    email: z.string().email("form.invalidEmail"),
    password: z.string().min(8, "form.passwordMin"),
    confirm: z.string().min(8, "form.passwordMin"),
    requested_role: z.enum(["STUDENT", "PARENT", "USER"])
  })
  .refine((values) => values.password === values.confirm, {
    message: "auth.passwordMismatch",
    path: ["confirm"]
  });
type RegisterForm = z.infer<typeof registerSchema>;

export function RegisterPage() {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const { register: registerAccount, verifyRegistration } = useAuth();
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [levelId, setLevelId] = useState("");
  const [branchId, setBranchId] = useState("");
  const [classId, setClassId] = useState("");
  // OTP step state: set when the backend validates the registration and
  // emails the code. The account is created only after verification.
  const [otp, setOtp] = useState<{ email: string; pending_token: string } | null>(null);
  const [otpError, setOtpError] = useState<{ message: string; reason?: OtpReason } | null>(null);

  const registerForm = useForm<RegisterForm>({ resolver: zodResolver(registerSchema) });

  const { data: options } = useQuery({
    queryKey: ["public", "academic-registration-options"],
    queryFn: academicPublicApi.registrationOptions,
    staleTime: 300_000,
    retry: 1
  });

  const levelLabel = (l: { name_en: string; name_ar: string }) => (locale === "ar" ? l.name_ar : l.name_en);
  const branchLabel = (b: { name_en: string; name_ar: string }) => (locale === "ar" ? b.name_ar : b.name_en);
  const classesForLevel = useMemo(
    () => (options?.classes ?? []).filter((c) => !levelId || c.level_id === levelId),
    [options, levelId]
  );
  const branchesForLevel = useMemo(
    () => (options?.branches ?? []).filter((b) => !levelId || b.level_id === levelId),
    [options, levelId]
  );
  const selectedLevel = (options?.levels ?? []).find((l) => l.id === levelId);
  const needsBranch = selectedLevel?.requires_branch === true;
  const classesForSelection = useMemo(
    () => classesForLevel.filter((klass) => !needsBranch || !branchId || klass.branch_id === branchId),
    [classesForLevel, needsBranch, branchId]
  );

  const isStudent = registerForm.watch("requested_role") === "STUDENT";

  useEffect(() => {
    if (!isStudent) {
      setLevelId("");
      setBranchId("");
      setClassId("");
    }
  }, [isStudent]);

  // Changing the level clears an incompatible class/branch selection.
  useEffect(() => {
    setClassId("");
    if (!needsBranch) setBranchId("");
  }, [levelId, needsBranch]);

  async function onRegister(values: RegisterForm) {
    setBusy(true);
    setFormError(null);
    try {
      const result = await registerAccount({
        full_name: values.full_name,
        email: values.email,
        password: values.password,
        requested_role: values.requested_role as RequestableRole,
        level_id: values.requested_role === "STUDENT" ? levelId : undefined,
        class_id: values.requested_role === "STUDENT" ? classId : undefined,
        branch_id: values.requested_role === "STUDENT" && needsBranch ? branchId : undefined
      });
      if ("status" in result) {
        // Email OTP required: show the verification step. No account yet.
        setOtp({ email: result.email, pending_token: result.pending_token });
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
      await verifyRegistration(otp.pending_token, code);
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

  if (otp) {
    return (
      <AuthShell>
        <BackToHomeLink />
        <OtpVerificationForm
          email={otp.email}
          actionLabel={t("otp.verifyAndCreate")}
          onSubmit={onVerifyOtp}
          onResend={() => {
            // Re-submit the registration to request a fresh code (the
            // backend enforces the 60s cooldown and the issuance limit).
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

  const classField =
    levelId && classesForLevel.length === 0 ? (
      <p className="rounded-md border border-dashed border-line px-3 py-2.5 text-sm text-muted">
        {t("register.levelNoClasses")}
      </p>
    ) : needsBranch && branchId && classesForSelection.length === 0 ? (
      <p className="rounded-md border border-dashed border-line px-3 py-2.5 text-sm text-muted">
        {t("register.branchNoClasses")}
      </p>
    ) : (
      <Field
        label={t("register.classGroup")}
        htmlFor="reg-class"
        hint={t("register.classHint")}
        error={classId ? undefined : t("form.required")}
      >
        <Select id="reg-class" value={classId} onChange={(e) => setClassId(e.target.value)} disabled={!levelId || (needsBranch && !branchId)}>
          <option value="">{levelId ? t("staff.selectClass") : t("staff.selectLevelFirst")}</option>
          {classesForSelection.map((klass) => (
            <option key={klass.id} value={klass.id}>
              {klass.name}
              {klass.room ? ` (${klass.room})` : ""}
            </option>
          ))}
        </Select>
      </Field>
    );

  return (
    <AuthShell>
      <BackToHomeLink />

      <h2 className="text-2xl font-semibold text-heading">{t("auth.signUpTitle")}</h2>
      <p className="mt-1 text-sm text-muted">{t("auth.signUpSub")}</p>

      <form onSubmit={registerForm.handleSubmit(onRegister)} className="mt-8 space-y-4" noValidate>
        <Field label={t("auth.fullName")} htmlFor="reg-name" error={t(registerForm.formState.errors.full_name?.message ?? "")}>
          <Input id="reg-name" autoComplete="name" {...registerForm.register("full_name")} />
        </Field>
        <Field label={t("form.email")} htmlFor="reg-email" error={t(registerForm.formState.errors.email?.message ?? "")}>
          <Input id="reg-email" type="email" autoComplete="email" {...registerForm.register("email")} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("form.password")} htmlFor="reg-password" error={t(registerForm.formState.errors.password?.message ?? "")}>
            <Input id="reg-password" type="password" autoComplete="new-password" {...registerForm.register("password")} />
          </Field>
          <Field label={t("auth.confirmPassword")} htmlFor="reg-confirm" error={t(registerForm.formState.errors.confirm?.message ?? "")}>
            <Input id="reg-confirm" type="password" autoComplete="new-password" {...registerForm.register("confirm")} />
          </Field>
        </div>
        <Field label={t("auth.accountType")} htmlFor="reg-role">
          <Select id="reg-role" defaultValue="USER" {...registerForm.register("requested_role")}>
            <option value="USER">{t("auth.accountType.user")}</option>
            <option value="STUDENT">{t("auth.accountType.student")}</option>
            <option value="PARENT">{t("auth.accountType.parent")}</option>
          </Select>
        </Field>

        {isStudent ? (
          <div className="space-y-4 rounded-md border border-line p-4">
            <SelectionBanner
              icon={GraduationCap}
              title={t("register.studentClassInfo")}
              hint={t("register.studentClassHint")}
            />
            <Field label={t("form.desiredLevel")} htmlFor="reg-level">
              <Select
                id="reg-level"
                value={levelId}
                onChange={(e) => {
                  setLevelId(e.target.value);
                }}
              >
                <option value="">{t("staff.selectLevel")}</option>
                {(options?.levels ?? []).map((level) => (
                  <option key={level.id} value={level.id}>
                    {levelLabel(level)}
                  </option>
                ))}
              </Select>
            </Field>
            {needsBranch ? (
              <div className="grid gap-4 sm:grid-cols-2">
                <Field
                  label={t("register.branch")}
                  htmlFor="reg-branch"
                  hint={t("register.branchHint")}
                  error={branchId ? undefined : t("form.required")}
                >
                  <Select id="reg-branch" value={branchId} onChange={(e) => setBranchId(e.target.value)} disabled={!levelId}>
                    <option value="">{levelId ? t("academic.selectBranch") : t("staff.selectLevelFirst")}</option>
                    {branchesForLevel.map((branch) => (
                      <option key={branch.id} value={branch.id}>
                        {branchLabel(branch)}
                      </option>
                    ))}
                  </Select>
                </Field>
                {classField}
              </div>
            ) : (
              classField
            )}
          </div>
        ) : null}

        {formError ? (
          <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
            {formError}
          </p>
        ) : null}
        <p className="text-xs text-muted">{t("auth.termHint")}</p>
        <Button type="submit" size="lg" loading={busy} className="w-full justify-center">
          {t("auth.tab.signUp")}
        </Button>

        {isStudent ? (
          <div className="space-y-3">
            <div className="flex items-center gap-4">
              <span className="h-px flex-1 bg-line" aria-hidden="true" />
              <span className="text-xs uppercase tracking-wide text-muted">{t("auth.socialTitle")}</span>
              <span className="h-px flex-1 bg-line" aria-hidden="true" />
            </div>
            <p className="text-xs text-muted">{t("auth.studentGoogleHint")}</p>
            <a
              className="focus-ring flex min-h-[44px] w-full items-center justify-center gap-2 rounded-md border border-line bg-surface px-3 py-2.5 text-sm font-medium text-heading hover:bg-accent-soft/50"
              href={`${API_URL}/auth/oauth/google/start?account_type=STUDENT`}
            >
              {t("auth.googleStudent")}
            </a>
          </div>
        ) : null}
      </form>

      <p className="mt-8 text-center text-sm text-muted">
        {t("auth.haveAccount")}{" "}
        <Link to="/login" className="focus-ring font-medium text-accent hover:underline">
          {t("auth.tab.signIn")}
        </Link>
      </p>

      <div className="mt-8 border-t border-line pt-6 text-center">
        <Link to="/staff/login" className="focus-ring text-sm font-medium text-muted hover:text-heading">
          {t("auth.staffPortalLink")}
        </Link>
      </div>
    </AuthShell>
  );
}
