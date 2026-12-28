"""education level codes + canonical class naming

Adds the stable institutional `code` column to education_levels and
migrates generic seed class names ("A"/"B") to the canonical convention
"{code}{group}" (e.g. "2BAC1"). Purely additive and data-preserving:
enrollments, assignments, timetables, grades and attendance reference
classes by UUID, so renames cannot break any relationship.

Revision ID: 0008_education_level_codes
Revises: 0007_totp_2fa
"""

import re

import sqlalchemy as sa
from alembic import op

revision = "0008_education_level_codes"
down_revision = "0007_totp_2fa"
branch_labels = None
depends_on = None

_ARABIC_ORDINALS = {
    "الأولى": "1",
    "الثانية": "2",
    "الثالثة": "3",
    "الرابعة": "4",
    "الخامسة": "5",
}

_FIXED_LEVEL_CODES = {
    "الجذع المشترك": "TC",
    "common core": "TC",
}


def canonical_level_code(name_ar: str, name_en: str) -> str:
    """Same deterministic derivation as app.api.services.academic — inlined
    so the migration stays a self-contained, immutable snapshot."""
    ar = (name_ar or "").strip()
    en = (name_en or "").strip()
    for key, code in _FIXED_LEVEL_CODES.items():
        if key in ar or key in en.lower():
            return code
    for word, digit in _ARABIC_ORDINALS.items():
        if word in ar:
            if "إعدادي" in ar or "college" in en.lower() or "middle" in en.lower():
                return f"{digit}AC"
            if "باكالوريا" in ar or "bac" in en.lower():
                return f"{digit}BAC"
    letters = [part[0] for part in re.findall(r"[A-Za-z]+", en) if part]
    return ("".join(letters)[:8] or "LVL").upper()


def upgrade() -> None:
    op.add_column("education_levels", sa.Column("code", sa.String(length=20), nullable=True))
    op.create_unique_constraint("uq_education_levels_code", "education_levels", ["code"])

    bind = op.get_bind()
    levels = bind.execute(
        sa.text("SELECT id, name_en, name_ar FROM education_levels")
    ).fetchall()

    used_codes: set[str] = set()
    level_codes: dict[str, str] = {}
    for level_id, name_en, name_ar in levels:
        base = canonical_level_code(name_ar, name_en)
        code = base
        suffix = 2
        # Deterministic collision handling: never overwrite another level's code.
        while code in used_codes:
            code = f"{base}{suffix}"
            suffix += 1
        used_codes.add(code)
        level_codes[str(level_id)] = code
        bind.execute(
            sa.text("UPDATE education_levels SET code = :code WHERE id = :id"),
            {"code": code, "id": level_id},
        )

    # Rename generic seed groups ("A"/"B") to "{code}1"/"{code}2" within each
    # level + academic year context. Collision-safe: if the target name already
    # exists for that level/year, the generic row is left untouched.
    classes = bind.execute(
        sa.text(
            "SELECT c.id, c.name, c.level_id, c.academic_year_id "
            "FROM classes c WHERE c.name IN ('A', 'B')"
        )
    ).fetchall()
    for class_id, name, level_id, year_id in classes:
        code = level_codes.get(str(level_id))
        if not code:
            continue
        group = "1" if name == "A" else "2"
        target = f"{code}{group}"
        exists = bind.execute(
            sa.text(
                "SELECT 1 FROM classes WHERE name = :name AND level_id = :level_id "
                "AND academic_year_id = :year_id AND id != :id"
            ),
            {"name": target, "level_id": level_id, "year_id": year_id, "id": class_id},
        ).first()
        if exists:
            continue
        bind.execute(
            sa.text("UPDATE classes SET name = :name WHERE id = :id"),
            {"name": target, "id": class_id},
        )


def downgrade() -> None:
    # Renames are intentionally not reversed (historical records keep the
    # canonical names); only the column is dropped.
    op.drop_constraint("uq_education_levels_code", "education_levels", type_="unique")
    op.drop_column("education_levels", "code")
