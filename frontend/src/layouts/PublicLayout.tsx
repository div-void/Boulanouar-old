import { Suspense, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Bell, Facebook, Github, Instagram, Mail, Menu, Phone, User as UserIcon, Youtube } from "lucide-react";
import { LanguageSwitcher } from "../components/LanguageSwitcher";
import { ThemeToggle } from "../components/ThemeToggle";
import { NavigationDrawer } from "../components/layout/NavigationDrawer";
import { publicApi } from "../api/endpoints";
import { useUnreadCount } from "../hooks/useUnreadCount";
import { useAuth } from "../contexts/AuthContext";
import { useI18n } from "../contexts/I18nContext";

const nav = [
  ["/", "nav.home"],
  ["/institution", "nav.institution"],
  ["/activities", "section.activities"],
  ["/middle-school", "nav.middle"],
  ["/high-school", "nav.high"],
  ["/news", "nav.news"],
  ["/gallery", "nav.gallery"],
  ["/forms", "publicForms.title"],
  ["/contact", "nav.contact"]
] as const;

const footerExplore = [
  ["/institution", "nav.institution"],
  ["/activities", "section.activities"],
  ["/news", "nav.news"],
  ["/events", "nav.events"],
  ["/gallery", "nav.gallery"]
] as const;

const footerPortals = [
  ["/student/dashboard", "portal.student"],
  ["/parent", "portal.parent"],
  ["/staff/login", "portal.teacher"],
  ["/resources", "nav.resources"],
  ["/documents", "nav.documents"],
  ["/register", "auth.tab.signUp"]
] as const;

function safeExternal(url: string | null | undefined): string | null {
  return url && /^https?:\/\//i.test(url) ? url : null;
}

export function PublicLayout() {
  const { t } = useI18n();
  const { status, user } = useAuth();
  const authenticated = status === "authenticated";
  const { unread } = useUnreadCount(authenticated);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const { data: settings } = useQuery({
    queryKey: ["public", "settings"],
    queryFn: publicApi.settings,
    staleTime: 300_000,
    retry: 1
  });

  const socialLinks = [
    { href: safeExternal(settings?.instagram_url), label: t("aria.instagram"), icon: Instagram },
    { href: safeExternal(settings?.facebook_url), label: t("aria.facebook"), icon: Facebook },
    { href: safeExternal(settings?.youtube_url), label: t("aria.youtube"), icon: Youtube },
    { href: safeExternal(settings?.github_url), label: t("aria.github"), icon: Github }
  ].filter((link): link is { href: string; label: string; icon: typeof Instagram } => Boolean(link.href));

  return (
    <div className="min-h-screen bg-surface text-heading">
      <header className="sticky top-0 z-50 border-b border-line bg-card/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-3">
          <Link to="/" className="flex shrink-0 items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-md bg-cedar text-xs font-bold text-white dark:bg-accent dark:text-[#0d1512]">
              HBI
            </span>
            <span className="hidden font-semibold text-accent sm:block">{t("institution.name")}</span>
          </Link>

          <nav className="hidden items-center gap-1 xl:flex" aria-label={t("aria.primaryNav")}>
            {nav.map(([href, key]) => (
              <NavLink
                key={href}
                to={href}
                end={href === "/"}
                className={({ isActive }) =>
                  `rounded px-3 py-2 text-sm ${isActive ? "bg-accent-soft font-semibold text-accent" : "text-muted hover:bg-accent-soft hover:text-heading"}`
                }
              >
                {t(key)}
              </NavLink>
            ))}
          </nav>

          <div className="flex items-center gap-2">
            <LanguageSwitcher compact />
            <ThemeToggle />

            {authenticated ? (
              <>
                <Link
                  to="/notifications"
                  className="focus-ring relative rounded-md border border-line bg-card p-2 text-muted hover:text-heading"
                  aria-label={t("notifications.title")}
                  title={t("notifications.title")}
                >
                  <Bell className="h-4 w-4" aria-hidden="true" />
                  {unread > 0 ? (
                    <span className="absolute -end-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-clay px-1 text-[10px] font-bold text-white">
                      {unread}
                    </span>
                  ) : null}
                </Link>
                <Link
                  to="/profile"
                  className="focus-ring hidden rounded-md border border-line bg-card p-2 text-muted hover:text-heading sm:block"
                  aria-label={t("item.profile")}
                  title={t("item.profile")}
                >
                  <UserIcon className="h-4 w-4" aria-hidden="true" />
                </Link>
              </>
            ) : (
              <>
                <Link
                  to="/login"
                  className="focus-ring hidden rounded-md border border-line px-3 py-2 text-sm font-medium text-heading hover:bg-accent-soft sm:block"
                >
                  {t("auth.tab.signIn")}
                </Link>
                <Link
                  to="/register"
                  className="focus-ring hidden rounded-md bg-cedar px-3 py-2 text-sm font-medium text-white dark:bg-accent dark:text-[#0d1512] sm:block"
                >
                  {t("auth.tab.signUp")}
                </Link>
              </>
            )}

            <button
              type="button"
              className="focus-ring flex items-center gap-2 rounded-md p-2 text-heading lg:p-2.5"
              onClick={() => setDrawerOpen(true)}
              aria-label={t("common.menu")}
              aria-expanded={drawerOpen}
              aria-haspopup="dialog"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
          </div>
        </div>
      </header>

      <NavigationDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} />

      <main>
        <Suspense
          fallback={
            <div className="flex min-h-[60vh] items-center justify-center text-sm text-muted" role="status">
              …
            </div>
          }
        >
          <Outlet />
        </Suspense>
      </main>

      <footer className="border-t border-cedar/10 bg-cedar text-white">
        <div className="mx-auto grid max-w-7xl gap-8 px-4 py-10 md:grid-cols-4">
          <div>
            <h2 className="text-lg font-semibold">{t("institution.name")}</h2>
            <p className="mt-3 text-sm text-white/75">{t("institution.tagline")}</p>
            {user ? <p className="mt-3 text-xs text-white/60">{user.full_name}</p> : null}
          </div>
          <div>
            <h3 className="font-semibold">{t("nav.about")}</h3>
            <div className="mt-3 grid gap-2 text-sm text-white/75">
              {footerExplore.map(([href, key]) => (
                <Link key={href} to={href}>
                  {t(key)}
                </Link>
              ))}
            </div>
          </div>
          <div>
            <h3 className="font-semibold">{t("nav.portals")}</h3>
            <div className="mt-3 grid gap-2 text-sm text-white/75">
              {footerPortals.map(([href, key]) => (
                <Link key={href} to={href}>
                  {t(key)}
                </Link>
              ))}
            </div>
          </div>
          <div>
            <h3 className="font-semibold">{t("nav.contact")}</h3>
            <div className="mt-3 grid gap-2 text-sm text-white/75">
              {settings?.contact_email ? (
                <a className="inline-flex items-center gap-2 hover:text-white" href={`mailto:${settings.contact_email}`}>
                  <Mail className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span dir="ltr">{settings.contact_email}</span>
                </a>
              ) : null}
              {settings?.contact_phone ? (
                <a className="inline-flex items-center gap-2 hover:text-white" href={`tel:${settings.contact_phone}`}>
                  <Phone className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span dir="ltr">{settings.contact_phone}</span>
                </a>
              ) : null}
              {!settings?.contact_email && !settings?.contact_phone ? (
                <Link className="hover:text-white" to="/contact">
                  {t("nav.contact")}
                </Link>
              ) : null}
            </div>
            {socialLinks.length > 0 ? (
              <div className="mt-4 flex gap-3">
                {socialLinks.map(({ href, label, icon: Icon }) => (
                  <a key={label} className="focus-ring rounded bg-white/10 p-2" href={href} target="_blank" rel="noreferrer" aria-label={label}>
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </a>
                ))}
              </div>
            ) : null}
          </div>
        </div>
        <p className="border-t border-white/10 px-4 py-4 text-center text-sm text-white/70">{t("footer.copyright", { year: new Date().getFullYear() })} {t("footer.rights")}</p>
      </footer>
    </div>
  );
}
