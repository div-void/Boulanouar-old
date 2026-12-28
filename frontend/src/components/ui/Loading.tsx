import { cn } from "../../utils/cn";
import { useI18n } from "../../contexts/I18nContext";

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-line/70", className)} aria-hidden="true" />;
}

export function Spinner({ className }: { className?: string }) {
  const { t } = useI18n();
  return (
    <div className={cn("flex items-center justify-center py-16 text-muted", className)} role="status">
      <svg className="h-8 w-8 animate-spin" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
      </svg>
      <span className="sr-only">{t("common.loading")}</span>
    </div>
  );
}
