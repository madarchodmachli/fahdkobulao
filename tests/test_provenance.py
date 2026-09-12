from uuid import uuid4

import pytest

from app.domain.schemas import GeneratedAdaptation
from app.services.provenance import persist_provenance


class FakeSession:
    def __init__(self):
        self.added = []

    async def execute(self, _statement):
        return None

    def add(self, item):
        self.added.append(item)


@pytest.mark.asyncio
async def test_provenance_is_persisted(context) -> None:
    generated = GeneratedAdaptation.model_validate({
        "title": "Saaf Rishta",
        "paragraphs": [{
            "text": "Aap ka rishta saaf ho.", "source_chunk_ids": [context.source_passages[0].chunk_id],
            "transformation_type": "direct_adaptation",
        }],
    })
    session = FakeSession()
    await persist_provenance(session, uuid4(), generated)
    assert len(session.added) == 1
    assert session.added[0].source_chunk_ids == [context.source_passages[0].chunk_id]
