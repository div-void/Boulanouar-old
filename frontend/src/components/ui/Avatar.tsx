import { cn } from "../../utils/cn";

const palette = ["bg-cedar", "bg-gold", "bg-clay", "bg-sky-500", "bg-violet-500", "bg-emerald-500"];

export function Avatar({ name, size = "md", className }: { name: string; size?: "sm" | "md" | "lg"; className?: string }) {
  const initials = name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
  const colorIndex = (name.charCodeAt(0) + name.length) % palette.length;
  const sizes = { sm: "h-8 w-8 text-xs", md: "h-10 w-10 text-sm", lg: "h-20 w-20 text-2xl" };
  return (
    <span
      aria-hidden="true"
      className={cn("inline-flex shrink-0 items-center justify-center rounded-full font-semibold text-white", palette[colorIndex], sizes[size], className)}
    >
      {initials || "?"}
    </span>
  );
}
