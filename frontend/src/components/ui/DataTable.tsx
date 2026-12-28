import type { ReactNode } from "react";
import { cn } from "../../utils/cn";
import { useI18n } from "../../contexts/I18nContext";
import { EmptyState, ErrorState } from "./States";
import { Skeleton } from "./Loading";

export interface Column<T> {
  key: string;
  header: string;
  render?: (row: T) => ReactNode;
  className?: string;
}

interface DataTableProps<T> {
  columns: Array<Column<T>>;
  rows: T[];
  loading?: boolean;
  error?: unknown;
  onRetry?: () => void;
  rowKey: (row: T) => string;
  emptyAction?: ReactNode;
}

export function DataTable<T>({ columns, rows, loading, error, onRetry, rowKey, emptyAction }: DataTableProps<T>) {
  const { t } = useI18n();

  if (loading) {
    return (
      <div className="space-y-3 p-5">
        {Array.from({ length: 5 }).map((_, index) => (
          <Skeleton key={index} className="h-10 w-full" />
        ))}
      </div>
    );
  }

  if (error) {
    return <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={onRetry} />;
  }

  if (rows.length === 0) {
    return <EmptyState title={t("state.empty.title")} body={t("state.empty.body")} action={emptyAction} />;
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] text-start text-sm">
        <thead>
          <tr className="border-b border-line text-muted">
            {columns.map((column) => (
              <th key={column.key} scope="col" className={cn("px-5 py-3 text-start text-xs font-semibold uppercase tracking-wide", column.className)}>
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)} className="border-b border-line/60 transition last:border-0 hover:bg-accent-soft/60">
              {columns.map((column) => (
                <td key={column.key} className={cn("px-5 py-3.5 text-heading", column.className)}>
                  {column.render ? column.render(row) : String((row as Record<string, unknown>)[column.key] ?? "")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
