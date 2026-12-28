import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CheckCheck } from "lucide-react";
import { api } from "../api/client";
import type { NotificationItem } from "../api/endpoints";
import { useI18n } from "../contexts/I18nContext";
import { PageHeader } from "./dashboards/shared";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { EmptyState, ErrorState } from "../components/ui/States";
import { Skeleton } from "../components/ui/Loading";
import { cn } from "../utils/cn";

export function NotificationsPage() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { data, isLoading, isError, refetch } = useQuery<NotificationItem[]>({
    queryKey: ["notifications", "list"],
    queryFn: () => api<NotificationItem[]>("/notifications"),
    retry: 1
  });

  async function markAllRead() {
    try {
      await api("/notifications/read-all", { method: "POST" });
    } catch {
      // best-effort
    }
    queryClient.invalidateQueries({ queryKey: ["notifications"] });
  }

  const unread = (data ?? []).filter((item) => !item.read).length;

  return (
    <>
      <PageHeader
        title={t("notifications.title")}
        subtitle={unread > 0 ? `${unread} ${t("notifications.unread")}` : undefined}
        action={
          unread > 0 ? (
            <Button variant="outline" size="sm" icon={<CheckCheck className="h-4 w-4" />} onClick={() => void markAllRead()}>
              {t("notifications.markAllRead")}
            </Button>
          ) : undefined
        }
      />

      <Card>
        {isError ? (
          <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={() => void refetch()} />
        ) : isLoading || data === undefined ? (
          <div className="space-y-3 p-5">
            {Array.from({ length: 4 }).map((_, index) => (
              <Skeleton key={index} className="h-14 w-full" />
            ))}
          </div>
        ) : data.length === 0 ? (
          <EmptyState icon={<Bell className="h-7 w-7" aria-hidden="true" />} title={t("notifications.title")} body={t("notifications.empty")} />
        ) : (
          <ul className="divide-y divide-line/60">
            {data.map((item) => (
              <li key={item.id} className={cn("flex items-start gap-3 px-5 py-4", !item.read && "bg-accent-soft/50")}>
                {!item.read ? <span className="mt-2 h-2 w-2 shrink-0 rounded-full bg-clay" aria-hidden="true" /> : null}
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-heading">{item.title}</p>
                  <p className="mt-0.5 text-sm text-muted">{item.body}</p>
                  {item.date ? <p className="mt-1 text-xs text-muted">{item.date}</p> : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
