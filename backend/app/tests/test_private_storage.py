"""Local fallback tests for the private document store.

The Supabase branch uses the same save/read/delete contract; these tests keep
the hermetic suite offline and verify the filesystem fallback plus key
validation.
"""

from __future__ import annotations

import pytest

from app.api.services import storage


@pytest.fixture()
def local_store(monkeypatch, tmp_path):
    monkeypatch.setattr(storage.settings, "supabase_url", "")
    monkeypatch.setattr(storage.settings, "supabase_service_role_key", "")
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    return tmp_path


def test_local_store_round_trip(local_store):
    storage.save_document("document.pdf", b"%PDF-1.4\ncontent", "application/pdf")
    assert (local_store / "document.pdf").read_bytes() == b"%PDF-1.4\ncontent"
    assert storage.read_document("document.pdf") == b"%PDF-1.4\ncontent"

    assert storage.delete_document("document.pdf") is True
    assert not (local_store / "document.pdf").exists()
    assert storage.delete_document("document.pdf") is False

    with pytest.raises(storage.StorageObjectNotFound):
        storage.read_document("document.pdf")


def test_local_store_rejects_path_like_keys(local_store):
    for key in ("../escape.pdf", "sub/dir.pdf", r"sub\dir.pdf", "", "."):
        with pytest.raises(storage.StorageError):
            storage.save_document(key, b"data", "application/pdf")
    assert not list(local_store.iterdir())


def test_storage_backend_reports_local_when_unconfigured(local_store):
    assert storage.storage_backend() == "local"


def test_production_never_falls_back_to_local_storage(local_store, monkeypatch):
    """A production process must not write documents to the container disk.

    Settings validation already blocks this at startup; the storage layer
    keeps the same guarantee if settings are mutated at runtime.
    """
    monkeypatch.setattr(storage.settings, "environment", "production")

    for operation in (
        lambda: storage.save_document("document.pdf", b"data", "application/pdf"),
        lambda: storage.read_document("document.pdf"),
        lambda: storage.delete_document("document.pdf"),
        storage.storage_backend,
    ):
        with pytest.raises(storage.StorageError, match="required in production"):
            operation()

    assert not list(local_store.iterdir())
