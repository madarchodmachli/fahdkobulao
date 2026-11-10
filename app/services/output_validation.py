from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.services.ai_config import CALL_TO_ACTION_PHRASES

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
ARABIC_URDU = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")
WORD = re.compile(r"\b[\w'-]+\b", re.UNICODE)
TUM_FORMS = frozenset({"tum", "tumhein", "tumhara", "tumhari", "tumhare"})
AAP_FORMS = frozenset({"aap", "aapko", "aapka", "aapki", "aapke"})


def contract_headings(base_text: str) -> dict[str, str]:
    section = re.search(r"(?ms)^24\. DEFAULT OUTPUT CONTRACT\s*$.*?(?=^25\.)", base_text)
    if section is None:
        raise ValueError("Localization Harness section 24 could not be found")
    headings = {
        match.group(1): match.group(2).strip()
        for match in re.finditer(r"(?m)^([ABC])\.\s+(.+?)\s*$", section.group(0))
    }
    if headings and set(headings) != {"A", "B", "C"}:
        raise ValueError("Localization Harness section 24 does not define the A, B, and C headings")
    return headings


def _heading_pattern(letter: str, title: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?m)^\s*(?:#{{1,6}}\s*)?{letter}\.\s+{re.escape(title)}\s*$"
    )


def split_contract(output: str, base_text: str) -> tuple[dict[str, str], dict[str, str]]:
    headings = contract_headings(base_text)
    if not headings:
        return headings, {"A": output.strip(), "B": "", "C": ""}
    matches = {letter: _heading_pattern(letter, title).search(output) for letter, title in headings.items()}
    if any(match is None for match in matches.values()):
        return headings, {}
    a, b, c = matches["A"], matches["B"], matches["C"]
    assert a and b and c
    if not (a.start() < b.start() < c.start()):
        return headings, {}
    return headings, {
        "A": output[a.end():b.start()].strip(),
        "B": output[b.end():c.start()].strip(),
        "C": output[c.end():].strip(),
    }


def _issue(code: str, message: str, span: str = "") -> dict[str, str]:
    return {"code": code, "message": message, "span": span[:500]}


def _paragraphs(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", item).strip() for item in re.split(r"\n\s*\n", text) if item.strip()]


def _outside_dialogue(text: str) -> str:
    return re.sub(r'["“”‘’].*?["“”‘’]', " ", text, flags=re.S)


def _source_markers(source: str) -> list[str]:
    numbers = re.findall(r"\b\d[\d,.:/%+-]*\b", source)
    credentials = re.findall(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|https?://\S+", source)
    names: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", source):
        tokens = re.findall(r"\b[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'’-]{2,}\b", sentence)
        names.extend(tokens[1:] if len(tokens) > 1 else [])
    return list(dict.fromkeys(numbers + credentials + names))


def validate_adapt_chapter(output: str, source_text: str, base_text: str) -> dict[str, Any]:
    hard: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    headings, sections = split_contract(output, base_text)
    if not sections:
        hard.append(_issue(
            "missing_output_contract",
            "Output does not contain the three section-24 headings in A, B, C order",
            " | ".join(f"{key}. {value}" for key, value in headings.items()),
        ))
        return {"passed": False, "hard_failures": hard, "warnings": warnings, "sections": {}}

    section_a, section_b, section_c = sections["A"], sections["B"], sections["C"]
    disallowed = DEVANAGARI.search(section_a) or ARABIC_URDU.search(section_a)
    if disallowed:
        start = max(0, disallowed.start() - 80)
        hard.append(_issue(
            "non_latin_script_in_section_a",
            "Section A contains Devanagari or Arabic/Urdu script",
            section_a[start:disallowed.end() + 80],
        ))

    for key in ("B", "C") if headings else ():
        title = headings[key]
        found = re.search(re.escape(title), section_a, re.I)
        if found:
            hard.append(_issue(
                "editorial_text_inside_section_a",
                f"Section {key} heading text appears inside section A",
                section_a[max(0, found.start() - 80):found.end() + 80],
            ))

    normalized = _paragraphs(section_a)
    eligible = [item for item in normalized if len(WORD.findall(item)) >= 20]
    duplicates = [item for item, count in Counter(eligible).items() if count > 1]
    if duplicates:
        hard.append(_issue(
            "duplicated_paragraph_in_section_a",
            "Section A contains an exact duplicated paragraph of at least 20 words",
            duplicates[0],
        ))

    lowered_a = section_a.casefold()
    for phrase in CALL_TO_ACTION_PHRASES:
        if phrase.casefold() in lowered_a:
            hard.append(_issue(
                "marketing_phrase_in_section_a",
                "Section A contains a configured call-to-action or marketing phrase",
                phrase,
            ))
            break

    source_words = len(WORD.findall(source_text))
    output_words = len(WORD.findall(section_a))
    ratio = output_words / max(source_words, 1)
    if ratio < 0.70 or ratio > 1.60:
        warnings.append(_issue(
            "section_a_word_count_ratio",
            f"Section A word count is {ratio:.1%} of the source",
            f"source={source_words}; section_a={output_words}",
        ))

    dialogue_free = _outside_dialogue(section_a).casefold()
    tokens = WORD.findall(dialogue_free)
    tum_count = sum(token in TUM_FORMS for token in tokens)
    aap_count = sum(token in AAP_FORMS for token in tokens)
    if tum_count and aap_count and min(tum_count, aap_count) / (tum_count + aap_count) > 0.10:
        warnings.append(_issue(
            "mixed_reader_address",
            "Section A heavily mixes tum and aap forms outside quoted dialogue",
            f"tum_forms={tum_count}; aap_forms={aap_count}",
        ))

    missing_markers = [item for item in _source_markers(source_text) if item.casefold() not in section_a.casefold()]
    if missing_markers:
        warnings.append(_issue(
            "missing_digits_names_or_credentials",
            "Numbers, names, or credentials from the source may be missing from section A",
            ", ".join(missing_markers[:25]),
        ))

    if headings and not section_c.strip():
        warnings.append(_issue("empty_fidelity_report", "Section C is empty", headings["C"]))

    return {
        "passed": not hard,
        "hard_failures": hard,
        "warnings": warnings,
        "headings": headings,
        "sections": sections,
    }


def retry_failure_block(validation: dict[str, Any]) -> str:
    lines = ["[VALIDATION_FAILURES]"]
    for failure in validation.get("hard_failures", []):
        lines.append(f"[{failure['code']}]")
        lines.append(failure.get("span", ""))
        lines.append(f"[/{failure['code']}]")
    lines.append("[/VALIDATION_FAILURES]")
    return "\n".join(lines)


def adapted_text(output: str, base_text: str) -> str:
    _, sections = split_contract(output, base_text)
    return sections.get("A", "")
