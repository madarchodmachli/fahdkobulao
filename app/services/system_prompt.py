from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import PROJECT_ROOT
from app.core.exceptions import PromptGovernanceError
from app.db.models import PromptAddendumVersion, PromptBaseVersion
from app.domain.schemas import (
    PromptAddendumResult,
    PromptAddendumVersionResult,
    PromptBaseResult,
    SystemPromptResult,
)

BASE_PATH = PROJECT_ROOT / "prompts/harness/base.md"
BASE_VERSION = 3
BASE_SEED_SHA256 = "0de15a4c108a89f17b7d639b2acd2c9e3e7bcd6811c54f6ec53835e47f66bfc0"
OWNER_ADDENDUM_SEPARATOR = "--- OWNER ADDENDUM (version {version}) ---"
OWNER_ID = "owner"


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_text(value: str) -> str:
    return _sha256_bytes(value.encode("utf-8"))


def _read_base_file() -> tuple[str, str]:
    try:
        raw = BASE_PATH.read_bytes()
    except FileNotFoundError as exc:
        raise PromptGovernanceError(f"Localization Harness is missing: {BASE_PATH}") from exc
    if not raw:
        raise PromptGovernanceError("Localization Harness is empty; all AI calls are blocked")
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PromptGovernanceError("Localization Harness is not valid UTF-8; all AI calls are blocked") from exc
    return content, _sha256_bytes(raw)


async def seed_prompt_governance(session: AsyncSession) -> None:
    content, file_sha256 = _read_base_file()
    if file_sha256 != BASE_SEED_SHA256:
        raise PromptGovernanceError(
            f"Localization Harness hash does not match base version {BASE_VERSION}; add a new approved base version before running AI calls"
        )
    base = (await session.execute(
        select(PromptBaseVersion).where(PromptBaseVersion.version == BASE_VERSION)
    )).scalar_one_or_none()
    if base is None:
        session.add(PromptBaseVersion(
            version=BASE_VERSION,
            content=content,
            sha256=file_sha256,
        ))
    active_count = await session.scalar(
        select(func.count()).select_from(PromptAddendumVersion).where(PromptAddendumVersion.is_active.is_(True))
    ) or 0
    total_count = await session.scalar(select(func.count()).select_from(PromptAddendumVersion)) or 0
    if active_count > 1:
        raise PromptGovernanceError("More than one owner addendum is active; all AI calls are blocked")
    if active_count == 0 and total_count == 0:
        session.add(PromptAddendumVersion(
            version=1,
            content="",
            sha256=_sha256_text(""),
            created_by=OWNER_ID,
            note="Initial base-only version",
            is_active=True,
        ))
    elif active_count == 0:
        raise PromptGovernanceError("No owner addendum is active; all AI calls are blocked")
    await session.commit()


async def _verified_base(session: AsyncSession) -> tuple[PromptBaseVersion, str]:
    content, file_sha256 = _read_base_file()
    base = (await session.execute(
        select(PromptBaseVersion).where(PromptBaseVersion.version == BASE_VERSION)
    )).scalar_one_or_none()
    if base is None:
        raise PromptGovernanceError(f"Base prompt version {BASE_VERSION} is not seeded; all AI calls are blocked")
    stored_content_sha256 = _sha256_text(base.content)
    if (
        base.sha256 != BASE_SEED_SHA256
        or file_sha256 != base.sha256
        or stored_content_sha256 != base.sha256
        or content != base.content
    ):
        raise PromptGovernanceError(
            "Localization Harness verification failed: file, stored content, and approved hash do not match"
        )
    return base, content


async def buildSystemPrompt(session: AsyncSession) -> SystemPromptResult:
    base, base_content = await _verified_base(session)
    active = list((await session.execute(
        select(PromptAddendumVersion).where(PromptAddendumVersion.is_active.is_(True))
    )).scalars().all())
    if len(active) != 1:
        raise PromptGovernanceError(
            f"Expected exactly one active owner addendum, found {len(active)}; all AI calls are blocked"
        )
    addendum = active[0]
    if _sha256_text(addendum.content) != addendum.sha256:
        raise PromptGovernanceError("Active owner addendum hash verification failed; all AI calls are blocked")
    text = base_content
    if addendum.content != "":
        text = (
            f"{base_content}\n\n"
            f"{OWNER_ADDENDUM_SEPARATOR.format(version=addendum.version)}\n"
            f"{addendum.content}"
        )
    return SystemPromptResult(
        text=text,
        baseVersion=base.version,
        baseSha256=base.sha256,
        addendumVersion=addendum.version,
        addendumSha256=addendum.sha256,
        assembledSha256=_sha256_text(text),
    )


async def prompt_base(session: AsyncSession) -> PromptBaseResult:
    base, content = await _verified_base(session)
    return PromptBaseResult(content=content, version=base.version, sha256=base.sha256, verified=True)


def _version_result(row: PromptAddendumVersion) -> PromptAddendumVersionResult:
    return PromptAddendumVersionResult.model_validate(row)


async def prompt_addendum(session: AsyncSession) -> PromptAddendumResult:
    rows = list((await session.execute(
        select(PromptAddendumVersion).order_by(PromptAddendumVersion.version.desc())
    )).scalars().all())
    active = next((row for row in rows if row.is_active), None)
    if active is None:
        raise PromptGovernanceError("No owner addendum is active")
    draft = next((row for row in rows if not row.is_active and row.version > active.version), None)
    return PromptAddendumResult(
        active=_version_result(active),
        draft=_version_result(draft) if draft else None,
        history=[_version_result(row) for row in rows],
    )


async def _next_version(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.coalesce(func.max(PromptAddendumVersion.version), 0))) or 0) + 1


async def save_addendum_draft(session: AsyncSession, content: str, note: str) -> PromptAddendumVersionResult:
    await session.execute(
        select(PromptAddendumVersion.id).order_by(PromptAddendumVersion.version.desc()).limit(1).with_for_update()
    )
    row = PromptAddendumVersion(
        version=await _next_version(session),
        content=content,
        sha256=_sha256_text(content),
        created_by=OWNER_ID,
        note=note,
        is_active=False,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _version_result(row)


async def publish_addendum(
    session: AsyncSession,
    *,
    content: str,
    note: str,
    expected_active_version: int,
) -> PromptAddendumVersionResult:
    # Serialize publishers on the immutable base row so a waiter starts its
    # active-version read after the preceding transaction commits.
    await session.execute(
        select(PromptBaseVersion.id)
        .where(PromptBaseVersion.version == BASE_VERSION)
        .with_for_update()
    )
    active = (await session.execute(
        select(PromptAddendumVersion)
        .where(PromptAddendumVersion.is_active.is_(True))
        .with_for_update()
    )).scalar_one_or_none()
    if active is None:
        raise PromptGovernanceError("No owner addendum is active")
    if active.version != expected_active_version:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "message": "The active addendum changed before this draft was published",
                "active": _version_result(active).model_dump(mode="json"),
            },
        )
    active.is_active = False
    row = PromptAddendumVersion(
        version=await _next_version(session),
        content=content,
        sha256=_sha256_text(content),
        created_by=OWNER_ID,
        note=note,
        is_active=True,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _version_result(row)


async def rollback_addendum(session: AsyncSession, to_version: int) -> PromptAddendumVersionResult:
    source = (await session.execute(
        select(PromptAddendumVersion).where(PromptAddendumVersion.version == to_version)
    )).scalar_one_or_none()
    if source is None:
        raise HTTPException(404, "Addendum version not found")
    await session.execute(
        select(PromptBaseVersion.id)
        .where(PromptBaseVersion.version == BASE_VERSION)
        .with_for_update()
    )
    active = (await session.execute(
        select(PromptAddendumVersion)
        .where(PromptAddendumVersion.is_active.is_(True))
        .with_for_update()
    )).scalar_one_or_none()
    if active is None:
        raise PromptGovernanceError("No owner addendum is active")
    active.is_active = False
    row = PromptAddendumVersion(
        version=await _next_version(session),
        content=source.content,
        sha256=source.sha256,
        created_by=OWNER_ID,
        note=f"Rollback to version {to_version}",
        is_active=True,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _version_result(row)
