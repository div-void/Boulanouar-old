"""Teacher self-service API: specialization, registration forms,
educational materials with secure document upload, and assessments.

Ownership model — every query and mutation is scoped to the Teacher row
resolved from the authenticated user. A teacher can only ever read, modify
or delete their own forms and materials; submissions for their own forms.
Nothing here grants administrative capabilities.

File upload security mirrors the media module: extension + MIME allow-lists,
magic-byte content validation, size cap, server-generated UUID filenames.
"""

import re
from datetime import date, datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services import academic as academic_service
from app.api.services import documents as document_service
from app.api.services import storage as storage_service
from app.api.services.common import record_audit
from app.core.config import settings
from app.db.session import get_db
from app.models import (
    Class,
    EducationalResource,
    FormSubmission,
    Subject,
    Teacher,
    TeacherForm,
    RoleName,
    User,
)

router = APIRouter(prefix="/teacher", tags=["teacher"], dependencies=[Depends(require_roles(RoleName.TEACHER))])

MAX_FILE_BYTES = settings.max_upload_mb * 1024 * 1024

FORM_TYPES = ("competition", "activity", "trip", "event")
MATERIAL_TYPES = ("homework", "assignment", "exam", "test", "revision", "material")
ASSESSMENT_TYPES = ("exam", "test", "quiz", "oral", "homework")
ACADEMIC_TERMS = ("term1", "term2", "term3")

# Raster image data URLs are the only data: payloads a stored material link
# may carry — text/html and image/svg+xml can embed active content.
SAFE_DATA_IMAGE_RE = re.compile(r"^data:image/(?:png|jpe?g|gif|webp|bmp);", re.IGNORECASE)


def _resolve_teacher(db: Session, user: User) -> Teacher:
    teacher = user.teacher or db.scalar(select(Teacher).where(Teacher.user_id == user.id))
    if not teacher:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No teacher profile for this account")
    return teacher


def _validate_target_class(db: Session, teacher: Teacher, target_class_id: UUID | None, subject_id: UUID | None) -> Class | None:
    """Academic targeting guard: a teacher may only target a class they are
    actually assigned to (TeacherSubject) — and when the content carries a
    subject, that exact subject+class assignment must exist. Admins set up
    assignments; teachers cannot self-assign to arbitrary classes."""
    if target_class_id is None:
        return None
    klass = db.get(Class, target_class_id)
    if not klass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target class not found")
    if not academic_service.teacher_can_target(db, teacher, subject_id, klass.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not assigned to this class")
    return klass


def _own_form(db: Session, teacher: Teacher, form_id: UUID) -> TeacherForm:
    form = db.get(TeacherForm, form_id)
    if not form or form.teacher_id != teacher.id:
        # 404, never 403: existence of another teacher's form is not disclosed.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Form not found")
    return form


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class SpecializationIn(BaseModel):
    subject_id: UUID


class FormIn(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    description: str | None = None
    form_type: str = Field(pattern="^(competition|activity|trip|event)$")
    event_date: date
    event_time: time | None = None
    location: str | None = Field(default=None, max_length=180)
    registration_deadline: datetime | None = None
    max_participants: int | None = Field(default=None, ge=1, le=10000)
    instructions: str | None = None
    is_published: bool = False
    subject_id: UUID | None = None
    is_open: bool | None = None
    target_class_id: UUID | None = None
    is_public: bool = False


class MaterialIn(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    description: str | None = None
    material_type: str = Field(pattern="^(homework|assignment|exam|test|revision|material)$")
    subject_id: UUID | None = None
    academic_level: str | None = Field(default=None, max_length=120)
    term: str | None = Field(default=None, pattern="^(term1|term2|term3)$")
    due_at: datetime | None = None
    is_published: bool = False
    url: str | None = Field(default=None, max_length=500)
    target_class_id: UUID | None = None
    is_public: bool = False

    @field_validator("url")
    @classmethod
    def _url_must_be_safe_scheme(cls, value: str | None) -> str | None:
        """Stored material links must be http(s), site-relative or raster
        data-image URLs. Executable schemes (javascript:, vbscript:, file:,
        data:text/html, data:image/svg+xml, ...) and protocol-relative
        //host URLs are rejected at the source so no consumer can ever
        render them into an href/src."""
        if value is None or value == "":
            return None
        lowered = value.lower()
        if lowered.startswith("data:"):
            if not SAFE_DATA_IMAGE_RE.match(value):
                raise ValueError("url must be http(s), site-relative, or a raster data-image URL")
            return value
        if lowered.startswith("//") or not (lowered.startswith("/") or lowered.startswith(("http://", "https://"))):
            raise ValueError("url must be http(s), site-relative, or a raster data-image URL")
        return value


class SubmissionIn(BaseModel):
    student_first_name: str = Field(min_length=2, max_length=90)
    student_last_name: str = Field(min_length=2, max_length=90)
    date_of_birth: date | None = None
    age: int | None = Field(default=None, ge=3, le=100)
    parent_full_name: str = Field(min_length=2, max_length=180)
    parent_contact: str = Field(min_length=5, max_length=255)
    academic_level: str = Field(min_length=2, max_length=120)


class AssessmentIn(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    description: str | None = None
    assessment_type: str = Field(pattern="^(exam|test|quiz|oral|homework)$")
    subject_id: UUID
    academic_level: str | None = Field(default=None, max_length=120)
    term: str | None = Field(default=None, pattern="^(term1|term2|term3)$")
    event_date: date
    event_time: time | None = None
    is_published: bool = False
    instructions: str | None = None
    target_class_id: UUID | None = None
    is_public: bool = False


# ---------------------------------------------------------------------------
# Profile & specialization
# ---------------------------------------------------------------------------

@router.get("/profile")
def get_profile(actor: User = Depends(require_roles(RoleName.TEACHER)), db: Session = Depends(get_db)) -> dict:
    teacher = _resolve_teacher(db, actor)
    subject = teacher.specialization_subject
    return {
        "full_name": actor.full_name,
        "email": actor.email,
        "employee_number": teacher.employee_number,
        "specialization_subject": {"id": str(subject.id), "name_en": subject.name_en, "name_ar": subject.name_ar} if subject else None,
    }


@router.get("/subjects")
def list_subjects(db: Session = Depends(get_db)) -> list[dict]:
    """Canonical subject taxonomy available for specialization."""
    return [
        {"id": str(s.id), "name_en": s.name_en, "name_ar": s.name_ar, "code": s.code or ""}
        for s in db.scalars(select(Subject).order_by(Subject.name_en)).all()
    ]


@router.put("/specialization")
def set_specialization(
    payload: SpecializationIn,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    subject = db.get(Subject, payload.subject_id)
    if not subject:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    teacher.specialization_subject_id = subject.id
    db.add(teacher)
    record_audit(db, actor, "teacher.specialization_set", "teacher", str(teacher.id))
    db.commit()
    return {"id": str(teacher.id), "specialization_subject": {"id": str(subject.id), "name_en": subject.name_en}}


@router.get("/assignments")
def list_my_assignments(
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Teaching assignments (subject + level + class + academic year) for the
    current teacher. Assignments are created by admins; teachers read only."""
    teacher = _resolve_teacher(db, actor)
    return academic_service.teacher_classes_detail(db, teacher)


# ---------------------------------------------------------------------------
# Registration forms (competition / activity / trip / event)
# ---------------------------------------------------------------------------

def _serialize_form(form: TeacherForm, submission_count: int | None = None) -> dict:
    data = {
        "id": str(form.id),
        "title": form.title,
        "description": form.description,
        "form_type": form.form_type,
        "event_date": form.event_date.isoformat(),
        "event_time": form.event_time.isoformat() if form.event_time else None,
        "location": form.location,
        "registration_deadline": form.registration_deadline.isoformat() if form.registration_deadline else None,
        "max_participants": form.max_participants,
        "instructions": form.instructions,
        "is_published": form.is_published,
        "is_open": form.is_open,
        "subject_id": str(form.subject_id) if form.subject_id else None,
        "target_class_id": str(form.target_class_id) if form.target_class_id else None,
        "is_public": form.is_public,
        "created_at": form.created_at.isoformat() if form.created_at else None,
        "submission_count": submission_count,
    }
    return data


@router.get("/forms")
def list_my_forms(
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> list[dict]:
    teacher = _resolve_teacher(db, actor)
    forms = db.scalars(
        select(TeacherForm)
        .where(TeacherForm.teacher_id == teacher.id, TeacherForm.assessment_type.is_(None))
        .order_by(TeacherForm.created_at.desc())
    ).all()
    counts = dict(
        db.execute(
            select(FormSubmission.form_id, func.count(FormSubmission.id)).group_by(FormSubmission.form_id)
        ).all()
    )
    return [_serialize_form(f, counts.get(f.id, 0)) for f in forms]


@router.post("/forms", status_code=status.HTTP_201_CREATED)
def create_form(
    payload: FormIn,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    if payload.subject_id and not db.get(Subject, payload.subject_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    _validate_target_class(db, teacher, payload.target_class_id, payload.subject_id)
    form = TeacherForm(
        teacher_id=teacher.id,
        title=payload.title,
        description=payload.description,
        form_type=payload.form_type,
        event_date=payload.event_date,
        event_time=payload.event_time,
        location=payload.location,
        registration_deadline=payload.registration_deadline,
        max_participants=payload.max_participants,
        instructions=payload.instructions,
        is_published=payload.is_published,
        # New forms default to open; the explicit open/close endpoints manage it later.
        is_open=payload.is_open if payload.is_open is not None else True,
        subject_id=payload.subject_id,
        target_class_id=payload.target_class_id,
        is_public=payload.is_public,
    )
    db.add(form)
    db.flush()
    record_audit(db, actor, "teacher.form_created", "teacher_form", str(form.id))
    db.commit()
    return _serialize_form(form)


@router.patch("/forms/{form_id}")
def update_form(
    form_id: UUID,
    payload: FormIn,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    form = _own_form(db, teacher, form_id)
    if payload.subject_id and not db.get(Subject, payload.subject_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    _validate_target_class(db, teacher, payload.target_class_id, payload.subject_id)
    form.title = payload.title
    form.description = payload.description
    form.form_type = payload.form_type
    form.event_date = payload.event_date
    form.event_time = payload.event_time
    form.location = payload.location
    form.registration_deadline = payload.registration_deadline
    form.max_participants = payload.max_participants
    form.instructions = payload.instructions
    form.is_published = payload.is_published
    if payload.is_open is not None:
        form.is_open = payload.is_open
    form.subject_id = payload.subject_id
    form.target_class_id = payload.target_class_id
    form.is_public = payload.is_public
    db.add(form)
    record_audit(db, actor, "teacher.form_updated", "teacher_form", str(form.id))
    # Publishing through the generic update endpoint must notify exactly like
    # the dedicated publish action — the fan-out itself stays idempotent.
    if payload.is_published and form.assessment_type is not None:
        _notify_class_of_assessment(db, form)
    db.commit()
    return _serialize_form(form)


@router.post("/forms/{form_id}/publish")
def publish_form(
    form_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    form = _own_form(db, teacher, form_id)
    form.is_published = True
    db.add(form)
    record_audit(db, actor, "teacher.form_published", "teacher_form", str(form.id))
    db.commit()
    return {"id": str(form.id), "is_published": True}


@router.post("/forms/{form_id}/unpublish")
def unpublish_form(
    form_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    form = _own_form(db, teacher, form_id)
    form.is_published = False
    db.add(form)
    record_audit(db, actor, "teacher.form_unpublished", "teacher_form", str(form.id))
    db.commit()
    return {"id": str(form.id), "is_published": False}


@router.post("/forms/{form_id}/open")
def open_registration(
    form_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    form = _own_form(db, teacher, form_id)
    form.is_open = True
    db.add(form)
    record_audit(db, actor, "teacher.form_opened", "teacher_form", str(form.id))
    db.commit()
    return {"id": str(form.id), "is_open": True}


@router.post("/forms/{form_id}/close")
def close_registration(
    form_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    form = _own_form(db, teacher, form_id)
    form.is_open = False
    db.add(form)
    record_audit(db, actor, "teacher.form_closed", "teacher_form", str(form.id))
    db.commit()
    return {"id": str(form.id), "is_open": False}


@router.delete("/forms/{form_id}")
def delete_form(
    form_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    teacher = _resolve_teacher(db, actor)
    form = _own_form(db, teacher, form_id)
    record_audit(db, actor, "teacher.form_deleted", "teacher_form", str(form.id))
    db.delete(form)
    db.commit()
    return {"detail": "deleted"}


@router.get("/forms/{form_id}/submissions")
def list_form_submissions(
    form_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Submissions for the teacher's OWN form only — never another teacher's."""
    teacher = _resolve_teacher(db, actor)
    form = _own_form(db, teacher, form_id)
    rows = db.scalars(
        select(FormSubmission).where(FormSubmission.form_id == form.id).order_by(FormSubmission.created_at.desc())
    ).all()
    return [_serialize_submission(r) for r in rows]


def _serialize_submission(row: FormSubmission) -> dict:
    return {
        "id": str(row.id),
        "form_id": str(row.form_id),
        "student_first_name": row.student_first_name,
        "student_last_name": row.student_last_name,
        "date_of_birth": row.date_of_birth.isoformat() if row.date_of_birth else None,
        "age": row.age,
        "parent_full_name": row.parent_full_name,
        "parent_contact": row.parent_contact,
        "academic_level": row.academic_level,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.post("/forms/{form_id}/submissions/{submission_id}/status")
def set_submission_status(
    form_id: UUID,
    submission_id: UUID,
    payload: dict,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    form = _own_form(db, teacher, form_id)
    new_status = payload.get("status")
    if new_status not in ("accepted", "rejected", "submitted"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="status must be accepted, rejected or submitted")
    submission = db.get(FormSubmission, submission_id)
    if not submission or submission.form_id != form.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    submission.status = new_status
    db.add(submission)
    record_audit(db, actor, f"teacher.submission_{new_status}", "form_submission", str(submission.id))
    db.commit()
    return {"id": str(submission.id), "status": submission.status}


# ---------------------------------------------------------------------------
# Educational materials (homework / assignments / exams / tests / revision)
# ---------------------------------------------------------------------------

def _serialize_material(row: EducationalResource) -> dict:
    return academic_service.serialize_material_for_staff(row)


def _own_material(db: Session, teacher: Teacher, material_id: UUID) -> EducationalResource:
    row = db.get(EducationalResource, material_id)
    if not row or row.created_by_id != teacher.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Material not found")
    return row


@router.get("/materials")
def list_my_materials(
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> list[dict]:
    teacher = _resolve_teacher(db, actor)
    rows = db.scalars(
        select(EducationalResource)
        .where(EducationalResource.created_by_id == teacher.user_id, EducationalResource.deleted_at.is_(None))
        .order_by(EducationalResource.created_at.desc())
    ).all()
    return [_serialize_material(r) for r in rows]


@router.post("/materials", status_code=status.HTTP_201_CREATED)
def create_material(
    payload: MaterialIn,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    """Link-only material (no file). File-backed materials use /materials/upload."""
    teacher = _resolve_teacher(db, actor)
    if payload.subject_id and not db.get(Subject, payload.subject_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    _validate_target_class(db, teacher, payload.target_class_id, payload.subject_id)
    row = EducationalResource(
        title=payload.title,
        description=payload.description,
        type=payload.material_type,
        url=payload.url,
        subject_id=payload.subject_id,
        academic_level=payload.academic_level,
        term=payload.term,
        due_at=payload.due_at,
        published_at=datetime.now(timezone.utc) if payload.is_published else None,
        created_by_id=teacher.user_id,
        target_class_id=payload.target_class_id,
        is_public=payload.is_public,
    )
    db.add(row)
    db.flush()
    record_audit(db, actor, "teacher.material_created", "educational_resource", str(row.id))
    db.commit()
    return _serialize_material(row)


@router.post("/materials/upload", status_code=status.HTTP_201_CREATED)
def upload_material(
    file: UploadFile,
    title: str = Form(...),
    material_type: str = Form(...),
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
    description: str | None = Form(None),
    subject_id: UUID | None = Form(None),
    academic_level: str | None = Form(None),
    term: str | None = Form(None),
    due_at: datetime | None = Form(None),
    is_published: bool = Form(False),
    target_class_id: UUID | None = Form(None),
    is_public: bool = Form(False),
) -> dict:
    """Secure document upload for educational materials.

    Same validation chain as the media module: extension allow-list, MIME
    allow-list, magic-byte content check, size cap, server-generated UUID
    storage name — client filenames never touch the filesystem or the bucket.
    The document is stored privately and is only reachable through the
    authenticated download route.
    """
    teacher = _resolve_teacher(db, actor)
    if material_type not in MATERIAL_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"material_type must be one of: {', '.join(MATERIAL_TYPES)}")
    if len(title.strip()) < 2 or len(title.strip()) > 180:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="title must be 2-180 characters")
    if subject_id and not db.get(Subject, subject_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    _validate_target_class(db, teacher, target_class_id, subject_id)

    stored = document_service.store_document(file, max_bytes=MAX_FILE_BYTES)

    row = EducationalResource(
        title=title.strip(),
        description=description,
        type=material_type,
        # Private documents never carry a public URL; the serializer resolves
        # the authenticated download route from ``filename``.
        url=None,
        subject_id=subject_id,
        academic_level=academic_level,
        term=term,
        due_at=due_at,
        published_at=datetime.now(timezone.utc) if is_published else None,
        created_by_id=teacher.user_id,
        filename=stored.filename,
        mime_type=stored.mime_type,
        size_bytes=stored.size_bytes,
        target_class_id=target_class_id,
        is_public=is_public,
    )
    db.add(row)
    db.flush()
    record_audit(db, actor, "teacher.material_uploaded", "educational_resource", str(row.id))
    db.commit()
    return _serialize_material(row)


@router.patch("/materials/{material_id}")
def update_material(
    material_id: UUID,
    payload: MaterialIn,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    row = _own_material(db, teacher, material_id)
    if payload.subject_id and not db.get(Subject, payload.subject_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    _validate_target_class(db, teacher, payload.target_class_id, payload.subject_id)
    row.title = payload.title
    row.description = payload.description
    row.type = payload.material_type
    # File-backed materials keep their private storage metadata; only
    # link-only materials take the payload link. Nulling a file row's URL
    # cannot strand the document because the serializer always resolves the
    # authenticated download route from ``filename``.
    if not row.filename:
        row.url = payload.url
    row.subject_id = payload.subject_id
    row.academic_level = payload.academic_level
    row.term = payload.term
    row.due_at = payload.due_at
    row.published_at = datetime.now(timezone.utc) if payload.is_published else None
    row.target_class_id = payload.target_class_id
    row.is_public = payload.is_public
    db.add(row)
    record_audit(db, actor, "teacher.material_updated", "educational_resource", str(row.id))
    db.commit()
    return _serialize_material(row)


@router.post("/materials/{material_id}/publish")
def publish_material(
    material_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    row = _own_material(db, teacher, material_id)
    row.published_at = datetime.now(timezone.utc)
    db.add(row)
    record_audit(db, actor, "teacher.material_published", "educational_resource", str(row.id))
    db.commit()
    return {"id": str(row.id), "is_published": True}


@router.post("/materials/{material_id}/unpublish")
def unpublish_material(
    material_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    row = _own_material(db, teacher, material_id)
    row.published_at = None
    db.add(row)
    record_audit(db, actor, "teacher.material_unpublished", "educational_resource", str(row.id))
    db.commit()
    return {"id": str(row.id), "is_published": False}


@router.delete("/materials/{material_id}")
def delete_material(
    material_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    teacher = _resolve_teacher(db, actor)
    row = _own_material(db, teacher, material_id)
    record_audit(db, actor, "teacher.material_deleted", "educational_resource", str(row.id))
    if row.filename:
        try:
            storage_service.delete_document(row.filename)
        except storage_service.StorageError:
            # The row is still removed; an unreachable store must not block
            # deletion. Orphaned objects can be cleaned up by an operator.
            pass
    db.delete(row)
    db.commit()
    return {"detail": "deleted"}


# ---------------------------------------------------------------------------
# Continuous-assessment activities — teacher forms flagged with an
# assessment_type (exam/test/quiz/oral/homework). They reuse the ownership,
# publication and submission model but are excluded from the public
# registration-form listings.
# ---------------------------------------------------------------------------

ASSESSMENT_FORM_TYPE = "event"


def _serialize_assessment(form: TeacherForm) -> dict:
    return {
        "id": str(form.id),
        "title": form.title,
        "description": form.description,
        "assessment_type": form.assessment_type,
        "subject_id": str(form.subject_id) if form.subject_id else None,
        "academic_level": form.academic_level,
        "term": form.term,
        "event_date": form.event_date.isoformat(),
        "event_time": form.event_time.isoformat() if form.event_time else None,
        "instructions": form.instructions,
        "is_published": form.is_published,
        "is_open": form.is_open,
        "target_class_id": str(form.target_class_id) if form.target_class_id else None,
        "is_public": form.is_public,
    }


def _notify_class_of_assessment(db: Session, form: TeacherForm) -> None:
    """When a class-targeted assessment is published, notify the class with a
    single class-targeted row — the same authorization scope as the assessment
    itself. The visibility filter in notifications.py resolves the class
    through active enrollments (students) and parent links (parents), so one
    row reaches every intended recipient exactly once.

    Idempotent: fan-out runs only for rows that do not exist yet, so
    unpublish -> republish never duplicates notifications. The dedup key is
    (type, title, body, target_class): the body carries the scheduled date,
    so two distinct assessments that happen to share a title never suppress
    each other's notifications, and a rescheduled assessment notifies again.
    """
    from app.models import Notification

    if not form.target_class_id or not form.is_published:
        return
    body = form.event_date.isoformat() + (f" — {form.event_time.isoformat()}" if form.event_time else "")

    class_row_exists = db.scalar(
        select(Notification.id).where(
            Notification.type == "assessment",
            Notification.title == form.title,
            Notification.body == body,
            Notification.target_class_id == form.target_class_id,
        )
    )
    if not class_row_exists:
        db.add(
            Notification(
                target_class_id=form.target_class_id,
                type="assessment",
                title=form.title,
                body=body,
            )
        )


def _own_assessment(db: Session, teacher: Teacher, assessment_id: UUID) -> TeacherForm:
    form = db.get(TeacherForm, assessment_id)
    if (
        not form
        or form.teacher_id != teacher.id
        or form.assessment_type is None  # existence of other resources is not disclosed
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found")
    return form


@router.get("/assessments")
def list_my_assessments(
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> list[dict]:
    teacher = _resolve_teacher(db, actor)
    rows = db.scalars(
        select(TeacherForm)
        .where(TeacherForm.teacher_id == teacher.id, TeacherForm.assessment_type.isnot(None))
        .order_by(TeacherForm.event_date.desc())
    ).all()
    return [_serialize_assessment(f) for f in rows]


@router.post("/assessments", status_code=status.HTTP_201_CREATED)
def create_assessment(
    payload: AssessmentIn,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    """Schedule a continuous-assessment activity (exam/test/quiz/oral/homework).

    Stored as a teacher form of type "event" flagged with assessment_type;
    the flag keeps it out of the public registration-form listings while the
    subject binding matches educational materials.
    """
    teacher = _resolve_teacher(db, actor)
    subject = db.get(Subject, payload.subject_id)
    if not subject:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    _validate_target_class(db, teacher, payload.target_class_id, subject.id)
    form = TeacherForm(
        teacher_id=teacher.id,
        title=payload.title,
        description=payload.description,
        form_type=ASSESSMENT_FORM_TYPE,
        event_date=payload.event_date,
        event_time=payload.event_time,
        location=None,
        registration_deadline=None,
        max_participants=None,
        instructions=payload.instructions,
        is_published=payload.is_published,
        subject_id=subject.id,
        assessment_type=payload.assessment_type,
        academic_level=payload.academic_level,
        term=payload.term,
        target_class_id=payload.target_class_id,
        is_public=payload.is_public,
    )
    db.add(form)
    db.flush()
    record_audit(db, actor, "teacher.assessment_created", "teacher_form", str(form.id))
    _notify_class_of_assessment(db, form)
    db.commit()
    return _serialize_assessment(form)


@router.post("/assessments/{assessment_id}/publish")
def publish_assessment(
    assessment_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    form = _own_assessment(db, teacher, assessment_id)
    form.is_published = True
    db.add(form)
    record_audit(db, actor, "teacher.assessment_published", "teacher_form", str(form.id))
    _notify_class_of_assessment(db, form)
    db.commit()
    return {"id": str(form.id), "is_published": True}


@router.post("/assessments/{assessment_id}/unpublish")
def unpublish_assessment(
    assessment_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = _resolve_teacher(db, actor)
    form = _own_assessment(db, teacher, assessment_id)
    form.is_published = False
    db.add(form)
    record_audit(db, actor, "teacher.assessment_unpublished", "teacher_form", str(form.id))
    db.commit()
    return {"id": str(form.id), "is_published": False}


@router.delete("/assessments/{assessment_id}")
def delete_assessment(
    assessment_id: UUID,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    teacher = _resolve_teacher(db, actor)
    form = _own_assessment(db, teacher, assessment_id)
    record_audit(db, actor, "teacher.assessment_deleted", "teacher_form", str(form.id))
    db.delete(form)
    db.commit()
    return {"detail": "deleted"}


# ---------------------------------------------------------------------------
# Original read-only teacher sections (dashboard, classes, students,
# assignments, attendance, schedule, announcements, resources).
# ---------------------------------------------------------------------------

@router.get("/dashboard")
def dashboard(current_user: User = Depends(require_roles(RoleName.TEACHER)), db: Session = Depends(get_db)) -> dict:
    from app.api.services import overview as overview_service

    return overview_service.teacher_overview(db, current_user)


@router.get("/classes")
def classes(current_user: User = Depends(require_roles(RoleName.TEACHER)), db: Session = Depends(get_db)):
    from app.api.services import lists as list_service

    return list_service.teacher_classes_list(db, current_user)


@router.get("/students")
def students(current_user: User = Depends(require_roles(RoleName.TEACHER)), db: Session = Depends(get_db)):
    from app.api.services import lists as list_service

    return list_service.teacher_students_list(db, current_user)


@router.get("/assignments")
def assignments(current_user: User = Depends(require_roles(RoleName.TEACHER)), db: Session = Depends(get_db)):
    from app.api.services import lists as list_service

    return list_service.teacher_assignments_list(db, current_user)


@router.get("/attendance")
def attendance(current_user: User = Depends(require_roles(RoleName.TEACHER)), db: Session = Depends(get_db)):
    from app.api.services import lists as list_service

    return list_service.teacher_attendance_list(db, current_user)


@router.get("/schedule")
def schedule(current_user: User = Depends(require_roles(RoleName.TEACHER)), db: Session = Depends(get_db)):
    from app.api.services import overview as overview_service

    return overview_service.teacher_overview(db, current_user)["schedule_today"]


@router.get("/resources")
def resources(current_user: User = Depends(require_roles(RoleName.TEACHER)), db: Session = Depends(get_db)):
    from app.api.services import lists as list_service

    return list_service.resources_list(db, current_user)


@router.get("/announcements")
def announcements(current_user: User = Depends(require_roles(RoleName.TEACHER)), db: Session = Depends(get_db)):
    from app.api.services import lists as list_service

    # Only published announcements targeted at everyone or teachers — drafts
    # must never leave the admin/content workspace.
    return [
        a
        for a in list_service.announcements_list(db)
        if a["target"] in ("ALL", "TEACHER") and a["status"] == "published"
    ]
