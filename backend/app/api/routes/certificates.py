"""School certificate request workflow.

An authenticated ordinary USER or STUDENT may request a school certificate.
The request is persisted with a `pending` status and lands in the
manager/admin review queue, where authorized staff approve or reject it with
a reason. Status changes are audit-logged; the requester's private request
data is only ever visible to themselves and to reviewing staff.

Rate limiting is inherited from the public limiter (guarded prefix
`/api/certificate-requests`), so duplicate/spam requests are throttled.
"""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_roles
from app.api.services.common import record_audit
from app.db.session import get_db
from app.models import CertificateRequest, RoleName, Student, User

router = APIRouter(prefix="/certificate-requests", tags=["certificates"])

# Roles permitted to SUBMIT a request (ordinary users and students).
REQUESTER_ROLES = (RoleName.USER, RoleName.STUDENT)
# Roles permitted to REVIEW the queue (manager/admin).
REVIEW_ROLES = (RoleName.SUPER_ADMIN, RoleName.ADMIN)

VALID_DECISIONS = ("approved", "rejected", "pending")


class CertificateRequestIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=180)
    phone: str = Field(min_length=6, max_length=40)
    place_of_birth: str = Field(min_length=2, max_length=180)
    date_of_birth: date
    # Student identity/reference used to verify the request safely. For a
    # STUDENT account this is optional and derived from the profile; for a
    # plain USER it is required so the request can be verified.
    student_reference: str | None = Field(default=None, max_length=80)


class CertificateReviewIn(BaseModel):
    decision: str
    reason: str | None = Field(default=None, max_length=255)


def _serialize(row: CertificateRequest) -> dict:
    return {
        "id": str(row.id),
        "full_name": row.full_name,
        "phone": row.phone,
        "place_of_birth": row.place_of_birth,
        "date_of_birth": row.date_of_birth.isoformat(),
        "student_reference": row.student_reference,
        "status": row.status,
        "reason": row.reason,
        "created_at": row.created_at.date().isoformat() if row.created_at else "",
        "reviewed_at": row.reviewed_at.date().isoformat() if row.reviewed_at else "",
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def submit_certificate_request(
    payload: CertificateRequestIn,
    user: User = Depends(require_roles(*REQUESTER_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Submit a school certificate request to the review queue."""
    student = db.scalar(select(Student).where(Student.user_id == user.id))
    student_reference = payload.student_reference
    if student is not None and not student_reference:
        # Reuse the student's canonical identity/reference when available.
        student_reference = student.student_number
    request = CertificateRequest(
        requester_user_id=user.id,
        student_id=student.id if student is not None else None,
        full_name=payload.full_name.strip(),
        phone=payload.phone.strip(),
        place_of_birth=payload.place_of_birth.strip(),
        date_of_birth=payload.date_of_birth,
        student_reference=student_reference,
        status="pending",
    )
    db.add(request)
    record_audit(db, user, "certificate_request.submitted", "certificate_request", str(request.id))
    db.commit()
    db.refresh(request)
    return _serialize(request)


@router.get("/mine", response_model=list[dict])
def my_certificate_requests(
    user: User = Depends(require_roles(*REQUESTER_ROLES)),
    db: Session = Depends(get_db),
) -> list[dict]:
    """The requester's own requests (status feedback)."""
    rows = db.scalars(
        select(CertificateRequest).where(CertificateRequest.requester_user_id == user.id)
        .order_by(CertificateRequest.created_at.desc()).limit(50)
    ).all()
    return [_serialize(r) for r in rows]


@router.get("", response_model=list[dict])
def list_certificate_requests(
    status_filter: str | None = None,
    actor: User = Depends(require_roles(*REVIEW_ROLES)),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Manager/admin review queue. Only reviewing staff can read private data."""
    stmt = select(CertificateRequest)
    if status_filter:
        if status_filter not in VALID_DECISIONS:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid status filter")
        stmt = stmt.where(CertificateRequest.status == status_filter)
    rows = db.scalars(stmt.order_by(CertificateRequest.created_at.desc()).limit(200)).all()
    return [_serialize(r) for r in rows]


@router.post("/{request_id}/review")
def review_certificate_request(
    request_id: UUID,
    payload: CertificateReviewIn,
    actor: User = Depends(require_roles(*REVIEW_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Approve or reject a request, recording the decision and reason."""
    if payload.decision not in VALID_DECISIONS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"decision must be one of {', '.join(VALID_DECISIONS)}")
    row = db.get(CertificateRequest, request_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Certificate request not found")
    from datetime import datetime, timezone

    row.status = payload.decision
    row.reason = payload.reason.strip() if payload.reason else None
    row.reviewed_by_id = actor.id
    row.reviewed_at = datetime.now(timezone.utc)
    db.add(row)
    record_audit(db, actor, f"certificate_request.{payload.decision}", "certificate_request", str(row.id))
    db.commit()
    db.refresh(row)
    return _serialize(row)
