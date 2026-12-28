import { Section } from "../components/Section";
import { useI18n } from "../contexts/I18nContext";

export function InfoPage({ titleKey, items }: { titleKey: string; items: string[] }) {
  const { t, dir } = useI18n();
  return (
    <Section title={t(titleKey)} dir={dir}>
      <div className="grid gap-4 md:grid-cols-3">
        {items.map((item) => (
          <article key={item} className="rounded-md border border-line bg-card p-5 shadow-card">
            <h3 className="font-semibold text-heading">{t(item)}</h3>
            <p className="mt-3 text-sm text-muted">{t("section.about")}</p>
          </article>
        ))}
      </div>
    </Section>
  );
}
