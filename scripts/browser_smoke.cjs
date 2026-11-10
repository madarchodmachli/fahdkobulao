/* Browser verification only. API fixtures below never enter the application or database. */
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");

(async () => {
  const browser = await chromium.launch({headless: true, ...(process.env.BROWSER_EXECUTABLE ? {executablePath: process.env.BROWSER_EXECUTABLE} : {})});
  const page = await browser.newPage({viewport: {width: 1440, height: 1050}});
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const base = process.env.STUDIO_TEST_URL || "http://127.0.0.1:8000";
  const skipSetupGate = process.env.SKIP_SETUP_GATE === "1";
  if (!skipSetupGate) {
    await page.goto(base);
    await page.locator("#auth-setup").waitFor({state: "visible"});
    assert.equal(await page.locator("#workspace").isVisible(), false);
    assert.equal((await page.request.get(base + "/runs")).status(), 503);
  }

  // Clearly isolated fixtures exercise interactive UI without claiming live cloud persistence.
  const modelId = "11111111-1111-4111-8111-111111111111";
  const runId = "22222222-2222-4222-8222-222222222222";
  const aiRunId = "88888888-8888-4888-8888-888888888888";
  const jobId = "44444444-4444-4444-8444-444444444444";
  const threadId = "55555555-5555-4555-8555-555555555555";
  const result = {run_id: runId, ai_run_id: aiRunId, model_name: "Browser test model", status: "completed", title: "Baat samajhna", output_markdown: "# Baat samajhna\n\nAap ki baat aham hai.", exportable: true, provenance: [{paragraph_index: 0, paragraph_text: "Aap ki baat aham hai. <script>window.injected=true</script>", source_chunk_ids: ["test-chunk"], transformation_type: "direct_adaptation"}], validation: {passed: true, warnings: [{message: "Review one source marker", span: "12"}]}, usage: {total_tokens: 123, latency_ms: 1000, estimated_cost_usd: null}};
  const basePrompt = "CANONICAL LOCALIZATION HARNESS";
  let activeAddendum = {version: 1, content: "", sha256: "addendumhash", created_at: "2026-09-16T10:00:00Z", created_by: "owner", note: "Initial base-only version", is_active: true};
  let promptHistory = [activeAddendum], promptDraft = null, savedGlossary = false, generation = false, translationCreated = false, translationEdited = false, translationJob = null, chatCreated = false, chatAnswered = false;
  const promptRun = {id: aiRunId, created_at: "2026-09-16T10:00:01Z", mode: "adapt_chapter", chapter_number: 1, model: "test/model", params_json: {temperature: 0.1}, base_version: 1, base_sha256: "basehash", addendum_version: activeAddendum.version, addendum_sha256: activeAddendum.sha256, assembled_prompt_sha256: "assembledhash", assembled_prompt_text: basePrompt, input_text: "[MODE]\nadapt_chapter\n[/MODE]", output_text: result.output_markdown, finish_reason: "stop", validation_json: result.validation, status: "completed"};
  const makeTranslationJob = () => ({job_id: jobId, book_id: "talking-to-men", book_title: "Talking to Men", model_config_id: modelId, profile_id: "neutral", status: "pending", total_segments: 108, completed_segments: 0, flagged_segments: 0, failed_segments: 0, pending_segments: 108, source_words: 1000, source_characters: 6000, translated_words: 0, translated_characters: 0, source_coverage_percent: 0, exact_structural_coverage: false, exportable: false, duplicate_prevented: false, created_at: "2026-09-16T10:00:00Z", updated_at: "2026-09-16T10:00:00Z", completed_at: null, next_segment: {segment_id: "77777777-7777-4777-8777-777777777777", chunk_id: "test-chunk", section_id: "foreword", section_title: "Foreword", section_order: 1, chunk_index: 0, segment_number: 1, status: "pending", source_words: 50, source_characters: 300, loss_flags: []}});
  await page.route(base + "/**", async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.pathname === "/" || url.pathname.startsWith("/assets/")) return route.continue();
    let data;
    switch (url.pathname) {
      case "/auth/status": data = {configured: true, authenticated: true}; break;
      case "/sections": data = [{section_id: "foreword", section_order: 1, display_title: "Foreword", chunk_count: 1, page_start: 1, page_end: 2}]; break;
      case "/sections/foreword/passages": data = [{chunk_id: "test-chunk", section_id: "foreword", section_title: "Foreword", chunk_index: 0, page_start: 1, page_end: 2, text: "The complete original source passage is visible here."}]; break;
      case "/profiles": data = [{id: "neutral", name: "Neutral Roman Urdu", description: "Clear, natural language.", enabled: true, rules: {script: "latin"}}]; break;
      case "/models": data = [
        {id: modelId, display_name: "GPT test model"},
        {id: "33333333-3333-4333-8333-333333333333", display_name: "Claude test model"},
        {id: "99999999-9999-4999-8999-999999999999", display_name: "Gemini test model"},
      ].map(model => ({...model, enabled: true, available: true, role: "generator", parameters: {free_tier: false}})); break;
      case "/generate": generation = true; assert.ok(request.headers()["idempotency-key"]); data = result; break;
      case "/compare": data = {retrieved_chunk_ids: ["test-chunk"], results: [result, result]}; break;
      case "/runs": data = [promptRun]; break;
      case `/runs/${aiRunId}`: data = promptRun; break;
      case "/settings": data = {values: {english_ratio_threshold: 0.25, maximum_consecutive_english_words: 5}, glossary: {variant_to_canonical: {}, preferred_terms: {}, approved_technical_terms: [], settings: {}}, dense_retrieval_enabled: false}; break;
      case "/settings/glossary": savedGlossary = request.method() === "PUT"; data = request.postDataJSON(); break;
      case "/prompt/base": data = {content: basePrompt, version: 1, sha256: "basehash", verified: true}; break;
      case "/prompt/addendum": data = {active: activeAddendum, draft: promptDraft, history: promptHistory}; break;
      case "/prompt/effective": data = {text: activeAddendum.content ? `${basePrompt}\n\n--- OWNER ADDENDUM (version ${activeAddendum.version}) ---\n${activeAddendum.content}` : basePrompt, baseVersion: 1, baseSha256: "basehash", addendumVersion: activeAddendum.version, addendumSha256: activeAddendum.sha256, assembledSha256: "assembledhash"}; break;
      case "/prompt/addendum/draft": promptDraft = {version: 2, content: request.postDataJSON().content, sha256: "drafthash", created_at: "2026-09-16T10:02:00Z", created_by: "owner", note: request.postDataJSON().note, is_active: false}; promptHistory = [promptDraft, activeAddendum]; data = promptDraft; break;
      case "/prompt/addendum/publish": activeAddendum = {version: 3, content: request.postDataJSON().content, sha256: "publishedhash", created_at: "2026-09-16T10:03:00Z", created_by: "owner", note: request.postDataJSON().note, is_active: true}; promptDraft = null; promptHistory = [activeAddendum, ...promptHistory.map(item => ({...item, is_active: false}))]; data = activeAddendum; break;
      case "/usage/summary": data = {requests_today: 3, adaptation_calls_today: 1, translation_calls_today: 1, chat_calls_today: 1, completed_runs: 1, total_tokens_today: 123, estimated_cost_today: 0, roman_urdu_pass_rate: 1, active_runs: 0}; break;
      case "/translations":
        if (request.method() === "POST") { translationCreated = true; translationJob ||= makeTranslationJob(); }
        data = request.method() === "POST" ? translationJob : (translationJob ? [translationJob] : []); break;
      case `/translations/${jobId}`:
        if (request.method() === "PATCH") { translationEdited = true; Object.assign(translationJob, request.postDataJSON()); data = translationJob; }
        else if (request.method() === "DELETE") { translationJob = null; data = {deleted_job_id: jobId}; }
        else data = translationJob;
        break;
      case `/translations/${jobId}/resume`: translationJob.status = "running"; data = translationJob; break;
      case `/translations/${jobId}/pause`: translationJob.status = "paused"; data = translationJob; break;
      case `/translations/${jobId}/cancel`: translationJob.status = "cancelled"; translationJob.completed_at = "2026-09-16T10:01:00Z"; data = translationJob; break;
      case `/translations/${jobId}/next`:
        translationJob.next_segment.status = "processing";
        await new Promise(resolve => setTimeout(resolve, 2500));
        translationJob.completed_segments = 1; translationJob.pending_segments = 107; translationJob.source_coverage_percent = 0.92;
        translationJob.next_segment = {...translationJob.next_segment, chunk_id: "test-chunk-2", segment_number: 2, status: "pending"};
        data = translationJob;
        break;
      case "/chat/threads":
        if (request.method() === "POST") chatCreated = true;
        data = request.method() === "POST" ? {thread_id: threadId, title: "Explain the main idea", scope: "whole_book", section_id: null, model_config_id: modelId, profile_id: "neutral", created_at: "2026-09-16T10:00:00Z", updated_at: "2026-09-16T10:00:00Z", messages: []} : []; break;
      case `/chat/threads/${threadId}/messages`: chatAnswered = true; data = {message_id: "66666666-6666-4666-8666-666666666666", ai_run_id: aiRunId, role: "assistant", content: "The book's main idea, grounded in the source.", status: "completed", source_chunk_ids: Array.from({length: 108}, (_, index) => `test-chunk-${index + 1}`), context_chunk_count: 108, expected_chunk_count: 108, context_section_count: 31, context_complete: true, created_at: "2026-09-16T10:00:01Z", usage: {total_tokens: 20}}; break;
      default: throw new Error("Unexpected test request: " + url.pathname);
    }
    return route.fulfill({status: 200, contentType: "application/json", body: JSON.stringify(data)});
  });
  if (skipSetupGate) await page.goto(base);
  else await page.reload();
  await page.locator("#generate-button:not([disabled])").waitFor();
  assert.equal(await page.locator("#adapt-model").isVisible(), true);
  assert.equal(await page.locator("#adapt-model option").count(), 3);
  assert.deepEqual(await page.locator("#adapt-model option").allTextContents(), ["GPT test model", "Claude test model", "Gemini test model"]);
  const outputDir = path.resolve("exports/browser-check"); fs.mkdirSync(outputDir, {recursive: true});
  await page.screenshot({path: path.join(outputDir, "desktop.png"), fullPage: true});
  await page.locator("#generate-button").click();
  await page.locator("#adapt-output .run-actions").waitFor();
  assert.ok(generation);
  assert.equal(await page.evaluate(() => window.injected), undefined);
  await page.locator('[data-page="library"]').first().click();
  await page.locator("#section-list .section-card").click();
  await page.locator("#reader-dialog[open]").waitFor();
  await page.getByText("The complete original source passage is visible here.", {exact: true}).waitFor();
  assert.ok((await page.locator("#reader-content").textContent()).includes("complete original source passage"));
  await page.locator("#close-reader").click();
  await page.locator("#history-tab").click();
  await page.locator("#history-list .run-row").click();
  await page.locator("#prompt-dialog[open]").waitFor();
  await page.locator("#close-prompt-dialog").click();
  await page.locator('[data-page="translate"]').click();
  await page.locator("#translation-create").click();
  await page.locator("#translation-jobs").getByText("0 of 108 passages", {exact: false}).waitFor();
  assert.ok(translationCreated);
  assert.equal(await page.locator("#translation-create").isDisabled(), true);
  await page.getByRole("button", {name: "Start translating"}).click();
  await page.getByText("Translating passage 1 of 108", {exact: true}).waitFor();
  await page.getByRole("button", {name: "Pause after this passage"}).click();
  await page.getByText("Paused", {exact: true}).waitFor();
  await page.getByRole("button", {name: "Edit settings"}).waitFor();
  await page.screenshot({path: path.join(outputDir, "translation-manager.png"), fullPage: true, animations: "disabled"});
  await page.getByRole("button", {name: "Edit settings"}).click();
  await page.locator("#translation-edit-dialog[open]").waitFor();
  await page.locator('#translation-edit-form button[type="submit"]').click();
  await page.getByText("Settings updated for remaining passages", {exact: true}).waitFor();
  assert.ok(translationEdited);
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", {name: "Cancel job"}).click();
  await page.getByText("Cancelled", {exact: true}).waitFor();
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", {name: "Delete", exact: true}).click();
  await page.getByText("No translation yet. Choose your model and cultural profile to begin.", {exact: true}).waitFor();
  await page.locator('[data-page="chat"]').click();
  await page.locator("#chat-input").fill("Explain the main idea");
  await page.locator("#chat-send").click();
  await page.getByText("The book's main idea, grounded in the source.", {exact: true}).waitFor();
  await page.getByText("Complete context: 108/108 passages across 31 sections", {exact: true}).waitFor();
  assert.ok(chatCreated && chatAnswered);
  await page.locator('[data-page="instructions"]').first().click();
  await page.locator("#base-content").waitFor();
  assert.equal(await page.locator("#base-content").textContent(), basePrompt);
  await page.locator("#addendum-content").fill("Use the owner-approved campaign context.");
  await page.locator("#addendum-note").fill("Browser test");
  await page.locator("#addendum-save-draft").click();
  await page.getByText("Draft v2 saved. It is not active.", {exact: true}).waitFor();
  await page.locator("#addendum-publish").click();
  await page.getByText("Addendum v3 published", {exact: true}).waitFor();
  await page.screenshot({path: path.join(outputDir, "instructions.png"), fullPage: true, animations: "disabled"});
  await page.locator('[data-page="settings"]').first().click();
  await page.locator("#page-settings:not([hidden])").waitFor();
  await page.locator("#glossary-form summary").click();
  await page.locator("#glossary-json").fill(JSON.stringify({variant_to_canonical: {}, preferred_terms: {}, approved_technical_terms: [], settings: {}}));
  await page.locator('#glossary-form button[type="submit"]').click();
  await page.getByText("Glossary saved", {exact: true}).waitFor();
  assert.ok(savedGlossary);
  assert.ok((await page.locator("#api-example").textContent()).includes("$WORKFLOW_API_TOKEN"));
  await page.setViewportSize({width: 390, height: 844});
  await page.locator("#mobile-menu").click();
  await page.locator('[data-page="adapt"]').first().click();
  await page.waitForFunction(() => document.getElementById("sidebar").getBoundingClientRect().right <= 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
  await page.screenshot({path: path.join(outputDir, "mobile.png"), fullPage: true, animations: "disabled"});
  assert.deepEqual(errors, []);
  console.log("PASS: prompt governance, live translation controls, reader, complete-context chat, generation, audit history, glossary, API, responsive layout, and HTML injection checks.");
  await browser.close();
})().catch(error => { console.error(error); process.exitCode = 1; });
