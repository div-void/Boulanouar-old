import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, Plus, Ban } from "lucide-react";
import { invitationApi, type InvitationCreateResult } from "../../api/endpoints";
import { PageHeader } from "./shared";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Field, Input, Select } from "../../components/ui/Input";
import { Modal } from "../../components/ui/Modal";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { StatusBadge } from "../../components/ui/Badge";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";

export function InvitationsPage() {
  const { t } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [createdCode, setCreatedCode] = useState<InvitationCreateResult | null>(null);

  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["invitations"], queryFn: invitationApi.list, retry: 1 });

  const revoke = useMutation({
    mutationFn: (id: string) => invitationApi.revoke(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["invitations"] });
      toast(t("content.revoked"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  async function copyCode(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      toast(t("invitations.copied"), "success");
    } catch {
      toast(t("state.error.body"), "error");
    }
  }

  return (
    <>
      <PageHeader
        title={t("item.invitations")}
        subtitle={t("invitations.subtitle")}
        action={
          <Button size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => { setCreatedCode(null); setCreateOpen(true); }}>
            {t("content.create")}
          </Button>
        }
      />

      <Card>
        {isError ? (
          <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
        ) : isLoading ? (
          <div className="p-5 text-sm text-muted">{t("common.loading")}</div>
        ) : !data || data.length === 0 ? (
          <EmptyState icon={<KeyRound className="h-7 w-7" aria-hidden="true" />} title={t("invitations.empty")} body={t("invitations.emptyBody")} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
                  <th className="px-5 py-3 text-start font-medium">{t("invitations.code")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("profile.role")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("column.status")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("invitations.expires")}</th>
                  <th className="px-5 py-3 text-start font-medium">{t("invitations.usedBy")}</th>
                  <th className="px-5 py-3 text-end font-medium">{t("column.action")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60">
                {data.map((row) => (
                  <tr key={row.id}>
                    <td className="px-5 py-3 font-mono text-xs text-heading">{row.display_prefix}…</td>
                    <td className="px-5 py-3 text-muted">{row.authorized_role === "ADMIN" ? t("roles.MANAGER") : t("roles.TEACHER")}</td>
                    <td className="px-5 py-3"><StatusBadge status={t(`status.${row.status}`)} /></td>
                    <td className="px-5 py-3 text-muted">{row.expires_at.slice(0, 10)}</td>
                    <td className="px-5 py-3 text-muted">{row.used_by_email ?? "—"}</td>
                    <td className="px-5 py-3 text-end">
                      {row.status === "active" ? (
                        <Button variant="outline" size="sm" icon={<Ban className="h-4 w-4" />} onClick={() => revoke.mutate(row.id)}>
                          {t("invitations.revoke")}
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {createOpen ? (
        <CreateInvitationModal
          onClose={() => setCreateOpen(false)}
          onCreated={(result) => {
            setCreatedCode(result);
            queryClient.invalidateQueries({ queryKey: ["invitations"] });
          }}
        />
      ) : null}

      {createdCode ? (
        <Modal open onClose={() => setCreatedCode(null)} title={t("invitations.createdTitle")}>
          <div className="space-y-4">
            <p className="text-sm text-muted">{t("invitations.createdBody")}</p>
            <div className="flex items-center gap-2 rounded-md border border-line bg-surface p-3">
              <code className="min-w-0 flex-1 truncate font-mono text-sm text-heading">{createdCode.code}</code>
              <Button size="sm" variant="outline" icon={<Copy className="h-4 w-4" />} onClick={() => void copyCode(createdCode.code)}>
                {t("invitations.copy")}
              </Button>
            </div>
            <p className="text-xs text-muted">{t("invitations.onceWarning")}</p>
            <div className="flex justify-end">
              <Button onClick={() => setCreatedCode(null)}>{t("common.close")}</Button>
            </div>
          </div>
        </Modal>
      ) : null}
    </>
  );
}

function CreateInvitationModal({ onClose, onCreated }: { onClose: () => void; onCreated: (result: InvitationCreateResult) => void }) {
  const { t } = useI18n();
  const { toast } = useToast();
  const [role, setRole] = useState("TEACHER");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      const result = await invitationApi.create({ role, note: note || undefined });
      onCreated(result);
      toast(t("invitations.created"), "success");
      onClose();
    } catch {
      setError(t("state.error.body"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title={t("invitations.createTitle")}>
      <div className="space-y-4">
        <Field label={t("profile.role")} htmlFor="invitation-role">
          <Select id="invitation-role" value={role} onChange={(event) => setRole(event.target.value)}>
            <option value="TEACHER">{t("roles.TEACHER")}</option>
            <option value="ADMIN">{t("roles.MANAGER")}</option>
          </Select>
        </Field>
        <Field label={t("invitations.note")} htmlFor="invitation-note">
          <Input id="invitation-note" value={note} onChange={(event) => setNote(event.target.value)} />
        </Field>
        {error ? <p role="alert" className="text-sm text-clay">{error}</p> : null}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={busy} icon={<KeyRound className="h-4 w-4" />} onClick={() => void submit()}>{t("content.create")}</Button>
        </div>
      </div>
    </Modal>
  );
}
