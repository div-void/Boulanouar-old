import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { NotificationItem } from "../api/endpoints";

/** Unread notification count for header badges. Disabled until authenticated. */
export function useUnreadCount(enabled: boolean) {
  const query = useQuery<NotificationItem[]>({
    queryKey: ["notifications", "list"],
    queryFn: () => api<NotificationItem[]>("/notifications"),
    enabled,
    staleTime: 60_000,
    retry: 1
  });
  return { unread: (query.data ?? []).filter((item) => !item.read).length };
}
