import type { ReactNode } from "react";
import { Inbox, RefreshCcw, TriangleAlert } from "lucide-react";
import { Button } from "./Button";
import { useI18n } from "../../contexts/I18nContext";

export function EmptyState({ icon, title, body, action }: { icon?: ReactNode; title: string; body: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <div className="rounded-full bg-accent-soft p-4 text-accent">{icon ?? <Inbox className="h-7 w-7" aria-hidden="true" />}</div>
      <h3 className="mt-4 font-semibold text-heading">{title}</h3>
      <p className="mt-1 max-w-sm text-sm text-muted">{body}</p>
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}

export function ErrorState({ title, body, onRetry }: { title: string; body: string; onRetry?: () => void }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <div className="rounded-full bg-clay/10 p-4 text-clay">
        <TriangleAlert className="h-7 w-7" aria-hidden="true" />
      </div>
      <h3 className="mt-4 font-semibold text-heading">{title}</h3>
      <p className="mt-1 max-w-sm text-sm text-muted">{body}</p>
      {onRetry ? (
        <Button variant="outline" size="sm" className="mt-5" onClick={onRetry} icon={<RefreshCcw className="h-4 w-4" />}>
          {t("common.retry")}
        </Button>
      ) : null}
    </div>
  );
}
