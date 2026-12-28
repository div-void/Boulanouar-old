"""Bootstrap seed: system baseline data only.

What always runs:
  - the six role rows
  - the site settings singleton (institution identity)
  - the five activity categories

Main admin (SUPER_ADMIN):
  - created only when ADMIN_EMAIL/ADMIN_PASSWORD are provided via env
  - password is bcrypt-hashed; credentials are never hardcoded

No demo accounts and no fake institutional content (events, activities,
gallery, news, statistics) are ever seeded — an empty database means an
empty UI.
"""

from datetime import date

from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import AcademicBranch, AcademicYear, ActivityCategory, Class, EducationLevel, Role, SiteSettings, Subject, User

ROLES = ["SUPER_ADMIN", "ADMIN", "TEACHER", "STUDENT", "PARENT", "USER"]
ACTIVITY_CATEGORIES = [
    ("Sports", "رياضة"),
    ("Cultural", "ثقافية"),
    ("Competitions", "مسابقات"),
    ("Trips", "رحلات"),
    ("Graduation", "تخرج"),
]
# Baccalaureate levels require an academic branch (stream). Each entry is
# (name_en, name_ar, code, parent_code) relative to the level they belong to;
# the seed creates them per BAC level and links the baseline class group to
# the level's Sciences stream.
BAC_BRANCHES = [
    ("Sciences", "العلوم", "SCI", None),
    ("Physical Sciences", "العلوم الفيزيائية", "SCI-PHY", "SCI"),
    ("Mathematical Sciences", "العلوم الرياضية", "SCI-MATH", "SCI"),
    ("Arts and Humanities", "الآداب والعلوم الإنسانية", "ART", None),
]
# Institutional teaching subjects (canonical taxonomy; teachers link to these
# via TeacherSubject / their specialization field).
SUBJECTS = [
    ("Islamic Education", "التربية الإسلامية", "ISL"),
    ("French", "الفرنسية", "FRA"),
    ("Mathematics", "الرياضيات", "MAT"),
    ("Physics", "الفيزياء", "PHY"),
    ("Life and Earth Sciences", "علوم الحياة والأرض", "SVT"),
    ("Physical Education / Sports", "التربية البدنية والرياضية", "EPS"),
    ("Arabic", "العربية", "ARA"),
    ("Philosophy", "الفلسفة", "PHI"),
    ("English", "الإنجليزية", "ENG"),
    ("Computer Science", "المعلوميات", "CS"),
]
# Academic structure the public site advertises and every registration flow
# depends on: one active academic year, the six canonical education levels
# (matching the public site's level pages) and one baseline class group per
# level. Admins control how many classes each level has from the dashboard.
ACADEMIC_YEAR_NAME = "2026/2027"
EDUCATION_LEVELS = [
    ("First Year Middle School", "السنة الأولى إعدادي", "middle"),
    ("Second Year Middle School", "السنة الثانية إعدادي", "middle"),
    ("Third Year Middle School", "السنة الثالثة إعدادي", "middle"),
    ("Common Core", "الجذع المشترك", "high"),
    ("First Year Baccalaureate", "السنة الأولى باكالوريا", "high"),
    ("Second Year Baccalaureate", "السنة الثانية باكالوريا", "high"),
]
# One minimal baseline group per level — administrators control how many
# classes each level actually has through the academic dashboard. The seed
# only fills the baseline; it never forces a fixed group count.
LEVEL_CLASS_GROUPS = [1]


def run() -> None:
    db = SessionLocal()
    try:
        roles = {}
        for name in ROLES:
            role = db.scalar(select(Role).where(Role.name == name)) or Role(name=name)
            db.add(role)
            roles[name] = role
        db.flush()

        # Main admin — env-provisioned only, never hardcoded.
        if settings.admin_email and settings.admin_password:
            if not db.scalar(select(User).where(User.email == settings.admin_email.lower())):
                db.add(
                    User(
                        email=settings.admin_email.lower(),
                        full_name="Main Administrator",
                        role=roles["SUPER_ADMIN"],
                        password_hash=hash_password(settings.admin_password),
                    )
                )

        # Minimal site identity so the public site renders. No content rows.
        if not db.scalar(select(SiteSettings)):
            db.add(
                SiteSettings(
                    institution_name="ثانوية الحسين بولانوار التأهلية",
                    tagline="نبني المعرفة ونلهم التميز ونصنع المستقبل",
                )
            )

        # Activity category taxonomy used by the activities feature.
        for name_en, name_ar in ACTIVITY_CATEGORIES:
            if not db.scalar(select(ActivityCategory).where(ActivityCategory.name_en == name_en)):
                db.add(ActivityCategory(name_en=name_en, name_ar=name_ar))

        # Canonical subject taxonomy used by teacher specialization and
        # educational materials.
        for name_en, name_ar, code in SUBJECTS:
            if not db.scalar(select(Subject).where(Subject.code == code)):
                db.add(Subject(name_en=name_en, name_ar=name_ar, code=code))

        # Academic structure: one active year, the six canonical levels and
        # one baseline class group per level. Idempotent — rows are created
        # once, while canonical code/stage/branch fields are backfilled for
        # older databases; admins extend the structure from the dashboard.
        from app.api.services.academic import canonical_level_code

        if not db.scalar(select(AcademicYear).where(AcademicYear.name == ACADEMIC_YEAR_NAME)):
            db.add(AcademicYear(name=ACADEMIC_YEAR_NAME, starts_on=date(2026, 9, 1), ends_on=date(2027, 6, 30), is_active=True))
        db.flush()
        year = db.scalar(select(AcademicYear).where(AcademicYear.name == ACADEMIC_YEAR_NAME))
        for name_en, name_ar, stage in EDUCATION_LEVELS:
            requires_branch = stage == "high"
            if not db.scalar(select(EducationLevel).where(EducationLevel.name_en == name_en)):
                db.add(EducationLevel(name_en=name_en, name_ar=name_ar, stage=stage, requires_branch=requires_branch))
            db.flush()
            level = db.scalar(select(EducationLevel).where(EducationLevel.name_en == name_en))
            # Backfill the canonical stage for levels created before Common
            # Core was correctly classified as part of the baccalaureate
            # cycle (it must expose the same streams as 1BAC/2BAC).
            if level.stage != stage:
                level.stage = stage
                db.add(level)
            # Backfill the canonical code for levels created before
            # migration 0008 (or by older seeds).
            if level.code is None:
                level.code = canonical_level_code(level.name_ar, level.name_en)
                db.add(level)
            # Backfill the branch requirement for levels created before the
            # branch system existed (canonical institutional policy).
            if level.requires_branch is not requires_branch:
                level.requires_branch = requires_branch
                db.add(level)
            existing_class_names = [
                row[0]
                for row in db.execute(
                    select(Class.name).where(Class.level_id == level.id, Class.academic_year_id == year.id)
                ).all()
            ]
            # Branches (streams) for branch-based levels — created once per
            # level; existing rows are never modified.
            sciences_branch = None
            if requires_branch:
                for branch_en, branch_ar, branch_code, parent_code in BAC_BRANCHES:
                    existing_branch = db.scalar(
                        select(AcademicBranch).where(AcademicBranch.code == branch_code, AcademicBranch.level_id == level.id)
                    )
                    if not existing_branch:
                        parent = None
                        if parent_code is not None:
                            parent = db.scalar(
                                select(AcademicBranch).where(AcademicBranch.code == parent_code, AcademicBranch.level_id == level.id)
                            )
                        existing_branch = AcademicBranch(
                            name_en=branch_en,
                            name_ar=branch_ar,
                            code=branch_code,
                            level_id=level.id,
                            parent_branch_id=parent.id if parent else None,
                        )
                        db.add(existing_branch)
                        db.flush()
                    if branch_code == "SCI":
                        sciences_branch = existing_branch
            for group in LEVEL_CLASS_GROUPS:
                class_name = f"{level.code}{group}"
                if class_name not in existing_class_names:
                    db.add(Class(name=class_name, level_id=level.id, academic_year_id=year.id, branch_id=sciences_branch.id if sciences_branch else None))
            if requires_branch:
                # Backfill the branch for classes created before branches
                # existed (branch is part of the class identity).
                for klass in db.scalars(
                    select(Class).where(Class.level_id == level.id, Class.academic_year_id == year.id, Class.branch_id.is_(None))
                ).all():
                    if sciences_branch is not None:
                        klass.branch_id = sciences_branch.id
                        db.add(klass)

        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    run()
