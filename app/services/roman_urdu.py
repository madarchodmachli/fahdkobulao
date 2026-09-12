from __future__ import annotations

import re
import unicodedata
from typing import Any

from pydantic import ValidationError
from wordfreq import zipf_frequency

from app.domain.schemas import ContextPack, GeneratedAdaptation, RomanUrduGlossary, ValidationBundle, ValidationResult
from app.services.asset_loader import load_glossary, load_lexicon

ARABIC_SCRIPT = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
DEVANAGARI_SCRIPT = re.compile(r"[\u0900-\u097F]")
LATIN_TOKEN = re.compile(r"[A-Za-z']+")
ALLOWED_TRANSFORMATIONS = {"direct_adaptation", "cultural_substitution", "localization_addition"}


def script_check(text: str) -> ValidationResult:
    arabic = bool(ARABIC_SCRIPT.search(text))
    devanagari = bool(DEVANAGARI_SCRIPT.search(text))
    disallowed = set()
    latin_found = False
    latin_base = False
    for character in unicodedata.normalize("NFC", text):
        category = unicodedata.category(character)
        if category.startswith("L"):
            latin_base = "LATIN" in unicodedata.name(character, "")
            latin_found |= latin_base
            if not latin_base:
                disallowed.add(f"U+{ord(character):04X}")
        elif category.startswith("M"):
            if not latin_base:
                disallowed.add(f"U+{ord(character):04X}")
        else:
            latin_base = False
            if category.startswith("C") and character not in "\n\r\t":
                disallowed.add(f"U+{ord(character):04X}")
    return ValidationResult(
        passed=latin_found and not disallowed,
        details={"arabic_script_found": arabic, "devanagari_script_found": devanagari,
                 "latin_letters_found": latin_found, "disallowed_codepoints": sorted(disallowed)},
    )


def english_ratio_check(
    text: str,
    lexicon: set[str] | None = None,
    approved_terms: set[str] | None = None,
    threshold: float = 0.25,
    maximum_consecutive: int = 5,
) -> ValidationResult:
    lexicon = lexicon if lexicon is not None else load_lexicon()
    approved_terms = approved_terms or set()
    tokens = LATIN_TOKEN.findall(text.lower())
    flags = [token not in lexicon and token not in approved_terms and zipf_frequency(token, "en") >= 3.0 for token in tokens]
    english_tokens = [token for token, likely in zip(tokens, flags, strict=True) if likely]
    longest = current = 0
    for likely in flags:
        current = current + 1 if likely else 0
        longest = max(longest, current)
    ratio = len(english_tokens) / max(len(tokens), 1)
    return ValidationResult(
        passed=ratio <= threshold and longest <= maximum_consecutive,
        details={"ratio": ratio, "threshold": threshold, "english_tokens": english_tokens, "longest_english_run": longest},
    )


def glossary_check(text: str, glossary: RomanUrduGlossary | None = None) -> ValidationResult:
    glossary = glossary or load_glossary()
    tokens = set(LATIN_TOKEN.findall(text.lower()))
    violations = [
        {"found": found, "expected": expected}
        for found, expected in glossary.variant_to_canonical.items()
        if found.lower() in tokens
    ]
    return ValidationResult(passed=not violations, details={"violations": violations})


def structure_check(candidate: GeneratedAdaptation | dict[str, Any], valid_chunk_ids: set[str]) -> ValidationResult:
    try:
        generated = candidate if isinstance(candidate, GeneratedAdaptation) else GeneratedAdaptation.model_validate(candidate)
    except ValidationError as exc:
        return ValidationResult(passed=False, details={"errors": exc.errors(include_url=False)})
    errors: list[str] = []
    if not generated.title.strip():
        errors.append("title is blank")
    for index, paragraph in enumerate(generated.paragraphs):
        if not paragraph.text.strip():
            errors.append(f"paragraph {index} is blank")
        unknown = sorted(set(paragraph.source_chunk_ids) - valid_chunk_ids)
        if unknown:
            errors.append(f"paragraph {index} has unknown source IDs: {unknown}")
        if paragraph.transformation_type not in ALLOWED_TRANSFORMATIONS:
            errors.append(f"paragraph {index} has invalid transformation type")
        lowered = paragraph.text.lower()
        if "source_chunk_ids" in lowered or "retrieval_score" in lowered or lowered.lstrip().startswith("{"):
            errors.append(f"paragraph {index} includes implementation metadata")
    return ValidationResult(passed=not errors, details={"errors": errors})


def validate_generated_adaptation(
    generated: GeneratedAdaptation, context: ContextPack, original: GeneratedAdaptation | None = None,
) -> ValidationBundle:
    reader_text = generated.title + "\n" + "\n".join(item.text for item in generated.paragraphs)
    glossary = context.glossary
    settings = glossary.settings
    reader_fields = {"title": generated.title, **{f"paragraph_{i}": p.text for i, p in enumerate(generated.paragraphs)}}
    script_fields = {name: script_check(text) for name, text in reader_fields.items()}
    script = script_check(reader_text)
    script.passed = all(check.passed for check in script_fields.values())
    script.details["invalid_fields"] = [name for name, check in script_fields.items() if not check.passed]
    english = english_ratio_check(
        reader_text,
        approved_terms={term.lower() for term in glossary.approved_technical_terms},
        threshold=float(settings.get("english_ratio_threshold", 0.25)),
        maximum_consecutive=int(settings.get("maximum_consecutive_english_words", 5)),
    )
    glossary_result = glossary_check(reader_text, glossary)
    structure = structure_check(generated, {item.chunk_id for item in context.source_passages})
    if original is not None:
        original_provenance = [(p.source_chunk_ids, p.transformation_type) for p in original.paragraphs]
        repaired_provenance = [(p.source_chunk_ids, p.transformation_type) for p in generated.paragraphs]
        if original_provenance != repaired_provenance:
            structure.passed = False
            structure.details.setdefault("errors", []).append("Language repair changed paragraph provenance or paragraph count")
    passed = all(item.passed for item in (script, english, glossary_result, structure))
    return ValidationBundle(
        passed=passed,
        script_check=script,
        english_ratio_check=english,
        glossary_check=glossary_result,
        structure_check=structure,
    )
