from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.db.models import LocalizationProfile
from app.domain.schemas import LocalizationProfileData, ProfileUpdate
from app.services.localization import list_profiles, seed_profiles

router = APIRouter(prefix="/profiles", tags=["profiles"])


@router.get("", response_model=list[LocalizationProfileData])
async def profiles(session: AsyncSession = Depends(get_session)) -> list[LocalizationProfileData]:
    return await list_profiles(session)


@router.put("/{profile_id}", response_model=LocalizationProfileData)
async def update_profile(profile_id: str, update: ProfileUpdate, session: AsyncSession = Depends(get_session)) -> LocalizationProfileData:
    profile = await session.get(LocalizationProfile, profile_id)
    if profile is None:
        raise HTTPException(404, "Profile not found")
    for key, value in update.model_dump(exclude_unset=True).items():
        setattr(profile, key, value)
    await session.commit()
    await session.refresh(profile)
    return LocalizationProfileData.model_validate(profile, from_attributes=True)


@router.post("/{profile_id}/reset", response_model=LocalizationProfileData)
async def reset_profile(profile_id: str, session: AsyncSession = Depends(get_session)) -> LocalizationProfileData:
    await seed_profiles(session, reset_id=profile_id)
    profile = await session.get(LocalizationProfile, profile_id)
    if profile is None:
        raise HTTPException(404, "Profile seed not found")
    return LocalizationProfileData.model_validate(profile, from_attributes=True)

