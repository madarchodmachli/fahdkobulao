from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.db.models import TranslationJob, TranslationSegment
from app.domain.schemas import TranslationJobUpdate
from app.services import translations


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self.rows)

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None


class DuplicateSession:
    def __init__(self, chunks, active_id):
        self.chunks = chunks
        self.active_id = active_id

    async def get(self, _model, _identity):
        return SimpleNamespace(enabled=True)

    async def execute(self, _statement):
        return Rows(self.chunks)

    async def scalar(self, _statement):
        return self.active_id


class LockedJobSession:
    def __init__(self, job):
        self.job = job
        self.commits = 0

    async def execute(self, _statement):
        return Rows([self.job])

    async def commit(self):
        self.commits += 1


def test_job_update_requires_a_real_change() -> None:
    with pytest.raises(ValidationError):
        TranslationJobUpdate()


def test_database_metadata_has_active_job_and_processing_guards() -> None:
    job_index = next(index for index in TranslationJob.__table__.indexes if index.name == "translation_jobs_one_active_per_book_idx")
    segment_index = next(index for index in TranslationSegment.__table__.indexes if index.name == "translation_segments_one_processing_per_job_idx")
    assert job_index.unique and "paused" in str(job_index.dialect_options["postgresql"]["where"])
    assert segment_index.unique and "processing" in str(segment_index.dialect_options["postgresql"]["where"])


@pytest.mark.asyncio
async def test_create_returns_existing_active_job_instead_of_duplicate(monkeypatch) -> None:
    active_id = uuid4()
    chunks = [SimpleNamespace(book_id="book", book_title="Book", text="Source")]
    session = DuplicateSession(chunks, active_id)

    async def ready(_session, _model_id):
        return None

    async def load(_session, job_id, *, duplicate_prevented=False):
        return SimpleNamespace(job_id=job_id, duplicate_prevented=duplicate_prevented)

    monkeypatch.setattr(translations, "_ready_model", ready)
    monkeypatch.setattr(translations, "load_translation_job", load)
    result = await translations.create_translation_job(
        session,
        SimpleNamespace(model_config_id=uuid4(), profile_id="profile"),
    )
    assert result.job_id == active_id
    assert result.duplicate_prevented is True


@pytest.mark.asyncio
async def test_pause_is_persisted_and_cancelled_job_cannot_resume(monkeypatch) -> None:
    job = SimpleNamespace(status="running", completed_at=None)
    session = LockedJobSession(job)

    async def load(_session, _job_id):
        return SimpleNamespace(status=job.status)

    monkeypatch.setattr(translations, "load_translation_job", load)
    result = await translations.pause_translation_job(session, uuid4())
    assert result.status == "paused"
    assert session.commits == 1

    job.status = "cancelled"
    with pytest.raises(HTTPException) as exc:
        await translations.resume_translation_job(session, uuid4())
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_active_job_must_be_cancelled_before_delete() -> None:
    session = LockedJobSession(SimpleNamespace(status="paused"))
    with pytest.raises(HTTPException) as exc:
        await translations.delete_translation_job(session, uuid4())
    assert exc.value.status_code == 409
