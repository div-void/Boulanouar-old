import type { LucideIcon } from "lucide-react";
import { cn } from "../../utils/cn";

interface SelectionBannerProps {
  icon: LucideIcon;
  title: string;
  hint?: string;
  meta?: string;
  className?: string;
}

/**
 * A compact branded header for academic selection panels.
 *
 * The layout follows the same rules as a web banner: one clear hierarchy,
 * a single accent stripe, high-contrast text and generous safe padding.
 * It is built with CSS only, so it adds no image request to the page.
 */
export function SelectionBanner({ icon: Icon, title, hint, meta, className }: SelectionBannerProps) {
  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-md border border-cedar/10 bg-gradient-to-br from-accent-soft via-card to-card p-4 dark:border-accent/20",
        className
      )}
    >
      <span className="absolute inset-y-0 start-0 w-1 bg-gradient-to-b from-gold via-gold/70 to-cedar/50" aria-hidden="true" />
      <span className="pointer-events-none absolute -end-6 -top-8 h-24 w-24 rounded-full bg-gold/10 blur-2xl" aria-hidden="true" />
      <div className="relative flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-cedar text-gold shadow-sm dark:bg-accent dark:text-[#0d1512]">
          <Icon className="h-5 w-5" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <p className="text-sm font-semibold text-heading">{title}</p>
          {hint ? <p className="mt-1 text-xs leading-relaxed text-muted">{hint}</p> : null}
          {meta ? (
            <p className="mt-2 inline-flex rounded-full border border-line bg-surface/80 px-2.5 py-0.5 text-[11px] font-medium text-accent">
              {meta}
            </p>
          ) : null}
        </div>
      </div>
    </div>
  );
}
