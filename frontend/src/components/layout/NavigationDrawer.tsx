import { useEffect, useRef } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import {
  Bell,
  Building2,
  CalendarDays,
  GraduationCap,
  Home,
  LayoutDashboard,
  LogOut,
  ScrollText,
  Settings as SettingsIcon,
  Trophy,
  User as UserIcon,
  X
} from "lucide-react";
import { homePathFor, useAuth } from "../../contexts/AuthContext";
import { useI18n } from "../../contexts/I18nContext";
import { cn } from "../../utils/cn";

interface DrawerLink {
  labelKey: string;
  to: string;
  icon: typeof Home;
}

const PUBLIC_MAIN: DrawerLink[] = [
  { labelKey: "nav.home", to: "/", icon: Home },
  { labelKey: "nav.institution", to: "/institution", icon: Building2 },
  { labelKey: "nav.departments", to: "/institution#departments", icon: LayoutDashboard },
  { labelKey: "section.activities", to: "/activities", icon: CalendarDays }
];

const ACTIVITY_LINKS: DrawerLink[] = [
  { labelKey: "item.sports", to: "/activities/sports", icon: Trophy },
  { labelKey: "item.cultural", to: "/activities/cultural", icon: ScrollText },
  { labelKey: "item.competitions", to: "/activities/competitions", icon: Trophy },
  { labelKey: "item.trips", to: "/activities/trips", icon: CalendarDays },
  { labelKey: "item.graduation", to: "/activities/graduation", icon: GraduationCap }
];

export function NavigationDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useI18n();
  const { status, uiRole, logout } = useAuth();
  const location = useLocation();
  const panelRef = useRef<HTMLElement>(null);
  const authenticated = status === "authenticated";

  // Close on ESC and lock body scroll while open.
  useEffect(() => {
    if (!open) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);

  // Close after navigation.
  useEffect(() => {
    if (open) onClose();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname]);

  const linkClass = ({ isActive }: { isActive: boolean }) =>
    cn(
      "flex items-center gap-3 rounded-md px-3 py-2.5 text-sm transition",
      isActive ? "bg-accent-soft font-semibold text-accent" : "text-muted hover:bg-accent-soft/70 hover:text-heading"
    );

  return (
    <div className={cn("fixed inset-0 z-[80]", !open && "pointer-events-none")} aria-hidden={!open}>
      {/* Overlay — closes on outside click */}
      <div
        className={cn("absolute inset-0 bg-black/50 transition-opacity duration-300", open ? "opacity-100" : "opacity-0")}
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={t("common.menu")}
        className={cn(
          "absolute inset-y-0 start-0 flex w-72 max-w-[85vw] flex-col overflow-y-auto border-e border-line bg-card shadow-soft transition-transform duration-300 ease-out",
          open ? "translate-x-0" : "-translate-x-full rtl:translate-x-full"
        )}
      >
        <div className="flex items-center justify-between border-b border-line px-4 py-4">
          <Link to="/" className="flex items-center gap-2" onClick={onClose}>
            <span className="flex h-9 w-9 items-center justify-center rounded-md bg-cedar text-xs font-bold text-white dark:bg-accent dark:text-[#0d1512]">
              HBI
            </span>
            <span className="font-semibold leading-tight text-heading">{t("institution.name")}</span>
          </Link>
          <button type="button" className="focus-ring rounded-md p-2 text-muted hover:text-heading" onClick={onClose} aria-label={t("common.close")}>
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        <nav aria-label={t("common.menu")} className="flex-1 space-y-6 px-3 py-5">
          <ul className="space-y-1">
            {PUBLIC_MAIN.map((link) => (
              <li key={link.to}>
                <NavLink to={link.to} end={link.to === "/"} className={linkClass} onClick={onClose}>
                  <link.icon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                  {t(link.labelKey)}
                </NavLink>
              </li>
            ))}
          </ul>

          <div>
            <p className="mb-2 px-3 text-xs font-semibold uppercase tracking-wider text-muted">{t("section.activities")}</p>
            <ul className="space-y-1">
              {ACTIVITY_LINKS.map((link) => (
                <li key={link.to}>
                  <NavLink to={link.to} className={linkClass} onClick={onClose}>
                    <link.icon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                    {t(link.labelKey)}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>

          {authenticated && uiRole ? (
            <div>
              <p className="mb-2 px-3 text-xs font-semibold uppercase tracking-wider text-muted">{t("side.account")}</p>
              <ul className="space-y-1">
                <li>
                  <Link to={homePathFor(uiRole)} className="flex items-center gap-3 rounded-md px-3 py-2.5 text-sm text-muted hover:bg-accent-soft/70 hover:text-heading" onClick={onClose}>
                    <LayoutDashboard className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                    {t(`roles.${uiRole}`)} — {t("item.overview")}
                  </Link>
                </li>
                <li>
                  <Link to="/notifications" className="flex items-center gap-3 rounded-md px-3 py-2.5 text-sm text-muted hover:bg-accent-soft/70 hover:text-heading" onClick={onClose}>
                    <Bell className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                    {t("notifications.title")}
                  </Link>
                </li>
                <li>
                  <Link to="/profile" className="flex items-center gap-3 rounded-md px-3 py-2.5 text-sm text-muted hover:bg-accent-soft/70 hover:text-heading" onClick={onClose}>
                    <UserIcon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                    {t("item.profile")}
                  </Link>
                </li>
                <li>
                  <Link to="/settings" className="flex items-center gap-3 rounded-md px-3 py-2.5 text-sm text-muted hover:bg-accent-soft/70 hover:text-heading" onClick={onClose}>
                    <SettingsIcon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                    {t("item.settings")}
                  </Link>
                </li>
              </ul>
            </div>
          ) : (
            <div className="space-y-2 px-1">
              <Link
                to="/login"
                className="focus-ring block rounded-md bg-cedar px-4 py-2.5 text-center text-sm font-medium text-white dark:bg-accent dark:text-[#0d1512]"
                onClick={onClose}
              >
                {t("auth.tab.signIn")}
              </Link>
              <Link
                to="/register"
                className="focus-ring block rounded-md border border-line px-4 py-2.5 text-center text-sm font-medium text-heading hover:bg-accent-soft"
                onClick={onClose}
              >
                {t("auth.tab.signUp")}
              </Link>
            </div>
          )}
        </nav>

        {authenticated ? (
          <div className="border-t border-line p-3">
            <button
              type="button"
              className="focus-ring flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-sm text-clay hover:bg-clay/10"
              onClick={() => {
                onClose();
                void logout(); // AuthContext routes back to /login
              }}
            >
              <LogOut className="h-[18px] w-[18px]" aria-hidden="true" />
              {t("item.logout")}
            </button>
          </div>
        ) : null}
      </aside>
    </div>
  );
}
