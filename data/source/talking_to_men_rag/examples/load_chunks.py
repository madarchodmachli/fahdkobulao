from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator, Any


def load_jsonl(path: str | Path) -> Iterator[dict[str, Any]]:
    """Yield validated RAG chunk records from chunks.jsonl."""
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            required = {"id", "embedding_text", "text", "source_file", "page_start", "page_end"}
            missing = required - record.keys()
            if missing:
                raise ValueError(f"Line {line_number}: missing fields {sorted(missing)}")
            yield record


if __name__ == "__main__":
    chunks_path = Path(__file__).parents[1] / "rag" / "chunks.jsonl"
    chunks = list(load_jsonl(chunks_path))
    print(f"Loaded {len(chunks)} chunks")
    print(chunks[0]["id"])
    print(chunks[0]["embedding_text"][:500])
