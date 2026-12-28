import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ClipboardCheck, X } from "lucide-react";
import { registrationApi } from "../../api/endpoints";
import { PageHeader } from "./shared";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { StatusBadge } from "../../components/ui/Badge";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";

export function RegistrationRequestsPage() {
  const { t } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["registration-requests"], queryFn: registrationApi.list, retry: 1 });

  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: "accepted" | "rejected" }) => registrationApi.setStatus(id, status),
    onSuccess: (_result, variables) => {
      queryClient.invalidateQueries({ queryKey: ["registration-requests"] });
      toast(variables.status === "accepted" ? t("content.accepted") : t("content.rejected"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  const levelLabel = (key: string) => (key.startsWith("level.") ? t(key) : key);

  return (
    <>
      <PageHeader title={t("item.registrationRequests")} subtitle={t("registration.subtitle")} />

      <Card>
        {isError ? (
          <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
        ) : isLoading ? (
          <div className="p-5 text-sm text-muted">{t("common.loading")}</div>
        ) : !data || data.length === 0 ? (
          <EmptyState icon={<ClipboardCheck className="h-7 w-7" aria-hidden="true" />} title={t("registration.empty")} body={t("registration.emptyBody")} />
        ) : (
          <ul className="divide-y divide-line/60">
            {data.map((row) => (
              <li key={row.id} className="flex flex-col gap-3 px-5 py-4 md:flex-row md:items-center md:justify-between">
                <div className="min-w-0">
                  <p className="font-medium text-heading">{row.student_full_name}</p>
                  <p className="mt-0.5 text-xs text-muted">
                    {t("form.parentFullName")}: {row.parent_full_name} — {t("form.desiredLevel")}: {levelLabel(row.desired_level)}
                  </p>
                  <p className="mt-0.5 text-xs text-muted">
                    {row.phone}
                    {row.email ? ` — ${row.email}` : ""}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <StatusBadge status={t(`status.${row.status}`)} />
                  {row.status === "pending" ? (
                    <>
                      <Button variant="outline" size="sm" icon={<Check className="h-4 w-4" />} onClick={() => setStatus.mutate({ id: row.id, status: "accepted" })}>
                        {t("content.accept")}
                      </Button>
                      <Button variant="danger" size="sm" icon={<X className="h-4 w-4" />} onClick={() => setStatus.mutate({ id: row.id, status: "rejected" })}>
                        {t("content.reject")}
                      </Button>
                    </>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
