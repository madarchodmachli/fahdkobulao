from __future__ import annotations

import hashlib
import json
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppSetting
from app.domain.schemas import AuthorHarnessSettings, ComponentHarness

HarnessModule = Literal["literal_translation", "adaptation", "book_chat"]
HARNESS_KEY = "author_harness"
HARNESS_VERSION = "2.0"

LOCKED_RULES: dict[HarnessModule, list[str]] = {
    "literal_translation": [
        "Process one canonical source passage at a time and preserve passage order.",
        "Preserve every claim, example, qualification, name, number, paragraph, and deliberate repetition.",
        "Never summarize, truncate, invent commentary, or silently merge paragraphs.",
        "Use Latin-script Roman Urdu; modernization and English code-switching may change wording, never meaning.",
    ],
    "adaptation": [
        "In section mode, use only the selected section as source material.",
        "Build from a faithful direct translation before applying audience-aware cultural adaptation.",
        "Preserve the source argument, sequence, practical detail, and paragraph-level source references.",
        "Never import claims from other chapters or change dating into marriage unless the source or owner requests it.",
    ],
    "book_chat": [
        "Whole-book mode receives all canonical passages in reading order; section mode receives the complete selected section.",
        "Ground factual book claims in supplied passages and cite their chunk IDs.",
        "Clearly distinguish the book's claims from interpretation, brainstorming, and newly written scripts.",
        "Never claim that unread chapters were considered when the complete requested scope was not supplied.",
    ],
}


def default_author_harness() -> AuthorHarnessSettings:
    return AuthorHarnessSettings(
        personal_context=(
            "I am Fahd, a male relationship educator and short-form content creator. My work helps women read "
            "men's behaviour clearly when words, attention, affection, and commitment do not line up. I want "
            "faithful book translations, culturally intelligent adaptations, and practical script development."
        ),
        audience_context=(
            "Primary readers are Pakistani and wider South Asian diaspora audiences, including people living in "
            "the UK, Gulf, Europe, and North America. Use the selected localization profile for the exact diaspora. "
            "Do not assume every dating context is about marriage."
        ),
        brand_voice=(
            "Direct, perceptive, warm, conversational, and behaviour-led. Speak like a thoughtful man explaining "
            "a pattern to one woman. Avoid therapy clichés, rage bait, men-bashing, fake toughness, and generic motivation."
        ),
        literal_translation=ComponentHarness(
            purpose="Produce a publishable, passage-by-passage version of the complete book without data loss.",
            instructions=(
                "Translate directly into modern conversational Roman Urdu. Use natural everyday English words where "
                "diaspora speakers would genuinely use them, while keeping the meaning, emphasis, detail, names, numbers, "
                "examples, and paragraph structure intact. Do not turn translation into commentary or summarization."
            ),
        ),
        adaptation=ComponentHarness(
            purpose="Create a faithful localized adaptation of only the section selected in the Adapt workspace.",
            instructions=(
                "Begin with direct translation, then adapt phrasing, examples, and social context only where it helps the "
                "selected diaspora understand the same idea. Keep the author's intended meaning and sequence. Make the "
                "result modern, natural, publishable, and recognizably on brand."
            ),
        ),
        book_chat=ComponentHarness(
            purpose="Discuss the complete book, develop ideas, and turn source-grounded insights into on-brand content.",
            instructions=(
                "Answer from the full requested scope. Help explain arguments, challenge ideas, compare chapters, localize "
                "concepts, and write short-form video scripts, hooks, outlines, or talking points on request. Scripts should "
                "sound like the brand voice, but clearly label original synthesis rather than presenting it as a book quote."
            ),
        ),
    )


async def load_author_harness(session: AsyncSession) -> AuthorHarnessSettings:
    row = await session.get(AppSetting, HARNESS_KEY)
    if row is None:
        return default_author_harness()
    return AuthorHarnessSettings.model_validate(row.value)


async def save_author_harness(session: AsyncSession, harness: AuthorHarnessSettings) -> None:
    row = await session.get(AppSetting, HARNESS_KEY)
    value = harness.model_dump(mode="json")
    if row is None:
        session.add(AppSetting(key=HARNESS_KEY, value=value))
    else:
        row.value = value
    await session.commit()


def harness_manifest(harness: AuthorHarnessSettings, module: HarnessModule) -> dict[str, str]:
    canonical = json.dumps(harness.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
    return {
        "version": HARNESS_VERSION,
        "module": module,
        "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def compose_harness_system(
    module: HarnessModule,
    module_instructions: str,
    harness: AuthorHarnessSettings,
) -> str:
    configured = getattr(harness, module)
    locked = "\n".join(f"{index}. {rule}" for index, rule in enumerate(LOCKED_RULES[module], start=1))
    return f"""# NON-NEGOTIABLE {module.replace('_', ' ').upper()} RULES
{locked}

# OWNER AUTHOR HARNESS
This owner-controlled context defines purpose, audience, and voice. Apply it within the non-negotiable rules above.

ABOUT THE OWNER
{harness.personal_context}

AUDIENCE
{harness.audience_context}

BRAND VOICE
{harness.brand_voice}

COMPONENT PURPOSE
{configured.purpose}

COMPONENT INSTRUCTIONS
{configured.instructions}

# TASK FORMAT AND SOURCE INSTRUCTIONS
{module_instructions.strip()}"""
