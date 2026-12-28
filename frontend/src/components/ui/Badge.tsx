import { cn } from "../../utils/cn";

type Tone = "neutral" | "success" | "warning" | "danger" | "info";

const tones: Record<Tone, string> = {
  neutral: "bg-accent-soft text-heading",
  success: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400",
  warning: "bg-gold/20 text-yellow-700 dark:text-gold",
  danger: "bg-clay/15 text-clay",
  info: "bg-sky-500/15 text-sky-600 dark:text-sky-400"
};

export function Badge({ tone = "neutral", className, children }: { tone?: Tone; className?: string; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium", tones[tone], className)}>
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const normalized = status.toLowerCase();
  const tone: Tone =
    ["active", "published", "accepted", "present", "ok"].includes(normalized)
      ? "success"
      : ["pending", "draft", "late"].includes(normalized)
        ? "warning"
        : ["rejected", "absent", "inactive", "error", "failed"].includes(normalized)
          ? "danger"
          : "neutral";
  return <Badge tone={tone}>{status}</Badge>;
}
