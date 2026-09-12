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
  await page.goto(base);
  await page.locator("#auth-setup").waitFor({state: "visible"});
  assert.equal(await page.locator("#workspace").isVisible(), false);
  assert.equal((await page.request.get(base + "/runs")).status(), 503);

  // Clearly isolated fixtures exercise interactive UI without claiming live cloud persistence.
  const modelId = "11111111-1111-4111-8111-111111111111";
  const runId = "22222222-2222-4222-8222-222222222222";
  const result = {run_id: runId, model_name: "Browser test model", status: "completed", title: "Baat samajhna", output_markdown: "# Baat samajhna\n\nAap ki baat aham hai.", exportable: true, provenance: [{paragraph_index: 0, paragraph_text: "Aap ki baat aham hai. <script>window.injected=true</script>", source_chunk_ids: ["test-chunk"], transformation_type: "direct_adaptation"}], validation: {passed: true}, usage: {total_tokens: 123, latency_ms: 1000, estimated_cost_usd: null}};
  let savedGlossary = false, generation = false;
  await page.route(base + "/**", async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.pathname === "/" || url.pathname.startsWith("/assets/")) return route.continue();
    let data;
    switch (url.pathname) {
      case "/auth/status": data = {configured: true, authenticated: true}; break;
      case "/sections": data = [{section_id: "foreword", section_order: 1, display_title: "Foreword", chunk_count: 1, page_start: 1, page_end: 2}]; break;
      case "/profiles": data = [{id: "neutral", name: "Neutral Roman Urdu", description: "Clear, natural language.", enabled: true, rules: {script: "latin"}}]; break;
      case "/models": data = [1, 2].map((n) => ({id: n === 1 ? modelId : "33333333-3333-4333-8333-333333333333", display_name: "Test model " + n, enabled: true, available: true, role: "generator", parameters: {free_tier: true}})); break;
      case "/generate": generation = true; assert.ok(request.headers()["idempotency-key"]); data = result; break;
      case "/compare": data = {retrieved_chunk_ids: ["test-chunk"], results: [result, result]}; break;
      case "/runs": data = [{run_id: runId, status: "completed", target_section_id: "foreword", started_at: "2026-09-12T10:00:00Z"}]; break;
      case `/runs/${runId}`: data = result; break;
      case "/settings": data = {values: {english_ratio_threshold: 0.25, maximum_consecutive_english_words: 5}, glossary: {variant_to_canonical: {}, preferred_terms: {}, approved_technical_terms: [], settings: {}}, dense_retrieval_enabled: false}; break;
      case "/settings/glossary": savedGlossary = request.method() === "PUT"; data = request.postDataJSON(); break;
      case "/usage/summary": data = {requests_today: 1, completed_runs: 1, total_tokens_today: 123, estimated_cost_today: 0, roman_urdu_pass_rate: 1, active_runs: 0}; break;
      default: throw new Error("Unexpected test request: " + url.pathname);
    }
    return route.fulfill({status: 200, contentType: "application/json", body: JSON.stringify(data)});
  });
  await page.reload();
  await page.locator("#generate-button:not([disabled])").waitFor();
  const outputDir = path.resolve("exports/browser-check"); fs.mkdirSync(outputDir, {recursive: true});
  await page.screenshot({path: path.join(outputDir, "desktop.png"), fullPage: true});
  await page.locator("#generate-button").click();
  await page.locator("#adapt-output .run-actions").waitFor();
  assert.ok(generation);
  assert.equal(await page.evaluate(() => window.injected), undefined);
  await page.locator('[data-page="library"]').first().click();
  await page.locator("#history-tab").click();
  await page.locator("#history-list .run-row").click();
  await page.locator("#run-dialog[open]").waitFor();
  await page.locator("#close-run").click();
  await page.locator('[data-page="compare"]').click();
  for (const input of await page.locator("#compare-models input").all()) await input.check();
  await page.locator("#compare-button").click();
  await page.locator("#compare-output .comparison-grid").waitFor();
  assert.equal(await page.locator("#compare-output .run-result").count(), 2);
  await page.locator('[data-page="settings"]').first().click();
  await page.locator("#glossary-form summary").click();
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
  console.log("PASS: real setup gate; fixture-backed desktop/mobile generation, history, comparison, glossary save, API example, and HTML injection checks.");
  await browser.close();
})().catch(error => { console.error(error); process.exitCode = 1; });
