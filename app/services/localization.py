from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import LocalizationProfile
from app.domain.schemas import LocalizationProfileData
from app.services.asset_loader import load_profiles_seed


async def seed_profiles(session: AsyncSession, reset_id: str | None = None) -> None:
    seeds = load_profiles_seed()
    for profile_id, value in seeds.items():
        if reset_id and profile_id != reset_id:
            continue
        profile = await session.get(LocalizationProfile, profile_id)
        examples = value.get("examples", [])
        if profile is None:
            profile = LocalizationProfile(id=profile_id, name=value["name"], description=value.get("description"), rules=value["rules"], examples=examples, enabled=value.get("enabled", True))
            session.add(profile)
        elif reset_id:
            profile.name = value["name"]
            profile.description = value.get("description")
            profile.rules = value["rules"]
            profile.examples = examples
            profile.enabled = value.get("enabled", True)
    await session.commit()


async def get_profile(session: AsyncSession, profile_id: str) -> LocalizationProfileData:
    profile = await session.get(LocalizationProfile, profile_id)
    if profile is None:
        raise ValueError(f"Unknown localization profile: {profile_id}")
    return LocalizationProfileData.model_validate(profile, from_attributes=True)


async def list_profiles(session: AsyncSession) -> list[LocalizationProfileData]:
    rows = (await session.execute(select(LocalizationProfile).order_by(LocalizationProfile.name))).scalars().all()
    return [LocalizationProfileData.model_validate(row, from_attributes=True) for row in rows]

