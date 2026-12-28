"""Content management: events, news, announcements, activities.

RBAC:
  - Read endpoints: SUPER_ADMIN + ADMIN (managers manage institutional content).
  - Write endpoints: SUPER_ADMIN + ADMIN.
  - The public site reads only `published` rows through /api/public.py.

All mutations are audit-logged. No fake data is ever returned — an empty
database produces empty lists.
"""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services.common import record_audit
from app.api.services.lists import _activity_slug
from app.db.session import get_db
from app.models import (
    Activity,
    ActivityCategory,
    Announcement,
    Event,
    News,
    RoleName,
    User,
)

router = APIRouter(prefix="/content", tags=["content"])

CONTENT_ROLES = (RoleName.SUPER_ADMIN, RoleName.ADMIN)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class EventIn(BaseModel):
    title_en: str = Field(min_length=2, max_length=180)
    title_ar: str = Field(min_length=2, max_length=180)
    description_en: str | None = None
    description_ar: str | None = None
    event_date: str  # ISO date
    event_time: str | None = None  # HH:MM
    location: str | None = Field(default=None, max_length=180)
    category: str = Field(min_length=2, max_length=80)
    status: str = Field(default="draft", pattern="^(draft|published|cancelled)$")


class NewsIn(BaseModel):
    slug: str = Field(min_length=2, max_length=180, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title_en: str = Field(min_length=2, max_length=180)
    title_ar: str = Field(min_length=2, max_length=180)
    body_en: str = Field(min_length=2)
    body_ar: str = Field(min_length=2)
    category: str = Field(min_length=2, max_length=80)
    status: str = Field(default="draft", pattern="^(draft|published)$")


class AnnouncementIn(BaseModel):
    title_en: str = Field(min_length=2, max_length=180)
    title_ar: str = Field(min_length=2, max_length=180)
    body_en: str = Field(min_length=2)
    body_ar: str = Field(min_length=2)
    status: str = Field(default="draft", pattern="^(draft|published)$")
    target_role: str | None = Field(default=None, pattern="^(ALL|USER|STUDENT|PARENT|TEACHER|ADMIN|SUPER_ADMIN)$")


class ActivityIn(BaseModel):
    title_en: str = Field(min_length=2, max_length=180)
    title_ar: str = Field(min_length=2, max_length=180)
    description_en: str | None = None
    description_ar: str | None = None
    category: str = Field(min_length=2, max_length=120)  # activity category name_en
    # NOTE: activities have no publication status — the activities table has
    # no status column and activities are always publicly visible. A status
    # field is intentionally NOT accepted here.


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_date(value: str):
    from datetime import date

    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="event_date must be an ISO date (YYYY-MM-DD)") from exc


def _parse_time(value: str | None):
    from datetime import time

    if value is None:
        return None
    try:
        return time.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="event_time must be HH:MM") from exc


def _set_publish(row, publish: bool):
    if publish:
        if not hasattr(row, "published_at") or row.published_at is None:
            row.published_at = datetime.now(timezone.utc)
        row.status = "published"
    else:
        row.status = "draft"
    return row


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------

@router.get("/events", response_model=list[dict])
def list_events(
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(Event).order_by(Event.event_date.asc()).limit(200)).all()
    return [
        {
            "id": str(row.id),
            "title_en": row.title_en,
            "title_ar": row.title_ar,
            "event_date": row.event_date.isoformat(),
            "location": row.location,
            "category": row.category,
            "status": row.status,
        }
        for row in rows
    ]


@router.post("/events", response_model=dict, status_code=status.HTTP_201_CREATED)
def create_event(
    payload: EventIn,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    event = Event(
        title_en=payload.title_en,
        title_ar=payload.title_ar,
        description_en=payload.description_en,
        description_ar=payload.description_ar,
        event_date=_parse_date(payload.event_date),
        event_time=_parse_time(payload.event_time),
        location=payload.location,
        category=payload.category,
        status=payload.status,
    )
    db.add(event)
    db.flush()
    record_audit(db, actor, "content.event_created", "event", str(event.id))
    db.commit()
    return {"id": str(event.id), "status": event.status}


@router.patch("/events/{event_id}", response_model=dict)
def update_event(
    event_id: UUID,
    payload: EventIn,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    event.title_en = payload.title_en
    event.title_ar = payload.title_ar
    event.description_en = payload.description_en
    event.description_ar = payload.description_ar
    event.event_date = _parse_date(payload.event_date)
    event.event_time = _parse_time(payload.event_time)
    event.location = payload.location
    event.category = payload.category
    if payload.status != event.status:
        if payload.status == "published":
            _set_publish(event, True)
        else:
            event.status = payload.status
    db.add(event)
    record_audit(db, actor, "content.event_updated", "event", str(event.id))
    db.commit()
    return {"id": str(event.id), "status": event.status}


@router.post("/events/{event_id}/publish", response_model=dict)
def publish_event(
    event_id: UUID,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    _set_publish(event, True)
    db.add(event)
    record_audit(db, actor, "content.event_published", "event", str(event.id))
    db.commit()
    return {"id": str(event.id), "status": event.status}


@router.post("/events/{event_id}/unpublish", response_model=dict)
def unpublish_event(
    event_id: UUID,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    _set_publish(event, False)
    db.add(event)
    record_audit(db, actor, "content.event_unpublished", "event", str(event.id))
    db.commit()
    return {"id": str(event.id), "status": event.status}


@router.delete("/events/{event_id}")
def delete_event(
    event_id: UUID,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    record_audit(db, actor, "content.event_deleted", "event", str(event.id))
    db.delete(event)
    db.commit()
    return {"detail": "deleted"}


# ---------------------------------------------------------------------------
# News
# ---------------------------------------------------------------------------

@router.get("/news", response_model=list[dict])
def list_news(
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(News).order_by(News.created_at.desc()).limit(200)).all()
    return [
        {"id": str(row.id), "title_en": row.title_en, "title_ar": row.title_ar, "category": row.category, "status": row.status, "published_at": row.published_at.isoformat() if row.published_at else None}
        for row in rows
    ]


@router.post("/news", response_model=dict, status_code=status.HTTP_201_CREATED)
def create_news(
    payload: NewsIn,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    if db.scalar(select(News).where(News.slug == payload.slug)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A news item with this slug already exists")
    news = News(
        slug=payload.slug,
        title_en=payload.title_en,
        title_ar=payload.title_ar,
        body_en=payload.body_en,
        body_ar=payload.body_ar,
        category=payload.category,
        status=payload.status,
        author_id=actor.id,
    )
    if payload.status == "published":
        news.published_at = datetime.now(timezone.utc)
    db.add(news)
    db.flush()
    record_audit(db, actor, "content.news_created", "news", str(news.id))
    db.commit()
    return {"id": str(news.id), "status": news.status}


@router.delete("/news/{news_id}")
def delete_news(
    news_id: UUID,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    row = db.get(News, news_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="News not found")
    record_audit(db, actor, "content.news_deleted", "news", str(row.id))
    db.delete(row)
    db.commit()
    return {"detail": "deleted"}


# ---------------------------------------------------------------------------
# Announcements
# ---------------------------------------------------------------------------

@router.get("/announcements", response_model=list[dict])
def list_announcements(
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(Announcement).order_by(Announcement.created_at.desc()).limit(200)).all()
    return [
        {"id": str(row.id), "title_en": row.title_en, "title_ar": row.title_ar, "target_role": row.target_role, "status": row.status, "published_at": row.published_at.isoformat() if row.published_at else None}
        for row in rows
    ]


@router.post("/announcements", response_model=dict, status_code=status.HTTP_201_CREATED)
def create_announcement(
    payload: AnnouncementIn,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    row = Announcement(
        title_en=payload.title_en,
        title_ar=payload.title_ar,
        body_en=payload.body_en,
        body_ar=payload.body_ar,
        status=payload.status,
        target_role=None if payload.target_role in (None, "ALL") else payload.target_role,
    )
    if payload.status == "published":
        row.published_at = datetime.now(timezone.utc)
    db.add(row)
    db.flush()
    record_audit(db, actor, "content.announcement_created", "announcement", str(row.id))
    db.commit()
    return {"id": str(row.id), "status": row.status}


@router.delete("/announcements/{announcement_id}")
def delete_announcement(
    announcement_id: UUID,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    row = db.get(Announcement, announcement_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")
    record_audit(db, actor, "content.announcement_deleted", "announcement", str(row.id))
    db.delete(row)
    db.commit()
    return {"detail": "deleted"}


# ---------------------------------------------------------------------------
# Activities
# ---------------------------------------------------------------------------

@router.get("/activities", response_model=list[dict])
def list_activities(
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(Activity).order_by(Activity.created_at.desc()).limit(300)).all()
    return [
        {
            "id": str(row.id),
            "title_en": row.title_en,
            "title_ar": row.title_ar,
            # Slug (not the English display name) so every client can
            # localize through the item.* keys.
            "category": _activity_slug(row.category.name_en if row.category else None),
            "status": getattr(row, "status", "published"),
        }
        for row in rows
    ]


@router.post("/activities", response_model=dict, status_code=status.HTTP_201_CREATED)
def create_activity(
    payload: ActivityIn,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    category = db.scalar(select(ActivityCategory).where(ActivityCategory.name_en == payload.category))
    if not category:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown activity category")
    row = Activity(
        title_en=payload.title_en,
        title_ar=payload.title_ar,
        description_en=payload.description_en,
        description_ar=payload.description_ar,
        category_id=category.id,
    )
    db.add(row)
    db.flush()
    record_audit(db, actor, "content.activity_created", "activity", str(row.id))
    db.commit()
    return {"id": str(row.id)}


@router.delete("/activities/{activity_id}")
def delete_activity(
    activity_id: UUID,
    actor: User = Depends(require_roles(*CONTENT_ROLES)),
    db: Session = Depends(get_db),
):
    row = db.get(Activity, activity_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")
    record_audit(db, actor, "content.activity_deleted", "activity", str(row.id))
    db.delete(row)
    db.commit()
    return {"detail": "deleted"}
