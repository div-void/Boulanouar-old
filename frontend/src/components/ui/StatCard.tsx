import type { LucideIcon } from "lucide-react";
import { cn } from "../../utils/cn";
import { Skeleton } from "./Loading";

interface StatCardProps {
  icon: LucideIcon;
  label: string;
  value: string | number;
  hint?: string;
  loading?: boolean;
  className?: string;
}

export function StatCard({ icon: Icon, label, value, hint, loading, className }: StatCardProps) {
  if (loading) {
    return (
      <div className={cn("rounded-lg border border-line bg-card p-5 shadow-card", className)}>
        <Skeleton className="h-6 w-6" />
        <Skeleton className="mt-4 h-8 w-20" />
        <Skeleton className="mt-2 h-4 w-28" />
      </div>
    );
  }
  return (
    <div className={cn("rounded-lg border border-line bg-card p-5 shadow-card transition hover:-translate-y-0.5 hover:shadow-soft", className)}>
      <div className="flex items-center justify-between">
        <span className="rounded-md bg-accent-soft p-2 text-accent">
          <Icon className="h-5 w-5" aria-hidden="true" />
        </span>
      </div>
      <div className="mt-4 text-3xl font-semibold tracking-tight text-heading">{value}</div>
      <div className="mt-1 text-sm text-muted">{label}</div>
      {hint ? <div className="mt-2 text-xs font-medium text-emerald-600 dark:text-emerald-400">{hint}</div> : null}
    </div>
  );
}
