#!/usr/bin/env python3
"""Discover, extract, and validate the immutable canonical corpus package."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Iterable

EXPECTED_CHUNKS = 108
EXPECTED_SECTIONS = 31
EXPECTED_CHAPTERS = 27
EXPECTED_FIRST_ID = "talking-to-men-joao-nogueira-foreword-chunk-001"
EXPECTED_LAST_ID = "talking-to-men-joao-nogueira-chapter-27-chunk-005"


def _search_roots(workspace: Path) -> list[Path]:
    candidates = [
        workspace,
        workspace.parent,
        Path.home() / "Desktop",
        Path.home() / "Downloads",
        Path("/mnt/data"),
        Path("/tmp"),
    ]
    roots: list[Path] = []
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved.exists() and resolved not in roots:
            roots.append(resolved)
    return roots


def discover(pattern: str, roots: Iterable[Path], excluded: Path) -> list[Path]:
    found: set[Path] = set()
    for root in roots:
        try:
            for path in root.rglob(pattern):
                resolved = path.resolve()
                if excluded not in resolved.parents and resolved.is_file():
                    found.add(resolved)
        except (OSError, PermissionError):
            continue
    return sorted(found, key=lambda item: (len(item.parts), str(item)))


def load_jsonl(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def validate_checksums(corpus_root: Path) -> str:
    manifest = corpus_root / "checksums.sha256"
    if not manifest.exists():
        return "not_available"
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected, relative = line.split(maxsplit=1)
        target = corpus_root / relative.strip()
        if not target.is_file():
            raise ValueError(f"Checksum target missing: {relative}")
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Checksum mismatch: {relative}")
    return "passed"


def validate_corpus(corpus_root: Path) -> tuple[list[dict], dict, str]:
    chunks_path = corpus_root / "rag" / "chunks.jsonl"
    if not chunks_path.is_file():
        raise ValueError(f"Canonical chunks file missing: {chunks_path}")
    records = load_jsonl(chunks_path)
    ids = [row.get("id") for row in records]
    section_ids = {row.get("section_id") for row in records}
    chapters = {row.get("chapter_number") for row in records if row.get("chapter_number") is not None}
    if len(records) != EXPECTED_CHUNKS:
        raise ValueError(f"Expected 108 chunks, found {len(records)}")
    if len(set(ids)) != EXPECTED_CHUNKS:
        raise ValueError("Chunk IDs are not unique")
    if len(section_ids) != EXPECTED_SECTIONS:
        raise ValueError(f"Expected 31 sections, found {len(section_ids)}")
    if len(chapters) != EXPECTED_CHAPTERS:
        raise ValueError(f"Expected 27 chapters, found {len(chapters)}")
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    if ordered[0]["id"] != EXPECTED_FIRST_ID or ordered[-1]["id"] != EXPECTED_LAST_ID:
        raise ValueError("Unexpected first or final chunk ID")
    metadata_path = corpus_root / "metadata" / "book.json"
    book = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.exists() else {}
    if book:
        expected = (book.get("chunk_count"), book.get("section_count"), book.get("chapter_count"))
        if expected != (EXPECTED_CHUNKS, EXPECTED_SECTIONS, EXPECTED_CHAPTERS):
            raise ValueError(f"Book metadata counts are invalid: {expected}")
    for required in ("quality_report.json", "sections.json"):
        path = corpus_root / "metadata" / required
        if not path.exists():
            raise ValueError(f"Required metadata missing: {required}")
        json.loads(path.read_text(encoding="utf-8"))
    return ordered, book, validate_checksums(corpus_root)


def _extracted_root(temp_root: Path) -> Path:
    direct = temp_root / "talking_to_men_rag"
    if direct.is_dir():
        return direct
    matches = list(temp_root.rglob("rag/chunks.jsonl"))
    if len(matches) != 1:
        raise ValueError("ZIP must contain exactly one rag/chunks.jsonl")
    return matches[0].parent.parent


def _minimal_fallback(source: Path, destination: Path) -> None:
    records = load_jsonl(source)
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "rag").mkdir(exist_ok=True)
    (destination / "metadata").mkdir(exist_ok=True)
    shutil.copy2(source, destination / "rag" / "chunks.jsonl")
    sections: dict[str, dict] = {}
    for row in records:
        sections.setdefault(row["section_id"], {key: row.get(key) for key in (
            "book_id", "book_title", "author", "section_id", "section_order", "section_type",
            "section_title", "display_title", "chapter_number", "part_number", "part_title",
            "part_heading_explicit", "page_start", "page_end", "source_file", "source_sha256",
            "document_path",
        )})
    chapters = {row.get("chapter_number") for row in records if row.get("chapter_number") is not None}
    first = records[0]
    book = {
        "book_id": first["book_id"], "title": first["book_title"], "author": first.get("author"),
        "source_file": first.get("source_file"), "source_sha256": first.get("source_sha256"),
        "section_count": len(sections), "chapter_count": len(chapters), "chunk_count": len(records),
    }
    quality = {"status": "fallback", "sections": len(sections), "chapters": len(chapters), "chunks": len(records)}
    (destination / "metadata" / "book.json").write_text(json.dumps(book, indent=2) + "\n", encoding="utf-8")
    (destination / "metadata" / "quality_report.json").write_text(json.dumps(quality, indent=2) + "\n", encoding="utf-8")
    ordered_sections = sorted(sections.values(), key=lambda row: row["section_order"])
    (destination / "metadata" / "sections.json").write_text(json.dumps(ordered_sections, indent=2) + "\n", encoding="utf-8")


def bootstrap(workspace: Path, explicit_source: Path | None = None) -> dict:
    destination = workspace / "data" / "source" / "talking_to_men_rag"
    roots = _search_roots(workspace)
    zips = [explicit_source.resolve()] if explicit_source and explicit_source.suffix.lower() == ".zip" else discover("talking_to_men_rag*.zip", roots, destination)
    standalone = [explicit_source.resolve()] if explicit_source and explicit_source.suffix.lower() == ".jsonl" else discover("chunks*.jsonl", roots, destination)
    source_label: Path
    if zips:
        source_label = zips[0]
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="corpus-bootstrap-", dir=destination.parent) as temp_name:
            temp_root = Path(temp_name)
            with zipfile.ZipFile(source_label) as archive:
                archive.extractall(temp_root)
            extracted = _extracted_root(temp_root)
            validate_corpus(extracted)
            if destination.exists():
                shutil.rmtree(destination)
            shutil.copytree(extracted, destination)
    elif not (destination / "rag" / "chunks.jsonl").exists():
        if not standalone:
            raise FileNotFoundError("No talking_to_men_rag*.zip or chunks*.jsonl asset found")
        source_label = standalone[0]
        _minimal_fallback(source_label, destination)
    else:
        source_label = destination

    ordered, book, checksum = validate_corpus(destination)
    if standalone and zips:
        fallback_records = load_jsonl(standalone[0])
        match = len(fallback_records) == 108 and [r["id"] for r in fallback_records] == [r["id"] for r in ordered]
        print(f"Standalone corpus ordered IDs match ZIP: {str(match).lower()}")
    result = {
        "source": str(source_label), "chunks": len(ordered),
        "sections": len({row["section_id"] for row in ordered}),
        "chapters": len({row["chapter_number"] for row in ordered if row.get("chapter_number") is not None}),
        "checksum": checksum, "book": book,
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, help="Optional explicit ZIP or standalone JSONL")
    args = parser.parse_args()
    workspace = Path(__file__).resolve().parents[1]
    try:
        result = bootstrap(workspace, args.source)
    except Exception as exc:
        print(f"Asset bootstrap failed: {exc}", file=sys.stderr)
        return 1
    print("Canonical corpus prepared")
    print(f"Chunks: {result['chunks']}")
    print(f"Sections: {result['sections']}")
    print(f"Chapters: {result['chapters']}")
    print(f"Source: {result['source']}")
    print(f"Checksum validation: {result['checksum']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
