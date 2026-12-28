import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError } from "../api/client";
import { certificateApi, type CertificateRequest } from "../api/endpoints";
import { useAuth } from "../contexts/AuthContext";
import { useI18n } from "../contexts/I18nContext";
import { useToast } from "../contexts/ToastContext";
import { Button } from "../components/ui/Button";
import { Card, CardBody, CardHeader } from "../components/ui/Card";
import { Field, Input } from "../components/ui/Input";
import { EmptyState, ErrorState } from "../components/ui/States";

const schema = z.object({
  full_name: z.string().min(2, "form.nameMin").max(180),
  phone: z.string().min(6, "form.phone").max(40),
  place_of_birth: z.string().min(2, "form.required").max(180),
  date_of_birth: z.string().min(10, "form.dateOfBirth").max(10),
  student_reference: z.string().max(80).optional()
});
type FormValues = z.infer<typeof schema>;

export function CertificateRequestPage() {
  const { t } = useI18n();
  const { toast } = useToast();
  const { user } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mine, setMine] = useState<CertificateRequest[]>([]);
  const [loadingMine, setLoadingMine] = useState(true);

  const { register, handleSubmit, reset, getValues, formState: { errors } } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { full_name: user?.full_name ?? "" }
  });

  // Prefill trusted profile fields once the authenticated user has loaded
  // (auth boot is async, so the first render may predate the user record).
  useEffect(() => {
    if (user?.full_name) {
      reset({ ...getValues(), full_name: user.full_name });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.full_name]);

  useEffect(() => {
    certificateApi
      .mine()
      .then(setMine)
      .catch(() => setError(t("state.error.body")))
      .finally(() => setLoadingMine(false));
  }, [t]);

  async function onSubmit(values: FormValues) {
    setBusy(true);
    setError(null);
    try {
      await certificateApi.submit({ ...values, date_of_birth: values.date_of_birth });
      toast(t("certificate.submitted"), "success");
      reset({ ...values, full_name: user?.full_name ?? values.full_name });
      const updated = await certificateApi.mine();
      setMine(updated);
    } catch (error) {
      setError(error instanceof ApiError ? error.message : t("state.error.body"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <Card>
        <CardHeader title={t("certificate.title")} />
        <CardBody>
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
            <Field label={t("form.fullName")} htmlFor="cert-name" error={t(errors.full_name?.message ?? "")}>
              <Input id="cert-name" autoComplete="name" {...register("full_name")} />
            </Field>
            <Field label={t("form.phone")} htmlFor="cert-phone" error={t(errors.phone?.message ?? "")}>
              <Input id="cert-phone" type="tel" autoComplete="tel" {...register("phone")} />
            </Field>
            <Field label={t("form.placeOfBirth")} htmlFor="cert-pob" error={t(errors.place_of_birth?.message ?? "")}>
              <Input id="cert-pob" {...register("place_of_birth")} />
            </Field>
            <Field label={t("form.dateOfBirth")} htmlFor="cert-dob" error={t(errors.date_of_birth?.message ?? "")}>
              <Input id="cert-dob" type="date" {...register("date_of_birth")} />
            </Field>
            <Field label={t("form.studentReference")} htmlFor="cert-ref" optional error={t(errors.student_reference?.message ?? "")}>
              <Input id="cert-ref" {...register("student_reference")} />
            </Field>
            {error ? (
              <p role="alert" className="rounded-md bg-clay/10 px-3 py-2 text-sm text-clay">{error}</p>
            ) : null}
            <Button type="submit" size="lg" loading={busy} className="w-full justify-center">
              {t("certificate.submit")}
            </Button>
          </form>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={t("certificate.myRequests")} />
        <CardBody>
          {loadingMine ? (
            <p className="text-sm text-muted">{t("common.loading")}</p>
          ) : error ? (
            <ErrorState title={t("state.error.title")} body={error} />
          ) : mine.length === 0 ? (
            <EmptyState title={t("state.empty.title")} body={t("certificate.empty")} />
          ) : (
            <ul className="space-y-3">
              {mine.map((req) => (
                <li key={req.id} className="rounded-md border border-line bg-surface px-3 py-2.5 text-sm">
                  <div className="flex items-center justify-between gap-3">
                    <span className="font-medium text-heading">{req.full_name}</span>
                    <StatusBadge status={req.status} t={t} />
                  </div>
                  <p className="mt-1 text-xs text-muted">
                    {t("certificate.submittedLabel")}: {req.created_at}
                    {req.reviewed_at ? ` · ${t("certificate.reviewedLabel")}: ${req.reviewed_at}` : ""}
                  </p>
                  {req.reason ? <p className="mt-1 text-xs text-muted">{req.reason}</p> : null}
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

function StatusBadge({ status, t }: { status: string; t: (key: string) => string }) {
  const key = `status.${status}`;
  const label = t(key);
  const isBad = status === "rejected" || status === "suspended";
  const isGood = status === "approved" || status === "active" || status === "published" || status === "ok";
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-xs font-medium ${
        isBad ? "bg-clay/10 text-clay" : isGood ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400" : "bg-accent-soft text-accent"
      }`}
    >
      {label}
    </span>
  );
}
