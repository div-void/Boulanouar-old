import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { Bell, ChevronDown, LogOut, Menu, Settings as SettingsIcon, User as UserIcon } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useI18n } from "../../contexts/I18nContext";
import { ThemeToggle } from "../ThemeToggle";
import { useAuth } from "../../contexts/AuthContext";
import { navigationFor } from "../../config/navigation";
import { LanguageSwitcher } from "../LanguageSwitcher";
import { Avatar } from "../ui/Avatar";
import { cn } from "../../utils/cn";
import { api } from "../../api/client";
import type { NotificationItem } from "../../api/endpoints";

function NotificationsMenu() {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  const { data: items = [] } = useQuery<NotificationItem[]>({
    queryKey: ["notifications", "list"],
    queryFn: () => api<NotificationItem[]>("/notifications"),
    staleTime: 60_000,
    retry: 1
  });

  useEffect(() => {
    function onClick(event: MouseEvent) {
      if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  const unread = items.filter((item) => !item.read).length;

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        className="focus-ring relative rounded-md border border-line bg-card p-2 text-muted hover:text-heading"
        aria-label={t("notifications.title")}
        onClick={() => setOpen((current) => !current)}
      >
        <Bell className="h-4 w-4" aria-hidden="true" />
        {unread > 0 ? (
          <span className="absolute -end-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-clay px-1 text-[10px] font-bold text-white">
            {unread}
          </span>
        ) : null}
      </button>
      {open ? (
        <div className="absolute end-0 z-50 mt-2 w-80 overflow-hidden rounded-lg border border-line bg-card shadow-soft">
          <p className="border-b border-line px-4 py-3 text-sm font-semibold text-heading">{t("notifications.title")}</p>
          <ul className="max-h-72 divide-y divide-line/60 overflow-y-auto">
            {items.length === 0 ? (
              <li className="px-4 py-6 text-center text-sm text-muted">{t("notifications.empty")}</li>
            ) : (
              items.map((item) => (
                <li key={item.id} className={cn("px-4 py-3", !item.read && "bg-accent-soft/50")}>
                  <p className="text-sm font-medium text-heading">{item.title}</p>
                  <p className="mt-0.5 text-xs text-muted">{item.body}</p>
                </li>
              ))
            )}
          </ul>
          <Link
            to="/notifications"
            className="block border-t border-line px-4 py-3 text-center text-sm font-medium text-accent hover:bg-accent-soft"
            onClick={() => setOpen(false)}
          >
            {t("common.viewAll")}
          </Link>
        </div>
      ) : null}
    </div>
  );
}

export function DashboardLayout() {
  const { t } = useI18n();
  const { user, uiRole, logout } = useAuth();
  const location = useLocation();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const groups = navigationFor(uiRole ?? "USER");

  // Close the mobile drawer whenever the route changes (state adjusted during
  // render is the pattern React recommends for derived state resets).
  const [lastPath, setLastPath] = useState(location.pathname);
  if (lastPath !== location.pathname) {
    setLastPath(location.pathname);
    setDrawerOpen(false);
  }

  useEffect(() => {
    function onClick(event: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) setMenuOpen(false);
    }
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  async function handleLogout() {
    await logout();
  }

  const sidebar = (
    <nav aria-label={t("aria.portalNav")} className="flex h-full flex-col gap-6 overflow-y-auto px-4 py-6">
      <Link to="/" className="flex items-center gap-2 px-2">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-cedar text-xs font-bold text-white dark:bg-accent dark:text-[#0d1512]">
          HBI
        </span>
        <span className="font-semibold leading-tight text-heading">{t("institution.name")}</span>
      </Link>
      {groups.map((group) => (
        <div key={group.titleKey}>
          <p className="mb-2 px-2 text-xs font-semibold uppercase tracking-wider text-muted">{t(group.titleKey)}</p>
          <ul className="space-y-1">
            {group.items.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.to === "/admin" || item.to === "/manager" || item.to === "/teacher" || item.to === "/student"}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-3 rounded-md px-3 py-2 text-sm transition",
                      isActive ? "bg-accent-soft font-semibold text-accent" : "text-muted hover:bg-accent-soft/60 hover:text-heading"
                    )
                  }
                >
                  <item.icon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                  {t(item.labelKey)}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {user ? (
        <div className="mt-auto rounded-lg border border-line bg-accent-soft/60 p-3">
          <p className="truncate text-sm font-semibold text-heading">{user.full_name}</p>
          <p className="mt-0.5 text-xs text-muted">{user.institution ?? t(`roles.${uiRole}`)}</p>
        </div>
      ) : null}
    </nav>
  );

  return (
    <div className="min-h-screen bg-surface">
      <header className="sticky top-0 z-40 flex items-center justify-between gap-2 border-b border-line bg-card/95 px-4 py-3 backdrop-blur lg:hidden">
        <div className="flex items-center gap-2">
          <button type="button" className="focus-ring rounded-md p-2 text-heading" onClick={() => setDrawerOpen(true)} aria-label={t("common.openMenu")}>
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>
          <span className="font-semibold text-heading">HBI</span>
        </div>
        <div className="flex items-center gap-2">
          <ThemeToggle />
          <NotificationsMenu />
          <LanguageSwitcher compact />
        </div>
      </header>

      <div className="flex">
        <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-e border-line bg-card lg:block">{sidebar}</aside>

        {drawerOpen ? (
          <div className="fixed inset-0 z-50 lg:hidden">
            <div className="absolute inset-0 bg-black/50" onClick={() => setDrawerOpen(false)} aria-hidden="true" />
            <div className="absolute inset-y-0 start-0 w-72 max-w-[85vw] border-e border-line bg-card shadow-soft">{sidebar}</div>
          </div>
        ) : null}

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 hidden items-center justify-end gap-3 border-b border-line bg-card/95 px-6 py-3 backdrop-blur lg:flex">
            <LanguageSwitcher compact />
            <ThemeToggle />
            <NotificationsMenu />
            <div ref={menuRef} className="relative">
              <button
                type="button"
                className="focus-ring flex items-center gap-2 rounded-md border border-line bg-surface px-2 py-1.5"
                onClick={() => setMenuOpen((current) => !current)}
                aria-haspopup="menu"
                aria-expanded={menuOpen}
              >
                <Avatar name={user?.full_name ?? "?"} size="sm" />
                <span className="max-w-40 truncate text-sm font-medium text-heading">{user?.full_name}</span>
                <ChevronDown className="h-4 w-4 text-muted" aria-hidden="true" />
              </button>
              {menuOpen ? (
                <div role="menu" className="absolute end-0 z-50 mt-2 w-52 overflow-hidden rounded-lg border border-line bg-card py-1 shadow-soft">
                  <Link role="menuitem" to="/profile" className="flex items-center gap-2 px-4 py-2.5 text-sm text-heading hover:bg-accent-soft" onClick={() => setMenuOpen(false)}>
                    <UserIcon className="h-4 w-4 text-muted" aria-hidden="true" />
                    {t("item.profile")}
                  </Link>
                  <Link role="menuitem" to="/settings" className="flex items-center gap-2 px-4 py-2.5 text-sm text-heading hover:bg-accent-soft" onClick={() => setMenuOpen(false)}>
                    <SettingsIcon className="h-4 w-4 text-muted" aria-hidden="true" />
                    {t("item.settings")}
                  </Link>
                  <button role="menuitem" type="button" onClick={handleLogout} className="flex w-full items-center gap-2 px-4 py-2.5 text-start text-sm text-clay hover:bg-clay/10">
                    <LogOut className="h-4 w-4" aria-hidden="true" />
                    {t("item.logout")}
                  </button>
                </div>
              ) : null}
            </div>
          </header>

          <main className="flex-1 px-4 py-6 md:px-6 lg:px-8">
            <Outlet />
          </main>

          <footer className="border-t border-line px-6 py-4 lg:hidden">
            <button type="button" className="focus-ring inline-flex items-center gap-2 text-sm font-medium text-clay" onClick={handleLogout}>
              <LogOut className="h-4 w-4" aria-hidden="true" />
              {t("item.logout")}
            </button>
          </footer>
        </div>
      </div>
    </div>
  );
}
