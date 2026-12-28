import { useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { GraduationCap } from "lucide-react";
import { useForm } from "react-hook-form";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError } from "../../api/client";
import { academicPublicApi, studentOnboardingApi } from "../../api/endpoints";
import { useAuth } from "../../contexts/AuthContext";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";
import { Button } from "../../components/ui/Button";
import { Field, Input, Select } from "../../components/ui/Input";
import { SelectionBanner } from "../../components/ui/SelectionBanner";
import { AuthShell, BackToHomeLink } from "./AuthShell";
import { OtpVerificationForm, otpErrorFromApiError, type OtpReason } from "./OtpVerificationForm";

/**
 * Secure onboarding step for social-login student accounts.
 *
 * The browser arrives here with a short-lived signed onboarding handle in the
 * URL fragment (never sent to any server). This page is NOT an authenticated
 * session: it collects the required academic information and verifies the
 * email with an OTP; only then is the student account activated by the
 * backend.
 */

const completeSchema = z.object({
  first_name: z.string().min(2, "form.studentFirstName"),
  last_name: z.string().min(2, "form.studentLastName"),
  level_id: z.string().min(1, "form.required"),
  branch_id: z.string().optional(),
  class_id: z.string().min(1, "form.required")
});
type CompleteForm = z.infer<typeof completeSchema>;

export function StudentOnboardingPage() {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const { completeStudentOnboarding } = useAuth();
  const location = useLocation();
  const [onboardingToken, setOnboardingToken] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [step, setStep] = useState<"collect" | "verify">("collect");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [otpError, setOtpError] = useState<{ message: string; reason?: OtpReason } | null>(null);

  // The handle lives in the fragment: extract it once on arrival.
  useEffect(() => {
    const params = new URLSearchParams(location.hash.replace(/^#/, ""));
    const token = params.get("onboarding");
    if (token) {
      setOnboardingToken(token);
    }
  }, [location.hash]);

  const completeForm = useForm<CompleteForm>({ resolver: zodResolver(completeSchema) });

  const { data: options } = useQuery({
    queryKey: ["public", "academic-registration-options"],
    queryFn: academicPublicApi.registrationOptions,
    staleTime: 300_000,
    retry: 1
  });

  const levels = useMemo(() => options?.levels ?? [], [options]);
  const levelLabel = (l: { name_en: string; name_ar: string }) => (locale === "ar" ? l.name_ar : l.name_en);
  const branchLabel = (b: { name_en: string; name_ar: string }) => (locale === "ar" ? b.name_ar : b.name_en);
  const selectedLevelId = completeForm.watch("level_id");
  const selectedBranchId = completeForm.watch("branch_id");
  const selectedLevel = levels.find((l) => l.id === selectedLevelId);
  const branchesForLevel = useMemo(
    () => (options?.branches ?? []).filter((b) => !selectedLevelId || b.level_id === selectedLevelId),
    [options, selectedLevelId]
  );
  const needsBranch = selectedLevel?.requires_branch === true;
  const classesForSelection = useMemo(
    () =>
      (options?.classes ?? []).filter((klass) => {
        if (klass.level_id !== selectedLevelId) return false;
        if (needsBranch && selectedBranchId) return klass.branch_id === selectedBranchId;
        return true;
      }),
    [options, selectedLevelId, needsBranch, selectedBranchId]
  );

  async function onSendCode() {
    if (!onboardingToken) return;
    setBusy(true);
    setFormError(null);
    try {
      const result = await studentOnboardingApi.sendCode(onboardingToken);
      setEmail(result.email ?? "");
      setStep("verify");
    } catch (error) {
      if (error instanceof ApiError) {
        setFormError(error.message);
      } else {
        setFormError(t("state.error.body"));
      }
    } finally {
      setBusy(false);
    }
  }

  async function onVerifyOtp(code: string) {
    const values = completeForm.getValues();
    if (!onboardingToken) return;
    setBusy(true);
    setOtpError(null);
    setFormError(null);
    try {
      await completeStudentOnboarding({
        onboarding_token: onboardingToken,
        code,
        first_name: values.first_name,
        last_name: values.last_name,
        level_id: values.level_id,
        branch_id: values.branch_id || null,
        class_id: values.class_id
      });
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

  if (!onboardingToken) {
    return (
      <AuthShell>
        <BackToHomeLink />
        <h2 className="text-2xl font-semibold text-heading">{t("auth.studentOnboardingTitle")}</h2>
        <p className="mt-1 text-sm text-muted">{t("auth.studentOnboardingExpired")}</p>
        <div className="mt-8 border-t border-line pt-6 text-center">
          <Link to="/login" className="focus-ring text-sm font-medium text-muted hover:text-heading">
            {t("auth.backToSignIn")}
          </Link>
        </div>
      </AuthShell>
    );
  }

  if (step === "verify") {
    return (
      <AuthShell>
        <BackToHomeLink />
        <OtpVerificationForm
          email={email}
          actionLabel={t("otp.verifyAndCreate")}
          onSubmit={onVerifyOtp}
          onResend={() => void onSendCode()}
          busy={busy}
          error={otpError}
          ttlSeconds={300}
          resendCooldownSeconds={60}
        />
      </AuthShell>
    );
  }

  const classField =
    selectedLevelId && classesForSelection.length === 0 ? (
      <p className="rounded-md border border-dashed border-line px-3 py-2.5 text-sm text-muted">
        {needsBranch && selectedBranchId ? t("register.branchNoClasses") : t("register.levelNoClasses")}
      </p>
    ) : (
      <Field
        label={t("register.classGroup")}
        htmlFor="ob-class"
        hint={t("register.classHint")}
        error={t(completeForm.formState.errors.class_id?.message ?? "")}
      >
        <Select id="ob-class" {...completeForm.register("class_id")} disabled={!selectedLevelId || (needsBranch && !selectedBranchId)}>
          <option value="">{selectedLevelId ? t("staff.selectClass") : t("staff.selectLevelFirst")}</option>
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

      <h2 className="text-2xl font-semibold text-heading">{t("auth.studentOnboardingTitle")}</h2>
      <p className="mt-1 text-sm text-muted">{t("auth.studentOnboardingSub")}</p>

      <form
        onSubmit={completeForm.handleSubmit(onSendCode)}
        className="mt-8 space-y-4"
        noValidate
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("staff.firstName")} htmlFor="ob-first-name" error={t(completeForm.formState.errors.first_name?.message ?? "")}>
            <Input id="ob-first-name" autoComplete="given-name" {...completeForm.register("first_name")} />
          </Field>
          <Field label={t("staff.lastName")} htmlFor="ob-last-name" error={t(completeForm.formState.errors.last_name?.message ?? "")}>
            <Input id="ob-last-name" autoComplete="family-name" {...completeForm.register("last_name")} />
          </Field>
        </div>
        <div className="space-y-4 rounded-md border border-line p-4">
          <SelectionBanner
            icon={GraduationCap}
            title={t("register.studentClassInfo")}
            hint={t("register.studentClassHint")}
          />
          <Field label={t("form.desiredLevel")} htmlFor="ob-level" error={t(completeForm.formState.errors.level_id?.message ?? "")}>
            <Select
              id="ob-level"
              {...completeForm.register("level_id")}
              onChange={(e) => {
                completeForm.setValue("level_id", e.target.value);
                completeForm.setValue("branch_id", "");
                completeForm.setValue("class_id", "");
              }}
            >
              <option value="">{t("staff.selectLevel")}</option>
              {levels.map((level) => (
                <option key={level.id} value={level.id}>
                  {levelLabel(level)}
                </option>
              ))}
            </Select>
          </Field>
          {needsBranch ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("register.branch")} htmlFor="ob-branch" hint={t("register.branchHint")}>
                <Select
                  id="ob-branch"
                  {...completeForm.register("branch_id")}
                  onChange={(e) => {
                    completeForm.setValue("branch_id", e.target.value);
                    completeForm.setValue("class_id", "");
                  }}
                >
                  <option value="">{t("academic.selectBranch")}</option>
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

        {formError ? (
          <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
            {formError}
          </p>
        ) : null}
        <Button type="submit" size="lg" loading={busy} className="w-full justify-center">
          {t("auth.studentOnboardingContinue")}
        </Button>
      </form>
    </AuthShell>
  );
}
