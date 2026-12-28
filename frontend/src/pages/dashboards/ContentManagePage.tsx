import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarPlus, ImagePlus, Megaphone, Newspaper, Plus, Trash2, Trophy } from "lucide-react";
import { contentApi, mediaApi, type ContentEventPayload } from "../../api/endpoints";
import { resolveAssetUrl } from "../../api/client";
import { PageHeader } from "./shared";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Field, Input, Select, Textarea } from "../../components/ui/Input";
import { Modal } from "../../components/ui/Modal";
import { EmptyState, ErrorState } from "../../components/ui/States";
import { StatusBadge } from "../../components/ui/Badge";
import { useI18n } from "../../contexts/I18nContext";
import { useToast } from "../../contexts/ToastContext";

type Section = "events" | "news" | "announcements" | "activities" | "media";

export function ContentManagePage({ section }: { section: Section }) {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [modal, setModal] = useState<null | "event" | "news" | "announcement" | "activity" | "upload">(null);

  const eventsQuery = useQuery({ queryKey: ["content", "events"], queryFn: contentApi.listEvents, enabled: section === "events", retry: 1 });
  const newsQuery = useQuery({ queryKey: ["content", "news"], queryFn: contentApi.listNews, enabled: section === "news", retry: 1 });
  const announcementsQuery = useQuery({ queryKey: ["content", "announcements"], queryFn: contentApi.listAnnouncements, enabled: section === "announcements", retry: 1 });
  const activitiesQuery = useQuery({ queryKey: ["content", "activities"], queryFn: contentApi.listActivities, enabled: section === "activities", retry: 1 });
  const mediaQuery = useQuery({ queryKey: ["content", "media"], queryFn: mediaApi.list, enabled: section === "media", retry: 1 });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["content"] });
    queryClient.invalidateQueries({ queryKey: ["public"] });
  };

  const publishEvent = useMutation({
    mutationFn: (id: string) => contentApi.publishEvent(id),
    onSuccess: () => {
      invalidate();
      toast(t("content.published"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });
  const unpublishEvent = useMutation({
    mutationFn: (id: string) => contentApi.unpublishEvent(id),
    onSuccess: () => {
      invalidate();
      toast(t("content.unpublished"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  const title = t(`content.${section}`);

  const isLoading =
    (section === "events" && eventsQuery.isLoading) ||
    (section === "news" && newsQuery.isLoading) ||
    (section === "announcements" && announcementsQuery.isLoading) ||
    (section === "activities" && activitiesQuery.isLoading) ||
    (section === "media" && mediaQuery.isLoading);

  return (
    <>
      <PageHeader
        title={title}
        action={
          <Button
            size="sm"
            icon={<Plus className="h-4 w-4" />}
            onClick={() => setModal(section === "media" ? "upload" : section === "events" ? "event" : section === "news" ? "news" : section === "announcements" ? "announcement" : "activity")}
          >
            {t("content.create")}
          </Button>
        }
      />

      <Card>
        {section === "events" ? (
          <EventsTable rows={eventsQuery.data ?? []} loading={isLoading} error={eventsQuery.isError} onRetry={() => eventsQuery.refetch()} onPublish={(id) => publishEvent.mutate(id)} onUnpublish={(id) => unpublishEvent.mutate(id)} />
        ) : section === "news" ? (
          <SimpleList rows={(newsQuery.data ?? []).map((row) => ({ id: row.id, title: locale === "ar" ? row.title_ar : row.title_en, meta: row.category === "Academic" ? t("content.category.academic") : row.category, status: row.status }))} loading={isLoading} error={newsQuery.isError} onRetry={() => newsQuery.refetch()} emptyKey="empty.news" />
        ) : section === "announcements" ? (
          <SimpleList rows={(announcementsQuery.data ?? []).map((row) => ({ id: row.id, title: locale === "ar" ? row.title_ar : row.title_en, meta: row.target_role ? t(`roles.${row.target_role}`) : t("content.target.all"), status: row.status }))} loading={isLoading} error={announcementsQuery.isError} onRetry={() => announcementsQuery.refetch()} emptyKey="empty.announcements" />
        ) : section === "activities" ? (
          <SimpleList rows={(activitiesQuery.data ?? []).map((row) => ({ id: row.id, title: locale === "ar" ? row.title_ar : row.title_en, meta: row.category ? t(`item.${row.category}`) : "", status: row.status }))} loading={isLoading} error={activitiesQuery.isError} onRetry={() => activitiesQuery.refetch()} emptyKey="empty.activities" />
        ) : (
          <MediaManage loading={isLoading} error={mediaQuery.isError} rows={mediaQuery.data ?? []} onRetry={() => mediaQuery.refetch()} onChanged={invalidate} />
        )}
      </Card>

      {modal ? (
        <CreateModal
          kind={modal}
          onClose={() => setModal(null)}
          onCreated={() => {
            setModal(null);
            invalidate();
            toast(t("content.created"), "success");
          }}
        />
      ) : null}
    </>
  );
}

function EventsTable({
  rows,
  loading,
  error,
  onRetry,
  onPublish,
  onUnpublish
}: {
  rows: Array<{ id: string; title_en: string; title_ar: string; event_date: string; location: string | null; category: string; status: string }>;
  loading: boolean;
  error: boolean;
  onRetry: () => void;
  onPublish: (id: string) => void;
  onUnpublish: (id: string) => void;
}) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const remove = useMutation({
    mutationFn: (id: string) => contentApi.deleteEvent(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["content"] });
      queryClient.invalidateQueries({ queryKey: ["public"] });
      toast(t("content.deleted"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  if (error) return <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={onRetry} />;
  if (loading) return <div className="p-5 text-sm text-muted">{t("common.loading")}</div>;
  if (rows.length === 0) return <EmptyState icon={<CalendarPlus className="h-7 w-7" aria-hidden="true" />} title={t("empty.events")} body={t("content.emptyHint")} />;

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line text-start text-xs uppercase tracking-wide text-muted">
            <th className="px-5 py-3 text-start font-medium">{t("column.title")}</th>
            <th className="px-5 py-3 text-start font-medium">{t("column.date")}</th>
            <th className="px-5 py-3 text-start font-medium">{t("column.location")}</th>
            <th className="px-5 py-3 text-start font-medium">{t("column.status")}</th>
            <th className="px-5 py-3 text-end font-medium">{t("column.action")}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line/60">
          {rows.map((row) => (
            <tr key={row.id}>
              <td className="px-5 py-3 font-medium text-heading">{locale === "ar" ? row.title_ar : row.title_en}</td>
              <td className="px-5 py-3 text-muted">{row.event_date}</td>
              <td className="px-5 py-3 text-muted">{row.location ?? "—"}</td>
              <td className="px-5 py-3"><StatusBadge status={t(`status.${row.status}`)} /></td>
              <td className="px-5 py-3">
                <div className="flex justify-end gap-2">
                  {row.status === "published" ? (
                    <Button variant="outline" size="sm" onClick={() => onUnpublish(row.id)}>{t("content.unpublish")}</Button>
                  ) : (
                    <Button variant="outline" size="sm" onClick={() => onPublish(row.id)}>{t("content.publish")}</Button>
                  )}
                  <Button variant="danger" size="sm" icon={<Trash2 className="h-4 w-4" />} onClick={() => remove.mutate(row.id)} aria-label={t("content.delete")}>
                    {t("content.delete")}
                  </Button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SimpleList({
  rows,
  loading,
  error,
  onRetry,
  emptyKey
}: {
  rows: Array<{ id: string; title: string; meta: string; status: string }>;
  loading: boolean;
  error: boolean;
  onRetry: () => void;
  emptyKey: string;
}) {
  const { t } = useI18n();
  if (error) return <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={onRetry} />;
  if (loading) return <div className="p-5 text-sm text-muted">{t("common.loading")}</div>;
  if (rows.length === 0) return <EmptyState title={t(emptyKey)} body={t("content.emptyHint")} />;
  return (
    <ul className="divide-y divide-line/60">
      {rows.map((row) => (
        <li key={row.id} className="flex items-center justify-between gap-4 px-5 py-4">
          <div className="min-w-0">
            <p className="truncate font-medium text-heading">{row.title}</p>
            {row.meta ? <p className="mt-0.5 text-xs text-muted">{row.meta}</p> : null}
          </div>
          <StatusBadge status={t(`status.${row.status}`)} />
        </li>
      ))}
    </ul>
  );
}

function MediaManage({
  rows,
  loading,
  error,
  onRetry,
  onChanged
}: {
  rows: Array<{ id: string; url: string; filename: string; category: string; caption_en: string | null; caption_ar: string | null; is_hero: boolean; is_featured: boolean; published: boolean }>;
  loading: boolean;
  error: boolean;
  onRetry: () => void;
  onChanged: () => void;
}) {
  const { t, locale } = useI18n();
  const { toast } = useToast();
  const unpublish = useMutation({
    mutationFn: (id: string) => mediaApi.unpublish(id),
    onSuccess: () => {
      onChanged();
      toast(t("content.unpublished"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });
  const publish = useMutation({
    mutationFn: (id: string) => mediaApi.publish(id),
    onSuccess: () => {
      onChanged();
      toast(t("content.published"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });
  const remove = useMutation({
    mutationFn: (id: string) => mediaApi.remove(id),
    onSuccess: () => {
      onChanged();
      toast(t("content.deleted"), "success");
    },
    onError: () => toast(t("state.error.body"), "error")
  });

  if (error) return <ErrorState title={t("state.error.title")} body={t("state.error.body")} onRetry={onRetry} />;
  if (loading) return <div className="p-5 text-sm text-muted">{t("common.loading")}</div>;
  if (rows.length === 0) return <EmptyState icon={<ImagePlus className="h-7 w-7" aria-hidden="true" />} title={t("empty.gallery")} body={t("content.emptyHint")} />;

  return (
    <ul className="grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-3">
      {rows.map((row) => (
        <li key={row.id} className="overflow-hidden rounded-md border border-line bg-surface shadow-card">
          <img src={resolveAssetUrl(row.url)} alt={locale === "ar" ? (row.caption_ar ?? row.filename) : (row.caption_en ?? row.filename)} className="aspect-[4/3] w-full object-cover" loading="lazy" decoding="async" />
          <div className="p-3">
            <p className="truncate text-sm font-medium text-heading">{locale === "ar" ? (row.caption_ar ?? row.caption_en ?? row.filename) : (row.caption_en ?? row.caption_ar ?? row.filename)}</p>
            <p className="mt-0.5 text-xs text-muted">{row.category}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {row.published ? (
                <Button variant="outline" size="sm" onClick={() => unpublish.mutate(row.id)}>{t("content.unpublish")}</Button>
              ) : (
                <Button variant="outline" size="sm" onClick={() => publish.mutate(row.id)}>{t("content.publish")}</Button>
              )}
              <Button variant="danger" size="sm" icon={<Trash2 className="h-4 w-4" />} onClick={() => remove.mutate(row.id)} aria-label={t("content.delete")}>
                {t("content.delete")}
              </Button>
            </div>
          </div>
        </li>
      ))}
    </ul>
  );
}

function CreateModal({ kind, onClose, onCreated }: { kind: "event" | "news" | "announcement" | "activity" | "upload"; onClose: () => void; onCreated: () => void }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    title_en: "",
    title_ar: "",
    description_en: "",
    description_ar: "",
    body_en: "",
    body_ar: "",
    category: "Academic",
    slug: "",
    event_date: "",
    event_time: "",
    location: "",
    status: "published",
    target_role: "ALL",
    activity_category: "Sports"
  });
  const [file, setFile] = useState<File | null>(null);
  const [uploadMeta, setUploadMeta] = useState({ category: "Gallery", caption_en: "", caption_ar: "" });

  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      if (kind === "event") {
        const payload: ContentEventPayload = {
          title_en: form.title_en,
          title_ar: form.title_ar,
          description_en: form.description_en || null,
          description_ar: form.description_ar || null,
          event_date: form.event_date,
          event_time: form.event_time || null,
          location: form.location || null,
          category: form.category,
          status: form.status
        };
        await contentApi.createEvent(payload);
      } else if (kind === "news") {
        await contentApi.createNews({
          slug: form.slug,
          title_en: form.title_en,
          title_ar: form.title_ar,
          body_en: form.body_en,
          body_ar: form.body_ar,
          category: form.category,
          status: form.status
        });
      } else if (kind === "announcement") {
        await contentApi.createAnnouncement({
          title_en: form.title_en,
          title_ar: form.title_ar,
          body_en: form.body_en,
          body_ar: form.body_ar,
          status: form.status,
          target_role: form.target_role === "ALL" ? null : form.target_role
        });
      } else if (kind === "activity") {
        await contentApi.createActivity({
          title_en: form.title_en,
          title_ar: form.title_ar,
          description_en: form.description_en || null,
          description_ar: form.description_ar || null,
          category: form.activity_category
        });
      } else if (kind === "upload") {
        if (!file) {
          setError(t("form.required"));
          setBusy(false);
          return;
        }
        await mediaApi.upload(file, uploadMeta);
      }
      onCreated();
    } catch {
      setError(t("state.error.body"));
    } finally {
      setBusy(false);
    }
  }

  const icons = { event: CalendarPlus, news: Newspaper, announcement: Megaphone, activity: Trophy, upload: ImagePlus };
  const Icon = icons[kind];

  return (
    <Modal open onClose={onClose} title={t(`content.create${kind.charAt(0).toUpperCase()}${kind.slice(1)}`)}>
      <div className="space-y-4">
        {kind === "upload" ? (
          <>
            <Field label={t("content.file")} htmlFor="upload-file">
              <input
                id="upload-file"
                type="file"
                accept="image/jpeg,image/png,image/webp,image/gif"
                className="focus-ring w-full rounded-md border border-line bg-surface px-3 py-2 text-sm"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
            </Field>
            <Field label={t("content.category")} htmlFor="upload-category">
              <Input id="upload-category" value={uploadMeta.category} onChange={(event) => setUploadMeta((m) => ({ ...m, category: event.target.value }))} />
            </Field>
            <Field label={`${t("content.caption")} ${t("content.lang.en")}`} htmlFor="upload-caption-en">
              <Input id="upload-caption-en" value={uploadMeta.caption_en} onChange={(event) => setUploadMeta((m) => ({ ...m, caption_en: event.target.value }))} />
            </Field>
            <Field label={`${t("content.caption")} ${t("content.lang.ar")}`} htmlFor="upload-caption-ar">
              <Input id="upload-caption-ar" dir="rtl" value={uploadMeta.caption_ar} onChange={(event) => setUploadMeta((m) => ({ ...m, caption_ar: event.target.value }))} />
            </Field>
          </>
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={`${t("column.title")} ${t("content.lang.en")}`} htmlFor="content-title-en">
                <Input id="content-title-en" value={form.title_en} onChange={set("title_en")} />
              </Field>
              <Field label={`${t("column.title")} ${t("content.lang.ar")}`} htmlFor="content-title-ar">
                <Input id="content-title-ar" dir="rtl" value={form.title_ar} onChange={set("title_ar")} />
              </Field>
            </div>
            {kind === "news" ? (
              <Field label={t("content.slug")} htmlFor="content-slug" hint={t("content.slugHint")}>
                <Input id="content-slug" value={form.slug} onChange={set("slug")} />
              </Field>
            ) : null}
            {kind === "event" ? (
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label={t("column.date")} htmlFor="content-date">
                  <Input id="content-date" type="date" value={form.event_date} onChange={set("event_date")} />
                </Field>
                <Field label={t("column.time")} htmlFor="content-time">
                  <Input id="content-time" type="time" value={form.event_time} onChange={set("event_time")} />
                </Field>
                <Field label={t("column.location")} htmlFor="content-location">
                  <Input id="content-location" value={form.location} onChange={set("location")} />
                </Field>
                <Field label={t("content.category")} htmlFor="content-category">
                  <Input id="content-category" value={form.category} onChange={set("category")} />
                </Field>
              </div>
            ) : null}
            {kind === "activity" ? (
              <Field label={t("content.category")} htmlFor="content-activity-category">
                <Select id="content-activity-category" value={form.activity_category} onChange={set("activity_category")}>
                  {[["Sports", "item.sports"], ["Cultural", "item.cultural"], ["Competitions", "item.competitions"], ["Trips", "item.trips"], ["Graduation", "item.graduation"]].map(([value, key]) => (
                    <option key={value} value={value}>{t(key)}</option>
                  ))}
                </Select>
              </Field>
            ) : null}
            {kind === "announcement" ? (
              <Field label={t("content.target")} htmlFor="content-target">
                <Select id="content-target" value={form.target_role} onChange={set("target_role")}>
                  {[["ALL", "content.target.all"], ["USER", "roles.USER"], ["STUDENT", "roles.STUDENT"], ["PARENT", "roles.PARENT"], ["TEACHER", "roles.TEACHER"], ["ADMIN", "roles.MANAGER"]].map(([value, key]) => (
                    <option key={value} value={value}>{t(key)}</option>
                  ))}
                </Select>
              </Field>
            ) : null}
            {kind === "news" || kind === "announcement" ? (
              <div className="grid gap-4">
                <Field label={`${t("content.body")} ${t("content.lang.en")}`} htmlFor="content-body-en">
                  <Textarea id="content-body-en" rows={4} value={form.body_en} onChange={set("body_en")} />
                </Field>
                <Field label={`${t("content.body")} ${t("content.lang.ar")}`} htmlFor="content-body-ar">
                  <Textarea id="content-body-ar" dir="rtl" rows={4} value={form.body_ar} onChange={set("body_ar")} />
                </Field>
              </div>
            ) : (
              <div className="grid gap-4">
                <Field label={`${t("content.description")} ${t("content.lang.en")}`} htmlFor="content-desc-en">
                  <Textarea id="content-desc-en" rows={3} value={form.description_en} onChange={set("description_en")} />
                </Field>
                <Field label={`${t("content.description")} ${t("content.lang.ar")}`} htmlFor="content-desc-ar">
                  <Textarea id="content-desc-ar" dir="rtl" rows={3} value={form.description_ar} onChange={set("description_ar")} />
                </Field>
              </div>
            )}
            {kind !== "activity" ? (
              <Field label={t("column.status")} htmlFor="content-status">
                <Select id="content-status" value={form.status} onChange={set("status")}>
                  <option value="published">{t("status.published")}</option>
                  <option value="draft">{t("status.draft")}</option>
                </Select>
              </Field>
            ) : null}
          </>
        )}
        {error ? <p role="alert" className="text-sm text-clay">{error}</p> : null}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={busy} icon={<Icon className="h-4 w-4" />} onClick={() => void submit()}>{t("common.save")}</Button>
        </div>
      </div>
    </Modal>
  );
}
