from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import Activity, ActivityCategory, Announcement, ContactMessage, EducationLevel, Event, MediaFile, News, RegistrationRequest, RoleName, SiteSettings, Subject
from app.schemas import ContactCreate, RegistrationCreate

router = APIRouter(tags=["public"])


class SubjectOut(BaseModel):
    id: str
    name_en: str
    name_ar: str
    code: str


@router.get("/subjects", response_model=list[SubjectOut])
def subjects(db: Session = Depends(get_db)) -> list[SubjectOut]:
    """Canonical subject taxonomy — powers the teacher-registration
    specialization dropdown and any public subject pickers."""
    return [
        SubjectOut(id=str(s.id), name_en=s.name_en, name_ar=s.name_ar, code=s.code or "")
        for s in db.scalars(select(Subject).order_by(Subject.name_en)).all()
    ]


class FormSubmissionCreate(BaseModel):
    student_first_name: str = Field(min_length=2, max_length=90)
    student_last_name: str = Field(min_length=2, max_length=90)
    date_of_birth: date | None = None
    age: int | None = Field(default=None, ge=3, le=100)
    parent_full_name: str = Field(min_length=2, max_length=180)
    parent_contact: str = Field(min_length=5, max_length=255)
    academic_level: str = Field(min_length=2, max_length=120)


@router.get("/settings")
def settings(db: Session = Depends(get_db)):
    return db.scalars(select(SiteSettings)).first()


class SiteSettingsUpdate(BaseModel):
    """Editable institution identity fields. All inputs are length-capped and
    stripped server-side; unknown fields are ignored by Pydantic."""

    institution_name: str | None = Field(default=None, min_length=2, max_length=180)
    tagline: str | None = Field(default=None, max_length=255)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=2000)
    opening_hours: str | None = Field(default=None, max_length=255)
    instagram_url: str | None = Field(default=None, max_length=500)
    instagram_username: str | None = Field(default=None, max_length=80)
    github_url: str | None = Field(default=None, max_length=500)
    github_username: str | None = Field(default=None, max_length=80)
    facebook_url: str | None = Field(default=None, max_length=500)
    youtube_url: str | None = Field(default=None, max_length=500)


@router.patch("/settings", response_model=dict)
def update_settings(
    payload: SiteSettingsUpdate,
    actor=Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    """Update the institution identity settings (admin-only). Only the fields
    present in the payload are changed — theme, images and unrelated settings
    are never touched."""
    from app.api.services.common import record_audit

    settings = db.scalars(select(SiteSettings)).first()
    if not settings:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site settings not initialized")
    changes = {}
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        if value is None:
            continue
        cleaned = value.strip()
        if not cleaned:
            continue
        changes[field_name] = cleaned
        setattr(settings, field_name, cleaned)
    record_audit(db, actor, "settings.updated", "site_settings", str(settings.id))
    db.commit()
    return {"id": str(settings.id), "updated": sorted(changes)}


@router.get("/academic/registration-options")
def registration_options(db: Session = Depends(get_db)):
    """Levels and their classes for the active academic year — the reference
    data public registration forms (student enrollment, teacher onboarding)
    use for their level/class pickers. Only active-year classes are offered.
    Branch-based levels expose their valid branches; every class carries the
    branch it belongs to (null for levels without branches)."""
    from app.models import AcademicBranch, AcademicYear, Class

    active_year = db.scalar(select(AcademicYear).where(AcademicYear.is_active.is_(True)).order_by(AcademicYear.name.desc()))
    levels = db.scalars(select(EducationLevel).order_by(EducationLevel.name_en)).all()
    classes = db.scalars(
        select(Class).where(Class.academic_year_id == active_year.id).order_by(Class.name)
    ).all() if active_year else []
    level_ids = {level.id for level in levels}
    branches = db.scalars(
        select(AcademicBranch).where(AcademicBranch.level_id.in_(level_ids), AcademicBranch.is_active.is_(True)).order_by(AcademicBranch.name_en)
    ).all() if level_ids else []
    return {
        "academic_year": {"id": str(active_year.id), "name": active_year.name} if active_year else None,
        "levels": [
            {
                "id": str(level.id),
                "name_en": level.name_en,
                "name_ar": level.name_ar,
                "code": level.code,
                "requires_branch": level.requires_branch,
            }
            for level in levels
        ],
        "branches": [
            {
                "id": str(branch.id),
                "name_en": branch.name_en,
                "name_ar": branch.name_ar,
                "code": branch.code,
                "level_id": str(branch.level_id),
                "parent_branch_id": str(branch.parent_branch_id) if branch.parent_branch_id else None,
            }
            for branch in branches
        ],
        "classes": [
            {
                "id": str(klass.id),
                "name": klass.name,
                "room": klass.room,
                "level_id": str(klass.level_id),
                "branch_id": str(klass.branch_id) if klass.branch_id else None,
            }
            for klass in classes
        ],
    }


@router.get("/media")
def media(category: str | None = None, db: Session = Depends(get_db)):
    stmt = select(MediaFile).where(MediaFile.deleted_at.is_(None))
    if category:
        stmt = stmt.where(MediaFile.category == category)
    return db.scalars(stmt).all()


@router.get("/news")
def news(search: str | None = None, db: Session = Depends(get_db)):
    stmt = select(News).where(News.status == "published", News.deleted_at.is_(None))
    if search:
        stmt = stmt.where(News.title_en.ilike(f"%{search}%") | News.title_ar.ilike(f"%{search}%"))
    return db.scalars(stmt.order_by(News.created_at.desc())).all()


@router.get("/announcements")
def announcements(db: Session = Depends(get_db)):
    return db.scalars(select(Announcement).where(Announcement.status == "published", Announcement.deleted_at.is_(None))).all()


@router.get("/events")
def events(db: Session = Depends(get_db)):
    """Public events — published and not in the past."""
    return db.scalars(
        select(Event)
        .where(Event.status == "published", Event.deleted_at.is_(None), Event.event_date >= date.today())
        .order_by(Event.event_date.asc())
        .limit(50)
    ).all()


@router.get("/activities")
def activities(db: Session = Depends(get_db)):
    """Public activities grouped by their category, newest first."""
    categories = db.scalars(select(ActivityCategory)).all()
    grouped: dict[str, list] = {}
    for category in categories:
        rows = db.scalars(
            select(Activity).where(Activity.category_id == category.id).order_by(Activity.created_at.desc()).limit(50)
        ).all()
        grouped[category.name_en.lower()] = [
            {
                "id": str(row.id),
                "title_en": row.title_en,
                "title_ar": row.title_ar,
                "description_en": row.description_en,
                "description_ar": row.description_ar,
            }
            for row in rows
        ]
    return grouped


@router.post("/contact")
def contact(payload: ContactCreate, db: Session = Depends(get_db)):
    message = ContactMessage(**payload.model_dump())
    db.add(message)
    db.commit()
    db.refresh(message)
    return {"id": message.id, "status": "received"}


@router.post("/registration-requests", status_code=201)
def registration_request(payload: RegistrationCreate, db: Session = Depends(get_db)):
    """Public student registration request. Reviewed by admins in the dashboard."""
    try:
        dob = date.fromisoformat(str(payload.date_of_birth))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="date_of_birth must be an ISO date (YYYY-MM-DD)") from exc

    request = RegistrationRequest(
        student_full_name=payload.student_full_name,
        date_of_birth=dob,
        parent_full_name=payload.parent_full_name,
        desired_level=payload.desired_level,
        previous_school=payload.previous_school,
        phone=payload.phone,
        email=payload.email,
        address=payload.address,
    )
    db.add(request)
    db.commit()
    db.refresh(request)
    return {"id": request.id, "status": request.status}


# ---------------------------------------------------------------------------
# Public teacher registration forms — only published, open, non-expired forms
# are visible; submissions carry no private teacher data.
# ---------------------------------------------------------------------------

@router.get("/forms")
def public_forms(form_type: str | None = None, db: Session = Depends(get_db)):
    from datetime import datetime, timezone

    from sqlalchemy import func, or_

    from app.models import FormSubmission, TeacherForm

    stmt = select(TeacherForm).where(
        TeacherForm.is_published.is_(True),
        TeacherForm.is_open.is_(True),
        TeacherForm.deleted_at.is_(None),
        # Scheduled assessments are never public registration forms.
        TeacherForm.assessment_type.is_(None),
        # Class-targeted forms are private academic content — only
        # explicitly public forms appear in the public listing.
        TeacherForm.target_class_id.is_(None),
        or_(TeacherForm.registration_deadline.is_(None), TeacherForm.registration_deadline >= datetime.now(timezone.utc)),
    )
    if form_type:
        if form_type not in ("competition", "activity", "trip", "event"):
            raise HTTPException(status_code=422, detail="form_type must be competition, activity, trip or event")
        stmt = stmt.where(TeacherForm.form_type == form_type)
    rows = db.scalars(stmt.order_by(TeacherForm.event_date.asc()).limit(100)).all()
    counts = dict(
        db.execute(select(FormSubmission.form_id, func.count(FormSubmission.id)).group_by(FormSubmission.form_id)).all()
    )
    return [
        {
            "id": str(row.id),
            "title": row.title,
            "description": row.description,
            "form_type": row.form_type,
            "event_date": row.event_date.isoformat(),
            "event_time": row.event_time.isoformat() if row.event_time else None,
            "location": row.location,
            "registration_deadline": row.registration_deadline.isoformat() if row.registration_deadline else None,
            "max_participants": row.max_participants,
            "submission_count": counts.get(row.id, 0),
            "instructions": row.instructions,
        }
        for row in rows
    ]


@router.post("/forms/{form_id}/submit", status_code=201)
def submit_public_form(form_id: UUID, payload: FormSubmissionCreate, db: Session = Depends(get_db)):
    """Public submission against a published, open teacher form.

    Only registration data is stored; no private teacher or other-submission
    data is ever returned.
    """
    from datetime import datetime, timezone

    from sqlalchemy import func

    from app.models import FormSubmission, TeacherForm

    form = db.get(TeacherForm, form_id)
    if (
        not form
        or not form.is_published
        or not form.is_open
        or form.deleted_at is not None
        or form.assessment_type is not None  # assessments are not registration forms
        or form.target_class_id is not None  # class-targeted forms are private
    ):
        raise HTTPException(status_code=404, detail="Form not found")
    if form.registration_deadline and form.registration_deadline < datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Registration deadline has passed")

    if form.max_participants is not None:
        # SELECT ... FOR UPDATE pins the form row so two concurrent
        # submissions cannot both slip past the capacity check.
        pinned = db.execute(
            select(TeacherForm).where(TeacherForm.id == form.id).with_for_update()
        ).scalar_one_or_none()
        if pinned is not None:
            form = pinned
        count = db.scalar(select(func.count(FormSubmission.id)).where(FormSubmission.form_id == form.id)) or 0
        if count >= form.max_participants:
            db.rollback()
            raise HTTPException(status_code=409, detail="This form has reached its maximum number of participants")

    submission = FormSubmission(
        form_id=form.id,
        student_first_name=payload.student_first_name.strip(),
        student_last_name=payload.student_last_name.strip(),
        date_of_birth=payload.date_of_birth,
        age=payload.age,
        parent_full_name=payload.parent_full_name.strip(),
        parent_contact=payload.parent_contact.strip(),
        academic_level=payload.academic_level.strip(),
    )
    db.add(submission)
    db.commit()
    return {"id": str(submission.id), "status": submission.status}
