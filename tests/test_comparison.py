import asyncio

import pytest

from app.services.generation import gather_comparison_tasks


@pytest.mark.asyncio
async def test_provider_failure_does_not_break_comparison() -> None:
    async def success():
        return "completed"
    async def failure():
        raise RuntimeError("provider failed")
    results = await gather_comparison_tasks([success(), failure()])
    assert results[0] == "completed"
    assert isinstance(results[1], RuntimeError)

