import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowUpRight,
  Building2,
  CalendarDays,
  GraduationCap,
  Images,
  ScrollText,
  Trophy
} from "lucide-react";
import { Section } from "../components/Section";
import { publicApi, type MediaItem, type PublicActivityItem } from "../api/endpoints";
import { resolveAssetUrl } from "../api/client";
import { schoolCourtyardImage } from "../config/images";
import { useI18n } from "../contexts/I18nContext";

interface CategoryDef {
  slug: string;
  labelKey: string;
  descKey: string;
  icon: typeof Activity;
}

const CATEGORIES: CategoryDef[] = [
  { slug: "institution", labelKey: "nav.institution", descKey: "act.institution.desc", icon: Images },
  { slug: "facilities", labelKey: "item.facilities", descKey: "act.facilities.desc", icon: Building2 },
  { slug: "activities", labelKey: "item.activities", descKey: "act.activities.desc", icon: Activity },
  { slug: "classrooms", labelKey: "item.classrooms", descKey: "act.classrooms.desc", icon: Building2 },
  { slug: "sports", labelKey: "item.sports", descKey: "act.sports.desc", icon: Trophy },
  { slug: "cultural", labelKey: "item.cultural", descKey: "act.cultural.desc", icon: ScrollText },
  { slug: "competitions", labelKey: "item.competitions", descKey: "act.competitions.desc", icon: Trophy },
  { slug: "trips", labelKey: "item.trips", descKey: "act.trips.desc", icon: CalendarDays },
  { slug: "graduation", labelKey: "item.graduation", descKey: "act.graduation.desc", icon: GraduationCap }
];

export function ActivitiesPage() {
  const { t, dir, locale } = useI18n();
  const { category } = useParams();
  const selected = CATEGORIES.find((entry) => entry.slug === category);

  const { data: media = [] } = useQuery<MediaItem[]>({
    queryKey: ["public", "media"],
    queryFn: () => publicApi.media(),
    staleTime: 300_000,
    retry: 1
  });

  const { data: activitiesByCategory = {} } = useQuery<Record<string, PublicActivityItem[]>>({
    queryKey: ["public", "activities"],
    queryFn: publicApi.activities,
    staleTime: 120_000,
    retry: 1
  });

  const categoryMedia = selected
    ? media.filter((m) => m.category.toLowerCase() === selected.slug)
    : [];
  const categoryActivities = selected ? activitiesByCategory[selected.slug] ?? [] : [];

  return (
    <>
      {/* Page hero */}
      <section className="relative overflow-hidden bg-cedar text-white" dir={dir}>
        <img
          {...schoolCourtyardImage}
          sizes="100vw"
          alt=""
          className="absolute inset-0 h-full w-full object-cover opacity-20"
          loading="eager"
          fetchPriority="high"
          decoding="async"
          aria-hidden="true"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-cedar via-cedar/80 to-cedar/40" aria-hidden="true" />
        <div className="relative mx-auto max-w-7xl px-4 py-16 md:py-24">
          <p className="inline-flex rounded bg-white/10 px-3 py-1 text-sm backdrop-blur">{t("section.gallery")}</p>
          <h1 className="mt-4 text-4xl font-semibold leading-tight md:text-5xl">{selected ? t(selected.labelKey) : t("section.activities")}</h1>
          <p className="mt-4 max-w-2xl text-lg text-white/85">{selected ? t(selected.descKey) : t("page.activities.subtitle")}</p>
        </div>
      </section>

      {/* Selected category detail */}
      {selected ? (
        <Section title={t(selected.labelKey)} dir={dir}>
          <div className="rounded-md border border-line bg-card p-6 shadow-card">
            <div className="flex items-start gap-4">
              <span className="inline-flex rounded-md bg-accent-soft p-3 text-accent">
                <selected.icon className="h-7 w-7" aria-hidden="true" />
              </span>
              <div>
                <h3 className="font-semibold text-heading">{t(selected.labelKey)}</h3>
                <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted">{t(selected.descKey)}</p>
              </div>
            </div>
            {categoryMedia.length > 0 ? (
              <div className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-3">
                {categoryMedia.map((img) => (
                  <figure key={img.id} className="overflow-hidden rounded-md border border-line">
                    <img src={resolveAssetUrl(img.url)} alt={locale === "ar" ? (img.alt_ar ?? img.caption_ar ?? t(selected.labelKey)) : (img.alt_en ?? img.caption_en ?? t(selected.labelKey))} className="aspect-[4/3] w-full object-cover" loading="lazy" decoding="async" />
                    {(img.caption_en || img.caption_ar) && (
                      <figcaption className="px-3 py-2 text-xs text-muted">{locale === "ar" ? (img.caption_ar ?? img.caption_en) : (img.caption_en ?? img.caption_ar)}</figcaption>
                    )}
                  </figure>
                ))}
              </div>
            ) : null}
            {categoryActivities.length > 0 ? (
              <ul className="mt-6 grid gap-4 sm:grid-cols-2">
                {categoryActivities.map((item) => (
                  <li key={item.id} className="rounded-md border border-line bg-surface p-5">
                    <h4 className="font-semibold text-heading">{locale === "ar" ? item.title_ar : item.title_en}</h4>
                    {(item.description_en || item.description_ar) && (
                      <p className="mt-2 text-sm text-muted">{locale === "ar" ? item.description_ar : item.description_en}</p>
                    )}
                  </li>
                ))}
              </ul>
            ) : null}
            {categoryMedia.length === 0 && categoryActivities.length === 0 ? (
              <p className="mt-6 rounded-md bg-accent-soft px-4 py-3 text-xs text-muted">{t("state.empty.body")}</p>
            ) : null}
            <div className="mt-5 flex flex-wrap gap-3">
              <Link to="/gallery" className="focus-ring inline-flex items-center gap-2 rounded-md border border-line px-4 py-2 text-sm font-medium text-heading hover:bg-accent-soft">
                {t("nav.gallery")}
                <ArrowUpRight className="h-4 w-4 rtl:-scale-x-100" aria-hidden="true" />
              </Link>
              <Link to="/activities" className="focus-ring inline-flex items-center gap-2 rounded-md border border-line px-4 py-2 text-sm font-medium text-heading hover:bg-accent-soft">
                {t("common.back")}
              </Link>
            </div>
          </div>
        </Section>
      ) : null}

      {/* Category navigation */}
      <Section title={t("page.categories")} dir={dir}>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {CATEGORIES.map((entry) => (
            <Link
              key={entry.slug}
              to={`/activities/${entry.slug}`}
              aria-current={selected?.slug === entry.slug ? "page" : undefined}
              className={`group focus-ring flex flex-col rounded-md border bg-card p-5 shadow-card transition hover:-translate-y-1 hover:shadow-soft ${
                selected?.slug === entry.slug ? "border-accent ring-1 ring-accent" : "border-line"
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="inline-flex rounded-md bg-accent-soft p-2.5 text-accent">
                  <entry.icon className="h-6 w-6" aria-hidden="true" />
                </span>
                <ArrowUpRight className="h-4 w-4 text-muted transition group-hover:text-accent rtl:-scale-x-100" aria-hidden="true" />
              </div>
              <h3 className="mt-4 font-semibold text-heading">{t(entry.labelKey)}</h3>
              <p className="mt-2 line-clamp-2 text-sm text-muted">{t(entry.descKey)}</p>
            </Link>
          ))}
        </div>
      </Section>
    </>
  );
}
