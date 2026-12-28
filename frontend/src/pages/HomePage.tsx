import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUpRight,
  Building2,
  CalendarDays,
  FileText,
  GraduationCap,
  ScrollText,
  Trophy,
  Users
} from "lucide-react";
import { Hero3D } from "../components/Hero3D";
import { Section } from "../components/Section";
import { publicApi, type MediaItem, type PublicEvent, type PublicActivityItem } from "../api/endpoints";
import { resolveAssetUrl } from "../api/client";
import { campusGateImage, schoolCourtyardImage } from "../config/images";
import { EmptyState } from "../components/ui/States";
import { useI18n } from "../contexts/I18nContext";

export function HomePage() {
  const { t, dir, locale } = useI18n();

  const { data: settings } = useQuery({
    queryKey: ["public", "settings"],
    queryFn: publicApi.settings,
    staleTime: 300_000,
    retry: 1
  });

  const { data: media = [] } = useQuery<MediaItem[]>({
    queryKey: ["public", "media"],
    queryFn: () => publicApi.media(),
    staleTime: 300_000,
    retry: 1
  });

  const { data: events = [] } = useQuery<PublicEvent[]>({
    queryKey: ["public", "events"],
    queryFn: publicApi.events,
    staleTime: 120_000,
    retry: 1
  });

  const { data: activitiesByCategory = {} } = useQuery<Record<string, PublicActivityItem[]>>({
    queryKey: ["public", "activities"],
    queryFn: publicApi.activities,
    staleTime: 120_000,
    retry: 1
  });

  const latestActivities = Object.values(activitiesByCategory)
    .flat()
    .slice(0, 6);

  const galleryImages = media.filter((m) => m.category === "Gallery" || m.is_featured);
  const institutionImage = galleryImages.length > 0 ? { src: resolveAssetUrl(galleryImages[0].url) } : campusGateImage;
  const lifeImage = galleryImages.length > 1 ? { src: resolveAssetUrl(galleryImages[1].url) } : schoolCourtyardImage;

  const levels = [
    { key: "level.middle_first", to: "/middle-school" },
    { key: "level.middle_second", to: "/middle-school" },
    { key: "level.middle_third", to: "/middle-school" },
    { key: "level.common_core", to: "/high-school" },
    { key: "level.baccalaureate_first", to: "/high-school" },
    { key: "level.baccalaureate_second", to: "/high-school" }
  ];

  const departments = [
    { icon: GraduationCap, titleKey: "nav.middle", descKey: "home.dept.middle", to: "/middle-school" },
    { icon: GraduationCap, titleKey: "nav.high", descKey: "home.dept.high", to: "/high-school" },
    { icon: Trophy, titleKey: "section.activities", descKey: "home.dept.life", to: "/activities" },
    { icon: FileText, titleKey: "section.resources", descKey: "empty.resources", to: "/resources" }
  ];

  const activityChips = [
    { icon: Trophy, key: "item.sports", slug: "sports" },
    { icon: ScrollText, key: "item.cultural", slug: "cultural" },
    { icon: Users, key: "item.competitions", slug: "competitions" },
    { icon: CalendarDays, key: "item.trips", slug: "trips" },
    { icon: GraduationCap, key: "item.graduation", slug: "graduation" }
  ];

  const programs = [
    { titleKey: "level.common_core", descKey: "home.program.core", to: "/high-school" },
    { titleKey: "level.baccalaureate_first", descKey: "home.program.bac1", to: "/high-school" },
    { titleKey: "level.baccalaureate_second", descKey: "home.program.bac2", to: "/high-school" }
  ];

  return (
    <>
      <Hero3D />

      {/* Institution introduction */}
      <Section title={t("nav.about")} dir={dir}>
        <div className="grid gap-8 lg:grid-cols-[1fr_1.1fr]">
          <div>
            <p className="text-lg leading-relaxed text-muted">{settings?.tagline ?? t("institution.tagline")}</p>
            <p className="mt-4 leading-relaxed text-muted">{t("home.introBody")}</p>
            <Link
              to="/institution"
              className="focus-ring mt-6 inline-flex items-center gap-2 rounded-md bg-cedar px-5 py-3 font-medium text-white transition hover:bg-cedar/90 dark:bg-accent dark:text-[#0d1512]"
            >
              {t("nav.institution")}
              <ArrowUpRight className="h-4 w-4 rtl:-scale-x-100" aria-hidden="true" />
            </Link>
          </div>
          <img
            {...lifeImage}
            sizes="(min-width: 1024px) 50vw, 100vw"
            alt={settings?.institution_name ?? t("institution.name")}
            className="h-72 w-full rounded-md object-cover shadow-soft md:h-80"
            loading="lazy"
            decoding="async"
          />
        </div>
      </Section>

      {/* Educational levels */}
      <Section title={t("section.levels")} dir={dir}>
        <p className="-mt-4 mb-8 max-w-2xl text-sm text-muted">{t("home.levelsDesc")}</p>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {levels.map((level) => (
            <Link
              key={level.key}
              to={level.to}
              className="group focus-ring flex items-center justify-between gap-3 rounded-md border border-line bg-card p-5 shadow-card transition hover:-translate-y-1 hover:shadow-soft"
            >
              <span className="font-medium text-heading">{t(level.key)}</span>
              <ArrowUpRight className="h-4 w-4 shrink-0 text-muted transition group-hover:text-accent rtl:-scale-x-100" aria-hidden="true" />
            </Link>
          ))}
        </div>
      </Section>

      {/* Departments / sections */}
      <Section title={t("home.departments")} dir={dir}>
        <p className="-mt-4 mb-8 max-w-2xl text-sm text-muted">{t("home.departmentsDesc")}</p>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {departments.map(({ icon: Icon, titleKey, descKey, to }) => (
            <Link
              key={titleKey}
              to={to}
              className="focus-ring rounded-md border border-line bg-card p-5 shadow-card transition hover:-translate-y-1 hover:shadow-soft"
            >
              <Icon className="h-7 w-7 text-gold" aria-hidden="true" />
              <h3 className="mt-4 font-semibold text-heading">{t(titleKey)}</h3>
              <p className="mt-2 line-clamp-2 text-sm text-muted">{t(descKey)}</p>
            </Link>
          ))}
        </div>
      </Section>

      {/* Activities */}
      <Section title={t("section.activities")} dir={dir}>
        <div className="flex flex-wrap gap-3">
          {activityChips.map(({ icon: Icon, key, slug }) => (
            <Link
              key={slug}
              to={`/activities/${slug}`}
              className="focus-ring inline-flex items-center gap-2 rounded-full border border-line bg-card px-4 py-2.5 text-sm font-medium text-heading shadow-card transition hover:-translate-y-0.5 hover:bg-accent-soft hover:text-accent"
            >
              <Icon className="h-4 w-4 text-accent" aria-hidden="true" />
              {t(key)}
            </Link>
          ))}
        </div>
        {latestActivities.length > 0 ? (
          <ul className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {latestActivities.map((item) => (
              <li key={item.id} className="rounded-md border border-line bg-card p-5 shadow-card">
                <h3 className="font-semibold text-heading">{locale === "ar" ? item.title_ar : item.title_en}</h3>
                {(item.description_en || item.description_ar) && (
                  <p className="mt-2 line-clamp-2 text-sm text-muted">{locale === "ar" ? item.description_ar : item.description_en}</p>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <div className="mt-6">
            <EmptyState title={t("empty.activities")} body={t("state.empty.body")} />
          </div>
        )}
      </Section>

      {/* Events — database-driven; empty database shows an empty state */}
      <Section title={t("nav.events")} dir={dir}>
        {events.length > 0 ? (
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {events.slice(0, 6).map((event) => (
              <li key={event.id} className="rounded-md border border-line bg-card p-5 shadow-card transition hover:-translate-y-1 hover:shadow-soft">
                <p className="text-xs font-medium uppercase tracking-wide text-accent">{event.category}</p>
                <h3 className="mt-2 font-semibold text-heading">{locale === "ar" ? event.title_ar : event.title_en}</h3>
                <p className="mt-2 text-sm text-muted">{event.event_date}{event.event_time ? ` — ${event.event_time}` : ""}</p>
                {event.location ? <p className="mt-1 text-xs text-muted">{event.location}</p> : null}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState icon={<CalendarDays className="h-7 w-7" aria-hidden="true" />} title={t("empty.events")} body={t("state.empty.body")} />
        )}
      </Section>

      {/* Facilities */}
      <Section title={t("item.facilities")} dir={dir}>
        <div className="grid items-center gap-8 lg:grid-cols-[1fr_1.1fr]">
          <img
            {...institutionImage}
            sizes="(min-width: 1024px) 50vw, 100vw"
            alt={settings?.institution_name ?? t("institution.name")}
            className="order-last h-64 w-full rounded-md object-cover shadow-soft md:h-80 lg:order-first"
            loading="lazy"
            decoding="async"
          />
          <ul className="grid content-start gap-3 sm:grid-cols-2">
            {[
              { icon: Building2, key: "item.classrooms", slug: "classrooms" },
              { icon: Building2, key: "item.facilities", slug: "facilities" },
              { icon: GraduationCap, key: "nav.institution", slug: "institution" },
              { icon: Trophy, key: "item.sports", slug: "sports" }
            ].map(({ icon: Icon, key, slug }) => (
              <li key={slug}>
                <Link
                  to={`/activities/${slug}`}
                  className="focus-ring flex items-center gap-3 rounded-md border border-line bg-card p-4 text-sm font-medium text-heading shadow-card transition hover:bg-accent-soft"
                >
                  <Icon className="h-5 w-5 shrink-0 text-accent" aria-hidden="true" />
                  {t(key)}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </Section>

      {/* Statistics — show only if institution has data */}
      <Section title={t("section.stats")} dir={dir}>
        <EmptyState
          title={t("state.empty.title")}
          body={t("state.empty.body")}
        />
      </Section>

      {/* Featured programs */}
      <Section title={t("home.programs")} dir={dir}>
        <div className="grid gap-4 md:grid-cols-3">
          {programs.map(({ titleKey, descKey, to }) => (
            <Link
              key={titleKey}
              to={to}
              className="group focus-ring rounded-md border border-line bg-card p-6 shadow-card transition hover:-translate-y-1 hover:shadow-soft"
            >
              <GraduationCap className="h-7 w-7 text-gold" aria-hidden="true" />
              <h3 className="mt-4 font-semibold text-heading">{t(titleKey)}</h3>
              <p className="mt-2 text-sm text-muted">{t(descKey)}</p>
              <span className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-accent">
                {t("cta.discover")}
                <ArrowUpRight className="h-4 w-4 transition group-hover:translate-x-0.5 group-hover:rtl:-translate-x-0.5 rtl:-scale-x-100" aria-hidden="true" />
              </span>
            </Link>
          ))}
        </div>
      </Section>

      {/* Gallery */}
      <Section title={t("section.gallery")} dir={dir}>
        {galleryImages.length > 0 ? (
          <div className="grid gap-4 md:grid-cols-2">
            {galleryImages.slice(0, 4).map((img) => (
              <button key={img.id} type="button" className="focus-ring group aspect-[16/10] overflow-hidden rounded-md bg-card shadow-card">
                <img src={resolveAssetUrl(img.url)} alt={locale === "ar" ? (img.alt_ar ?? img.caption_ar ?? settings?.institution_name ?? t("institution.name")) : (img.alt_en ?? img.caption_en ?? settings?.institution_name ?? t("institution.name"))} className="h-full w-full object-cover transition duration-500 group-hover:scale-105" loading="lazy" decoding="async" />
              </button>
            ))}
          </div>
        ) : (
          <EmptyState title={t("empty.gallery")} body={t("state.empty.body")} />
        )}
        {galleryImages.length > 0 ? (
          <div className="mt-6 text-center">
            <Link to="/gallery" className="focus-ring inline-flex items-center gap-2 rounded-md border border-line px-5 py-3 font-medium text-heading transition hover:bg-accent-soft">
              {t("nav.gallery")}
              <ArrowUpRight className="h-4 w-4 rtl:-scale-x-100" aria-hidden="true" />
            </Link>
          </div>
        ) : null}
      </Section>

      {/* Call to action */}
      <div dir={dir} className="px-4 pb-20">
        <div className="mx-auto max-w-7xl">
          <div className="relative overflow-hidden rounded-lg bg-cedar px-8 py-14 text-center text-white shadow-soft dark:bg-[#123a34]">
            <img
              {...lifeImage}
              sizes="100vw"
              alt=""
              className="absolute inset-0 h-full w-full object-cover opacity-15"
              loading="lazy"
              decoding="async"
              aria-hidden="true"
            />
            <div className="relative">
              <h2 className="mx-auto max-w-2xl text-3xl font-semibold leading-tight">{t("auth.signUpTitle")}</h2>
              <p className="mx-auto mt-3 max-w-xl text-white/80">{t("home.ctaBody")}</p>
              <div className="mt-8 flex flex-wrap justify-center gap-3">
                <Link to="/register" className="focus-ring rounded-md bg-gold px-6 py-3 font-semibold text-ink transition hover:brightness-105">
                  {t("auth.tab.signUp")}
                </Link>
                <Link to="/login" className="focus-ring rounded-md border border-white/40 px-6 py-3 font-semibold text-white transition hover:bg-white/10">
                  {t("auth.tab.signIn")}
                </Link>
              </div>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
