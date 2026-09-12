# Talking To Men - RAG-ready corpus

This package was extracted from `Talking To Men(7).pdf` and split at true section/chapter heading positions rather than page boundaries.

## Contents

- `documents/`: one Markdown document per foreword, introduction, explicit part introduction, and chapter.
- `rag/chunks.jsonl`: primary ingestion file; one JSON object per retrieval chunk.
- `rag/chunks.csv`: spreadsheet-compatible copy of the chunk data.
- `rag/documents.jsonl`: full section documents for hierarchical or parent-document retrieval.
- `rag/pages.jsonl`: page-level text for page-grounded retrieval and verification.
- `metadata/book.json`: book and chunking metadata.
- `metadata/sections.json`: section-level metadata.
- `manifests/sections.csv`: section/page-range manifest.
- `manifests/chapter_outline.md`: readable outline.
- `examples/load_chunks.py`: dependency-free JSONL loader example.

## Recommended ingestion

Embed `embedding_text`; store `text` as the returned passage and retain all other fields as vector-store metadata. Use `id` as the stable point/document identifier.

Suggested metadata filters: `chapter_number`, `part_number`, `section_type`, `page_start`, and `page_end`.

## Chunking

- Strategy: paragraph-aware sliding window.
- Maximum: 520 words per chunk.
- Overlap target: approximately 80 words, expanded to preserve paragraph boundaries.
- `token_count_estimate` is model-agnostic. Retokenize `embedding_text` with the exact tokenizer used by your embedding model before applying hard token limits.

## Structural note

The source explicitly prints Part II and Part III headings. Part I and Part IV metadata are inferred from the Introduction's four-part description because standalone `PART I` and `PART IV` headings are absent in the body. Part IV is assigned from Chapter 12, where scenario/script examples begin.

## Citation provenance

Every document and chunk includes the original filename, SHA-256 hash, and source page range. The original PDF is not duplicated in this package.
