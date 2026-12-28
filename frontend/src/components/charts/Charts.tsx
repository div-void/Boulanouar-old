import { cn } from "../../utils/cn";
import { useI18n } from "../../contexts/I18nContext";

interface BarChartProps {
  data: Array<{ label: string; value: number }>;
  className?: string;
}

export function BarChart({ data, className }: BarChartProps) {
  const { t } = useI18n();
  const max = Math.max(...data.map((item) => item.value), 1);
  return (
    <div className={cn("flex h-48 items-end gap-3", className)} role="img" aria-label={t("charts.bar")}>
      {data.map((item, index) => (
        <div key={item.label} className="flex flex-1 flex-col items-center gap-2">
          <div className="flex w-full flex-1 items-end">
            <div
              title={`${item.label}: ${item.value}`}
              className={cn(
                "w-full rounded-t-md transition-all",
                index % 2 === 0 ? "bg-cedar dark:bg-accent" : "bg-gold"
              )}
              style={{ height: `${Math.max((item.value / max) * 100, 4)}%` }}
            />
          </div>
          <span className="max-w-full truncate text-xs text-muted">{item.label}</span>
        </div>
      ))}
    </div>
  );
}

export function LineChart({ points, className }: { points: number[]; className?: string }) {
  const { t } = useI18n();
  if (points.length === 0) return null;
  const max = Math.max(...points);
  const min = Math.min(...points);
  const range = max - min || 1;
  const width = 100;
  const height = 40;
  const coords = points.map((value, index) => {
    const x = (index / Math.max(points.length - 1, 1)) * width;
    const y = height - ((value - min) / range) * (height - 6) - 3;
    return `${x},${y}`;
  });
  const line = coords.join(" ");
  const area = `0,${height} ${line} ${width},${height}`;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" className={cn("h-24 w-full", className)} role="img" aria-label={t("charts.line")}>
      <polygon points={area} className="fill-cedar/10 dark:fill-accent/15" />
      <polyline points={line} fill="none" className="stroke-cedar dark:stroke-accent" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      {coords.map((point) => {
        const [x, y] = point.split(",");
        return <circle key={point} cx={x} cy={y} r="0.9" className="fill-cedar dark:fill-accent" />;
      })}
    </svg>
  );
}

export function DonutChart({ segments, centerLabel }: { segments: Array<{ label: string; value: number }>; centerLabel?: string }) {
  const { t } = useI18n();
  const total = segments.reduce((sum, segment) => sum + segment.value, 0) || 1;
  const colors = ["stroke-emerald-500", "stroke-clay", "stroke-gold", "stroke-sky-400"];
  const radius = 42;
  const circumference = 2 * Math.PI * radius;

  const arcs = segments.reduce<Array<{ segment: { label: string; value: number }; index: number; dash: number; offset: number }>>(
    (accumulator, segment, index) => {
      const previous = accumulator[accumulator.length - 1];
      const startOffset = previous ? previous.offset + previous.dash : 0;
      accumulator.push({ segment, index, dash: (segment.value / total) * circumference, offset: startOffset });
      return accumulator;
    },
    []
  );

  return (
    <div className="flex flex-wrap items-center justify-center gap-8">
      <svg viewBox="0 0 120 120" className="h-44 w-44 -rotate-90" role="img" aria-label={t("charts.donut")}>
        <circle cx="60" cy="60" r={radius} fill="none" className="stroke-line" strokeWidth="14" />
        {arcs.map(({ segment, index, dash, offset: arcOffset }) => (
          <circle
            key={segment.label}
            cx="60"
            cy="60"
            r={radius}
            fill="none"
            className={colors[index % colors.length]}
            strokeWidth="14"
            strokeDasharray={`${dash} ${circumference - dash}`}
            strokeDashoffset={-arcOffset}
            strokeLinecap="butt"
          />
        ))}
      </svg>
      <ul className="space-y-2">
        {centerLabel ? <li className="text-sm font-semibold text-heading">{centerLabel}</li> : null}
        {segments.map((segment, index) => (
          <li key={segment.label} className="flex items-center gap-2 text-sm text-muted">
            <span className={cn("h-2.5 w-2.5 rounded-full", colors[index % colors.length].replace("stroke-", "bg-"))} aria-hidden="true" />
            <span className="font-medium text-heading">{segment.label}</span>
            <span>{Math.round((segment.value / total) * 100)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
