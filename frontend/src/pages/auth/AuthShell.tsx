import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { GraduationCap } from "lucide-react";
import { schoolCourtyardBackground } from "../../config/images";
import { useI18n } from "../../contexts/I18nContext";

/** Shared split-screen shell for the standalone authentication pages. */
export function AuthShell({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      {/* Brand panel */}
      <div className="relative hidden flex-col justify-between overflow-hidden bg-cedar p-12 text-white lg:flex">
        <div
          className="absolute inset-0 opacity-25"
          style={{ backgroundImage: `url(${schoolCourtyardBackground})`, backgroundSize: "cover", backgroundPosition: "center" }}
          aria-hidden="true"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-cedar via-cedar/70 to-cedar/30" aria-hidden="true" />
        <Link to="/" className="relative text-lg font-semibold">
          {t("institution.name")}
        </Link>
        <div className="relative max-w-md">
          <GraduationCap className="h-10 w-10 text-gold" aria-hidden="true" />
          <h1 className="mt-6 text-4xl font-semibold leading-tight">{t("institution.tagline")}</h1>
          <p className="mt-4 text-white/80">{t("section.about")}</p>
        </div>
        <p className="relative text-sm text-white/60">{t("footer.copyright", { year: new Date().getFullYear() })}</p>
      </div>

      {/* Form panel */}
      <div className="flex items-center justify-center bg-surface px-4 py-12">
        <div className="w-full max-w-md">{children}</div>
      </div>
    </div>
  );
}

export function BackToHomeLink() {
  const { t } = useI18n();
  return (
    <Link to="/" className="focus-ring mb-8 inline-flex items-center gap-2 text-sm font-medium text-muted hover:text-heading">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4 rtl:rotate-180" aria-hidden="true">
        <path d="M19 12H5m0 0l6 6m-6-6l6-6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {t("common.back")}
    </Link>
  );
}
