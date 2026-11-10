# Prompt governance

Every model call in Roman Urdu Studio uses the same two-layer system prompt and the same audited gateway.

## The two layers

The base layer is `prompts/harness/base.md`. It is the owner-approved Localization Harness and is loaded verbatim. Runtime startup verifies its SHA-256 hash against the approved base-version hash and the stored `prompt_base_versions` record. A missing file, empty file, decoding error, stored-content difference, or hash mismatch blocks all model calls.

The owner addendum is stored in `prompt_addendum_versions`. Versions are append-only. Exactly one version is active. An empty active addendum is valid and means “Base only.” A non-empty addendum is assembled after the base using the fixed versioned separator. Draft versions are never used by model calls.

The Instructions page shows the exact base, active and draft addendum versions, diffs, history, and the effective prompt that the next call will use.

## Changing the base

Changing the base is an explicit release operation:

1. Replace `prompts/harness/base.md` with the complete owner-approved document without reformatting it.
2. Add a new `prompt_base_versions` version rather than changing an existing row.
3. Increment the base version in `app/services/system_prompt.py` and replace the approved SHA-256 constant with the new file hash.
4. Add a migration or release seed for the new immutable base record.
5. Run the hash, assembly, static-gateway, and full application tests.
6. Apply the database migration before deploying the application.

All runs that start after the release use the new base. Earlier `ai_runs` retain their complete assembled prompt and hashes.

## Editing the addendum

Use the Instructions page:

- Save Draft creates an inactive immutable version.
- Publish creates a new active version and deactivates the previous one in one database transaction.
- Publish supplies the active version seen by the editor. A stale version returns HTTP 409 and the interface displays the newer content and a diff without merging.
- Rollback creates a new version containing the selected historical content. It never rewrites history.
- An empty published addendum sends the base alone, without the addendum separator.

An in-progress run keeps the prompt snapshot it started with even if another addendum is published.

## Run audit record

`ai_runs` stores the mode, chapter number, selected server-configured model and fixed parameters, base and addendum versions and hashes, assembled prompt hash, the complete assembled prompt, complete input envelope, output, finish reason, validation results, and status. Model selection changes the provider route only; it never changes or supplements the system prompt.

Output views link to the stored “Prompt used” record. `GET /runs` and `GET /runs/{id}` return the audit records. `POST /runs/{id}/rerun` reproduces a past run through `runAI()` using its verified stored prompt, input envelope, model, and parameters; it creates a new immutable audit row.

## Adding a new AI tool

New tools must call `runAI()` in `app/services/ai_gateway.py`. They must not import a provider SDK, construct a system or developer message, or load a prompt file. Put only task data in `AIRunRequest`:

- `mode`: `adapt_chapter`, `analyze`, or `discuss`
- `chapter_number`, where applicable
- `source_text`
- `draft_text`, when the owner supplied one or a continuation requires it
- `request`, containing the owner’s own message

`adapt_chapter` requires non-empty source text. The gateway assembles and verifies the system prompt, creates the audit row before the provider call, handles continuations, validates chapter output deterministically, retries one hard validation failure, and finalizes the same audit row.

A caller may pass the ID of an enabled model configuration to `runAI()`. The gateway still constructs the system prompt only through `buildSystemPrompt()`. If no model ID is supplied, the primary configuration is the explicit default.

CI statically verifies that the provider call exists only in the gateway and that no other module constructs a literal system message.
