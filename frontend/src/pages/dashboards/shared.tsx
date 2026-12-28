import type { ReactNode } from "react";
import { useI18n } from "../../contexts/I18nContext";

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-heading">{title}</h1>
        {subtitle ? <p className="mt-1 text-sm text-muted">{subtitle}</p> : null}
      </div>
      {action}
    </div>
  );
}

export function useGreeting(): string {
  const { t } = useI18n();
  const hour = new Date().getHours();
  if (hour < 12) return t("dash.greeting.morning");
  if (hour < 18) return t("dash.greeting.afternoon");
  return t("dash.greeting.evening");
}
