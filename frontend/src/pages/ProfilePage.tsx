import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { authApi } from "../api/endpoints";
import { ApiError } from "../api/client";
import { useAuth } from "../contexts/AuthContext";
import { useI18n } from "../contexts/I18nContext";
import { useToast } from "../contexts/ToastContext";
import { PageHeader } from "./dashboards/shared";
import { Card, CardBody, CardHeader } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { Field, Input } from "../components/ui/Input";
import { Badge } from "../components/ui/Badge";
import { Avatar } from "../components/ui/Avatar";

const passwordSchema = z
  .object({
    current_password: z.string().min(1, "form.requiredCurrentPassword"),
    new_password: z.string().min(8, "form.passwordMin"),
    confirm: z.string().min(8, "form.passwordMin")
  })
  .refine((values) => values.new_password === values.confirm, {
    message: "auth.passwordMismatch",
    path: ["confirm"]
  });
type PasswordForm = z.infer<typeof passwordSchema>;

export function ProfilePage() {
  const { t } = useI18n();
  const { toast } = useToast();
  const { user, uiRole, updateUser } = useAuth();
  const [name, setName] = useState(user?.full_name ?? "");
  const [savingName, setSavingName] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const passwordForm = useForm<PasswordForm>({ resolver: zodResolver(passwordSchema) });

  if (!user) return null;

  async function saveName() {
    if (!name.trim() || name === user?.full_name) return;
    setSavingName(true);
    try {
      await updateUser({ full_name: name.trim() });
      toast(t("profile.updated"), "success");
    } catch {
      toast(t("state.error.body"), "error");
    } finally {
      setSavingName(false);
    }
  }

  async function onPasswordChange(values: PasswordForm) {
    setPasswordError(null);
    try {
      await authApi.changePassword(values.current_password, values.new_password);
      toast(t("settings.passwordChanged"), "success");
      passwordForm.reset();
    } catch (error) {
      if (error instanceof ApiError && error.status === 400) {
        setPasswordError(error.message);
      } else {
        setPasswordError(t("state.error.body"));
      }
    }
  }

  return (
    <>
      <PageHeader title={t("profile.title")} subtitle={t("profile.subtitle")} />

      <div className="grid gap-4 xl:grid-cols-[1fr_1.4fr]">
        <Card>
          <CardBody className="flex flex-col items-center text-center">
            <Avatar name={user.full_name} size="lg" />
            <h2 className="mt-4 text-lg font-semibold text-heading">{user.full_name}</h2>
            <p className="mt-1 text-sm text-muted">{user.email}</p>
            <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
              <Badge tone="info">{t(`roles.${uiRole}`)}</Badge>
              {user.institution ? <Badge>{user.institution}</Badge> : null}
            </div>

            <dl className="mt-6 w-full space-y-3 border-t border-line pt-5 text-start text-sm">
              <div className="flex items-center justify-between gap-3">
                <dt className="text-muted">{t("form.fullName")}</dt>
                <dd className="font-medium text-heading">{user.full_name}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-muted">{t("form.email")}</dt>
                <dd className="font-medium text-heading">{user.email}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-muted">{t("profile.role")}</dt>
                <dd className="font-medium text-heading">{t(`roles.${uiRole}`)}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-muted">{t("profile.institution")}</dt>
                <dd className="font-medium text-heading">{user.institution ?? t("institution.name")}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-muted">{t("column.action")}</dt>
                <dd className="font-mono text-xs text-muted">{String(user.id).slice(0, 8)}…</dd>
              </div>
            </dl>
          </CardBody>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader title={t("profile.editProfile")} />
            <CardBody>
              <form
                className="space-y-4"
                onSubmit={(event) => {
                  event.preventDefault();
                  void saveName();
                }}
              >
                <Field label={t("auth.fullName")} htmlFor="profile-name" hint={undefined}>
                  <Input id="profile-name" value={name} onChange={(event) => setName(event.target.value)} autoComplete="name" />
                </Field>
                <Field label={t("form.email")} htmlFor="profile-email" hint={t("profile.emailReadonly")}>
                  <Input id="profile-email" value={user.email} readOnly disabled />
                </Field>
                <Button type="submit" loading={savingName}>
                  {t("common.save")}
                </Button>
              </form>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title={t("settings.changePassword")} subtitle={t("settings.securityDesc")} />
            <CardBody>
              <form onSubmit={passwordForm.handleSubmit(onPasswordChange)} className="space-y-4" noValidate>
                <Field label={t("settings.currentPassword")} htmlFor="cur-password" error={t(passwordForm.formState.errors.current_password?.message ?? "")}>
                  <Input id="cur-password" type="password" autoComplete="current-password" {...passwordForm.register("current_password")} />
                </Field>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label={t("settings.newPassword")} htmlFor="new-password" error={t(passwordForm.formState.errors.new_password?.message ?? "")}>
                    <Input id="new-password" type="password" autoComplete="new-password" {...passwordForm.register("new_password")} />
                  </Field>
                  <Field
                    label={t("settings.confirmNewPassword")}
                    htmlFor="confirm-password"
                    error={t(passwordForm.formState.errors.confirm?.message ?? "")}
                  >
                    <Input id="confirm-password" type="password" autoComplete="new-password" {...passwordForm.register("confirm")} />
                  </Field>
                </div>
                {passwordError ? (
                  <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">
                    {passwordError}
                  </p>
                ) : null}
                <Button type="submit" loading={passwordForm.formState.isSubmitting}>
                  {t("settings.changePassword")}
                </Button>
              </form>
            </CardBody>
          </Card>
        </div>
      </div>
    </>
  );
}
