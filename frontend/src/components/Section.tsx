import type { ReactNode } from "react";

export function Section({ title, children, dir }: { title?: string; children: ReactNode; dir: "rtl" | "ltr" }) {
  return (
    <section className="px-4 py-16" dir={dir}>
      <div className="mx-auto max-w-7xl">
        {title ? (
          <>
            <h2 className="text-2xl font-semibold text-heading md:text-3xl">{title}</h2>
            <div className="mt-8">{children}</div>
          </>
        ) : (
          children
        )}
      </div>
    </section>
  );
}
