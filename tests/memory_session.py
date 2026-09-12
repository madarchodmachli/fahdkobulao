"""Explicit service-unit-test double, NOT PostgreSQL persistence verification."""
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4
from sqlalchemy import inspect
from sqlalchemy.sql.dml import Delete

from app.db.models import Run, RetrievedChunk, AdaptationProvenance
from app.domain.schemas import AdaptationRequest


class MemoryDatabase:
    def __init__(self, context):
        self.context = context
        self.model = SimpleNamespace(id=uuid4(), display_name="Test model", enabled=True, available=True)
        self.rows = []
        self.saved_runs = {}

    def request(self):
        return AdaptationRequest(target_mode="section", section_id=self.context.target_section_id,
                                 profile_id=self.context.localization_profile.id, model_config_id=self.model.id)

    def session(self):
        return MemorySession(self)


class MemorySession:
    def __init__(self, database):
        self.database = database

    def add(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid4()
        self.database.rows.append(row)

    async def flush(self):
        pass

    async def commit(self):
        for row in self.database.rows:
            if isinstance(row, Run):
                self.database.saved_runs[row.id] = deepcopy({col.key: getattr(row, col.key) for col in inspect(Run).column_attrs})

    async def rollback(self):
        for row in self.database.rows:
            if isinstance(row, Run) and row.id in self.database.saved_runs:
                for name, value in self.database.saved_runs[row.id].items():
                    setattr(row, name, deepcopy(value))

    async def get(self, cls, identity):
        return next((row for row in self.database.rows if isinstance(row, cls) and row.id == identity), None)

    async def execute(self, statement):
        if isinstance(statement, Delete):
            run_id = list(statement.compile().params.values())[0]
            self.database.rows = [row for row in self.database.rows if not (isinstance(row, AdaptationProvenance) and row.run_id == run_id)]
            return None
        entity = statement.column_descriptions[0]["entity"]
        assert entity in (RetrievedChunk, AdaptationProvenance)
        run_id = list(statement.compile().params.values())[0]
        rows = [row for row in self.database.rows if isinstance(row, entity) and row.run_id == run_id]
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))
