from __future__ import annotations

import zipfile
from pathlib import Path

from scripts.bootstrap_assets import bootstrap, validate_checksums


def _package(tmp_path: Path) -> Path:
    corpus = Path(__file__).resolve().parents[1] / "data/source/talking_to_men_rag"
    archive = tmp_path / "talking_to_men_rag-test.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        for path in corpus.rglob("*"):
            if path.is_file():
                handle.write(path, Path("talking_to_men_rag") / path.relative_to(corpus))
    return archive


def test_zip_asset_discovery(tmp_path: Path) -> None:
    source = _package(tmp_path)
    result = bootstrap(tmp_path, source)
    assert result["chunks"] == 108


def test_canonical_asset_path_created(tmp_path: Path) -> None:
    source = _package(tmp_path)
    bootstrap(tmp_path, source)
    assert (tmp_path / "data/source/talking_to_men_rag/rag/chunks.jsonl").is_file()


def test_checksum_validation() -> None:
    root = Path(__file__).resolve().parents[1] / "data/source/talking_to_men_rag"
    assert validate_checksums(root) == "passed"


def test_jsonl_has_108_records(records: list[dict]) -> None:
    assert len(records) == 108


def test_chunk_ids_are_unique(records: list[dict]) -> None:
    assert len({row["id"] for row in records}) == 108


def test_expected_first_and_last_ids(records: list[dict]) -> None:
    ordered = sorted(records, key=lambda row: (row["section_order"], row["chunk_index"]))
    assert ordered[0]["id"].endswith("foreword-chunk-001")
    assert ordered[-1]["id"].endswith("chapter-27-chunk-005")
