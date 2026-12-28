from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db import seed as seed_module
from app.db.base import Base
from app.models import AcademicBranch, Class, EducationLevel


def test_seed_makes_common_core_branch_based(monkeypatch):
    """Common Core is part of the baccalaureate cycle: it must expose the
    same streams as 1BAC/2BAC, and its baseline class must carry a stream."""
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    monkeypatch.setattr(seed_module, "SessionLocal", session_factory)
    monkeypatch.setattr(settings, "admin_email", "", raising=False)
    monkeypatch.setattr(settings, "admin_password", "", raising=False)

    seed_module.run()
    seed_module.run()  # idempotent: no duplicate branches or classes

    db = session_factory()
    try:
        common = db.scalar(select(EducationLevel).where(EducationLevel.code == "TC"))
        assert common is not None
        assert common.stage == "high"
        assert common.requires_branch is True

        branches = db.scalars(
            select(AcademicBranch).where(AcademicBranch.level_id == common.id)
        ).all()
        assert {branch.code for branch in branches} == {"ART", "SCI", "SCI-PHY", "SCI-MATH"}

        classes = db.scalars(select(Class).where(Class.level_id == common.id)).all()
        assert [klass.name for klass in classes] == ["TC1"]
        sciences = next(branch for branch in branches if branch.code == "SCI")
        assert classes[0].branch_id == sciences.id
    finally:
        db.close()
        engine.dispose()
