import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Building2, Compass, Eye, HeartHandshake, ScrollText, Target, Trophy } from "lucide-react";
import { Section } from "../components/Section";
import { publicApi, type MediaItem } from "../api/endpoints";
import { resolveAssetUrl } from "../api/client";
import { campusGateImage, schoolCourtyardImage } from "../config/images";
import { useI18n } from "../contexts/I18nContext";

export function InstitutionPage() {
  const { t, dir } = useI18n();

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

  const heroImage = resolveAssetUrl(settings?.hero_image_url);
  const institutionMedia = media.filter((m) => m.category === "Institution");
  const lifeImage = institutionMedia.length > 0 ? { src: resolveAssetUrl(institutionMedia[0].url) } : schoolCourtyardImage;

  const pillars = [
    { icon: Target, titleKey: "page.institution.mission", bodyKey: "page.institution.missionBody" },
    { icon: Eye, titleKey: "page.institution.vision", bodyKey: "page.institution.visionBody" },
    { icon: HeartHandshake, titleKey: "page.institution.values", bodyKey: "page.institution.valuesBody" }
  ];

  const levels = [
    ["level.middle_first", "/middle-school"],
    ["level.middle_second", "/middle-school"],
    ["level.middle_third", "/middle-school"],
    ["level.common_core", "/high-school"],
    ["level.baccalaureate_first", "/high-school"],
    ["level.baccalaureate_second", "/high-school"]
  ] as const;

  const environment = [
    { labelKey: "item.classrooms", to: "/activities/classrooms", icon: Building2 },
    { labelKey: "item.facilities", to: "/activities/facilities", icon: Building2 },
    { labelKey: "section.activities", to: "/activities", icon: Trophy },
    { labelKey: "item.cultural", to: "/activities/cultural", icon: ScrollText }
  ] as const;

  return (
    <>
      {/* Page hero */}
      <section className="relative overflow-hidden bg-cedar text-white" dir={dir}>
        {heroImage ? (
          <img
            src={heroImage}
            alt=""
            className="absolute inset-0 h-full w-full object-cover opacity-25"
            loading="eager"
            fetchPriority="high"
            decoding="async"
            aria-hidden="true"
          />
        ) : (
          <img
            {...campusGateImage}
            sizes="100vw"
            alt=""
            className="absolute inset-0 h-full w-full object-cover opacity-25"
            loading="eager"
            fetchPriority="high"
            decoding="async"
            aria-hidden="true"
          />
        )}
        <div className="absolute inset-0 bg-gradient-to-t from-cedar via-cedar/80 to-cedar/40" aria-hidden="true" />
        <div className="relative mx-auto max-w-7xl px-4 py-20 md:py-28">
          <p className="inline-flex rounded bg-white/10 px-3 py-1 text-sm backdrop-blur">{t("nav.about")}</p>
          <h1 className="mt-4 max-w-3xl text-4xl font-semibold leading-tight md:text-5xl">{settings?.institution_name ?? t("institution.name")}</h1>
          <p className="mt-4 max-w-2xl text-lg text-white/85">{settings?.tagline ?? t("institution.tagline")}</p>
        </div>
      </section>

      {/* Mission / Vision / Values */}
      <Section title={t("page.institution.pillars")} dir={dir}>
        <div className="grid gap-4 md:grid-cols-3">
          {pillars.map(({ icon: Icon, titleKey, bodyKey }) => (
            <article key={titleKey} className="rounded-md border border-line bg-card p-6 shadow-card transition hover:-translate-y-1 hover:shadow-soft">
              <span className="inline-flex rounded-md bg-accent-soft p-2.5 text-accent">
                <Icon className="h-6 w-6" aria-hidden="true" />
              </span>
              <h3 className="mt-4 font-semibold text-heading">{t(titleKey)}</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted">{t(bodyKey)}</p>
            </article>
          ))}
        </div>
      </Section>

      {/* Educational levels */}
      <Section title={t("section.levels")} dir={dir}>
        <p className="-mt-4 mb-8 max-w-2xl text-sm text-muted">{t("home.levelsDesc")}</p>
        <div id="departments" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {levels.map(([key, to]) => (
            <Link
              key={key}
              to={to}
              className="group focus-ring flex items-center justify-between gap-3 rounded-md border border-line bg-card p-5 shadow-card transition hover:-translate-y-1 hover:shadow-soft"
            >
              <div>
                <Compass className="h-5 w-5 text-gold" aria-hidden="true" />
                <h3 className="mt-3 font-semibold text-heading">{t(key)}</h3>
              </div>
              <ArrowUpRight className="h-5 w-5 shrink-0 text-muted transition group-hover:text-accent rtl:-scale-x-100" aria-hidden="true" />
            </Link>
          ))}
        </div>
      </Section>

      {/* Environment / facilities */}
      <Section title={t("page.institution.environment")} dir={dir}>
        <div className="grid gap-6 lg:grid-cols-[1.1fr_1fr]">
          <img
            {...lifeImage}
            sizes="(min-width: 1024px) 50vw, 100vw"
            alt={settings?.institution_name ?? t("institution.name")}
            className="h-72 w-full rounded-md object-cover shadow-soft md:h-80"
            loading="lazy"
            decoding="async"
          />
          <ul className="grid content-start gap-3 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
            {environment.map(({ labelKey, to, icon: Icon }) => (
              <li key={labelKey}>
                <Link
                  to={to}
                  className="focus-ring flex items-center gap-3 rounded-md border border-line bg-card p-4 text-sm font-medium text-heading shadow-card transition hover:bg-accent-soft"
                >
                  <Icon className="h-5 w-5 shrink-0 text-accent" aria-hidden="true" />
                  {t(labelKey)}
                  <ArrowUpRight className="ms-auto h-4 w-4 text-muted rtl:-scale-x-100" aria-hidden="true" />
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </Section>

      {/* Contact CTA */}
      <Section title={t("page.institution.contactTitle")} dir={dir}>
        <div className="flex flex-col items-start justify-between gap-6 rounded-lg border border-line bg-card p-8 shadow-card md:flex-row md:items-center">
          <div>
            <h3 className="text-xl font-semibold text-heading">{t("auth.signUpTitle")}</h3>
            <p className="mt-2 max-w-xl text-sm text-muted">{t("page.institution.contactBody")}</p>
          </div>
          <div className="flex shrink-0 flex-wrap gap-3">
            <Link to="/contact" className="focus-ring inline-flex items-center gap-2 rounded-md bg-cedar px-5 py-3 font-medium text-white dark:bg-accent dark:text-[#0d1512]">
              {t("nav.contact")}
            </Link>
            <Link to="/register" className="focus-ring inline-flex items-center gap-2 rounded-md border border-line px-5 py-3 font-medium text-heading hover:bg-accent-soft">
              {t("auth.tab.signUp")}
            </Link>
          </div>
        </div>
      </Section>
    </>
  );
}
