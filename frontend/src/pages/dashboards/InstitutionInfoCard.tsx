import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Pencil } from "lucide-react";
import { publicApi, settingsApi, type SiteSettings } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Field, Input, Textarea } from "../../components/ui/Input";
import { Modal } from "../../components/ui/Modal";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";

/** Institution Information section: displays the saved identity and lets
 *  authorized administrators edit it. The backend stays authoritative —
 *  every save goes through PATCH /api/settings and the card re-reads the
 *  saved row. */
export function InstitutionInfoCard() {
  const { t } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [editOpen, setEditOpen] = useState(false);

  const { data: settings, isLoading } = useQuery({ queryKey: ["public", "settings"], queryFn: publicApi.settings, retry: 1 });

  const update = useMutation({
    mutationFn: settingsApi.update,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["public", "settings"] });
      queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
      setEditOpen(false);
      toast(t("institution.saved"), "success");
    },
    onError: (error: unknown) => {
      const message = error instanceof ApiError && [400, 401, 403, 404, 422].includes(error.status) ? error.message : t("state.error.body");
      toast(message, "error");
    }
  });

  return (
    <>
      <Card>
        <CardHeader
          title={t("institution.title")}
          subtitle={t("institution.subtitle")}
          action={
            <Button size="sm" variant="outline" icon={<Pencil className="h-4 w-4" />} onClick={() => setEditOpen(true)}>
              {t("common.edit")}
            </Button>
          }
        />
        <CardBody>
          {isLoading ? (
            <p className="text-sm text-muted">{t("common.loading")}</p>
          ) : (
            <dl className="space-y-3 text-sm">
              <div className="flex items-start justify-between gap-4">
                <dt className="text-muted">{t("institution.nameLabel")}</dt>
                <dd className="flex items-center gap-2 text-end font-medium text-heading">
                  <Building2 className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
                  {settings?.institution_name ?? t("institution.name")}
                </dd>
              </div>
              {settings?.tagline ? (
                <div className="flex items-start justify-between gap-4">
                  <dt className="text-muted">{t("institution.taglineLabel")}</dt>
                  <dd className="text-end text-heading">{settings.tagline}</dd>
                </div>
              ) : null}
              {settings?.contact_email ? (
                <div className="flex items-start justify-between gap-4">
                  <dt className="text-muted">{t("form.email")}</dt>
                  <dd className="text-end text-heading" dir="ltr">{settings.contact_email}</dd>
                </div>
              ) : null}
              {settings?.contact_phone ? (
                <div className="flex items-start justify-between gap-4">
                  <dt className="text-muted">{t("form.phone")}</dt>
                  <dd className="text-end text-heading" dir="ltr">{settings.contact_phone}</dd>
                </div>
              ) : null}
              {settings?.address ? (
                <div className="flex items-start justify-between gap-4">
                  <dt className="text-muted">{t("form.address")}</dt>
                  <dd className="text-end text-heading">{settings.address}</dd>
                </div>
              ) : null}
              {settings?.opening_hours ? (
                <div className="flex items-start justify-between gap-4">
                  <dt className="text-muted">{t("institution.openingHours")}</dt>
                  <dd className="text-end text-heading">{settings.opening_hours}</dd>
                </div>
              ) : null}
            </dl>
          )}
        </CardBody>
      </Card>

      {editOpen && settings ? (
        <InstitutionEditModal settings={settings} onClose={() => setEditOpen(false)} busy={update.isPending} onSave={(payload) => update.mutate(payload)} />
      ) : null}
    </>
  );
}

function InstitutionEditModal({
  settings,
  onClose,
  onSave,
  busy
}: {
  settings: SiteSettings;
  onClose: () => void;
  onSave: (payload: Partial<SiteSettings>) => void;
  busy: boolean;
}) {
  const { t } = useI18n();
  const [form, setForm] = useState({
    institution_name: settings.institution_name,
    tagline: settings.tagline,
    contact_email: settings.contact_email ?? "",
    contact_phone: settings.contact_phone ?? "",
    address: settings.address ?? "",
    opening_hours: settings.opening_hours ?? ""
  });
  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  return (
    <Modal open onClose={onClose} title={t("institution.editTitle")}>
      <div className="space-y-4">
        <Field label={t("institution.nameLabel")} htmlFor="ii-name" error={form.institution_name.trim() ? undefined : t("form.required")}>
          <Input id="ii-name" value={form.institution_name} onChange={set("institution_name")} />
        </Field>
        <Field label={t("institution.taglineLabel")} htmlFor="ii-tagline">
          <Input id="ii-tagline" value={form.tagline} onChange={set("tagline")} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("form.email")} htmlFor="ii-email">
            <Input id="ii-email" type="email" value={form.contact_email} onChange={set("contact_email")} dir="ltr" />
          </Field>
          <Field label={t("form.phone")} htmlFor="ii-phone">
            <Input id="ii-phone" value={form.contact_phone} onChange={set("contact_phone")} dir="ltr" />
          </Field>
        </div>
        <Field label={t("form.address")} htmlFor="ii-address">
          <Textarea id="ii-address" rows={2} value={form.address} onChange={set("address")} />
        </Field>
        <Field label={t("institution.openingHours")} htmlFor="ii-hours">
          <Input id="ii-hours" value={form.opening_hours} onChange={set("opening_hours")} />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={busy} disabled={!form.institution_name.trim()} onClick={() => onSave({ ...form })}>
            {t("common.save")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
