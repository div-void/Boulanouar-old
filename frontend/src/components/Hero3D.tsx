import { Suspense, lazy, useEffect, useState } from "react";
import { ArrowUpRight, Bell, GraduationCap } from "lucide-react";
import { Link } from "react-router-dom";
import { useI18n } from "../contexts/I18nContext";
import { schoolCourtyardImage } from "../config/images";
import { supportsWebGL } from "../utils/webgl";

const HeroScene = lazy(() => import("../three/HeroScene").then((module) => ({ default: module.HeroScene })));

export function Hero3D() {
  const { t, dir } = useI18n();
  // WebGL is a progressive enhancement: desktop browsers with hardware support
  // get the 3D layer; mobile and reduced-motion users keep the fast image hero.
  // The 3D layer is hidden below `md`, so mobile never downloads its chunk.
  const [webgl] = useState(
    () =>
      window.matchMedia("(min-width: 768px)").matches &&
      !window.matchMedia("(prefers-reduced-motion: reduce)").matches &&
      supportsWebGL()
  );
  const [sceneReady, setSceneReady] = useState(false);

  // Defer the decorative three.js chunk until the browser is idle. The hero
  // image and headline paint first; the scene fades in afterwards.
  useEffect(() => {
    if (!webgl) return;
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (connection?.saveData) return;

    let cancelled = false;
    const start = () => {
      if (!cancelled) setSceneReady(true);
    };
    const idleWindow = window as Window & {
      requestIdleCallback?: (callback: () => void, options?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    const usingIdle = typeof idleWindow.requestIdleCallback === "function";
    const handle = usingIdle
      ? idleWindow.requestIdleCallback!(start, { timeout: 2500 })
      : window.setTimeout(start, 1200);

    return () => {
      cancelled = true;
      if (usingIdle) idleWindow.cancelIdleCallback?.(handle);
      else window.clearTimeout(handle);
    };
  }, [webgl]);

  return (
    <section className="relative overflow-hidden bg-mist" dir={dir}>
      <div className="absolute inset-0">
        <img
          src={schoolCourtyardImage.src}
          srcSet={schoolCourtyardImage.srcSet}
          sizes="100vw"
          width={schoolCourtyardImage.width}
          height={schoolCourtyardImage.height}
          alt={t("institution.name")}
          className="h-full w-full object-cover"
          loading="eager"
          fetchPriority="high"
          decoding="async"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-cedar/90 via-cedar/55 to-white/20" aria-hidden="true" />
      </div>

      {/* 3D layer — desktop only (lighter experience on mobile), decorative */}
      {webgl && sceneReady ? (
        <div className="pointer-events-none absolute inset-y-0 end-0 hidden w-1/2 opacity-80 md:block" aria-hidden="true">
          <Suspense fallback={null}>
            <HeroScene />
          </Suspense>
        </div>
      ) : null}

      {/* Headline overlay — always visible */}
      <div className="relative">
        <div className="flex min-h-[76vh] max-w-7xl items-end px-4 pb-14 pt-28">
          <div className={`max-w-3xl text-start text-white`}>
            <p className="mb-4 inline-flex rounded bg-white/12 px-3 py-1 text-sm backdrop-blur">{t("section.welcome")}</p>
            <h1 className="text-4xl font-semibold leading-tight drop-shadow-sm md:text-6xl">{t("institution.name")}</h1>
            <p className="mt-5 max-w-2xl text-lg text-white/86 md:text-xl">{t("institution.tagline")}</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/institution" className="focus-ring inline-flex items-center gap-2 rounded-md bg-gold px-5 py-3 font-semibold text-ink transition hover:brightness-105">
                <ArrowUpRight className="h-5 w-5 rtl:-scale-x-100" aria-hidden="true" />
                {t("cta.discover")}
              </Link>
              <Link to="/activities" className="focus-ring inline-flex items-center gap-2 rounded-md bg-white px-5 py-3 font-semibold text-cedar transition hover:bg-white/90">
                <GraduationCap className="h-5 w-5" aria-hidden="true" />
                {t("section.activities")}
              </Link>
              <Link to="/news" className="focus-ring inline-flex items-center gap-2 rounded-md border border-white/40 px-5 py-3 font-semibold text-white transition hover:bg-white/10">
                <Bell className="h-5 w-5" aria-hidden="true" />
                {t("cta.announcements")}
              </Link>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
