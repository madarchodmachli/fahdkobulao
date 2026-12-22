"use strict";
// No provider keys or workflow tokens are stored in the browser.
const $ = id => document.getElementById(id);
const state = {sections: [], profiles: [], models: [], prompt: null, promptDirty: false, page: "adapt", offset: 0, busy: false, translationRunner: null, translationPollBusy: false, activeTranslationJob: null, activeThread: null, freeOnlyMode: true};
const labels = {adapt: "Adapt", library: "Library", chat: "Book chat", instructions: "Instructions", harness: "Localization Harness", compare: "Compare models", usage: "Usage", settings: "Settings & API"};
function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = String(text);
  if (className) el.className = className;
  return el;
}
function notice(message) { $("global-notice").textContent = message; $("global-notice").hidden = !message; }
let toastTimer;
function toast(message) {
  clearTimeout(toastTimer);
  $("toast").textContent = message;
  $("toast").hidden = false;
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 4000);
}
async function api(path, options = {}) {
  const response = await fetch(path, {credentials: "same-origin", ...options, headers: {"Content-Type": "application/json", ...options.headers}});
  const raw = await response.text();
  let data = {};
  try { data = JSON.parse(raw); } catch {}
  if (!response.ok) {
    if (response.status === 401) { $("workspace").hidden = true; $("auth-screen").hidden = false; }
    const detail = data.error?.message || data.detail || `Request failed with HTTP ${response.status}: ${raw.slice(0, 300) || "empty response"}`;
    const error = new Error(typeof detail === "string" ? detail : "Please check the form values and try again.");
    error.status = response.status; error.payload = data; throw error;
  }
  return data;
}
const put = (path, data) => api(path, {method: "PUT", body: JSON.stringify(data)});
function action(fn) { return async event => { try { await fn(event); } catch (err) { notice(err.message); } }; }
function options(id, items, value, label) {
  const select = $(id), previous = select.value;
  select.replaceChildren(...items.map(item => { const el = node("option", label(item)); el.value = item[value]; return el; }));
  if (!items.length) { const el = node("option", "None available"); el.value = ""; select.append(el); }
  if (items.some(item => String(item[value]) === previous)) select.value = previous;
  select.disabled = !items.length;
}
function modes() {
  const section = $("compare-mode").value === "section";
  $("compare-section-field").hidden = !section;
  $("compare-scenario-field").hidden = section;
  $("compare-section").required = section;
  $("compare-scenario").required = !section;
}
function readyButtons() {
  $("generate-button").disabled = state.busy || !$("adapt-model").value || !$("adapt-section").value;
  const count = document.querySelectorAll('#compare-models input:checked').length;
  $("compare-button").disabled = state.busy || count < 2 || count > 3 || !$("compare-profile").value;
}
function renderSections() {
  const term = $("section-search").value.toLowerCase();
  $("section-list").replaceChildren(...state.sections.filter(s => s.display_title.toLowerCase().includes(term)).map(s => {
    const card = node("button", null, "section-card"); card.type = "button";
    card.append(node("span", String(s.section_order).padStart(2, "0"), "section-number"));
    const detail = node("div"); detail.append(node("h3", s.display_title), node("p", `${s.chunk_count} source passages · pages ${s.page_start ?? "—"}–${s.page_end ?? "—"}`, "muted"));
    card.append(detail, node("span", "↗", "arrow"));
    card.onclick = action(() => openReader(s));
    return card;
  }));
}
function editProfile() {
  const profile = state.profiles.find(p => p.id === $("settings-profile").value);
  if (!profile) return;
  $("settings-profile-description").value = profile.description || "";
  $("settings-profile-rules").value = JSON.stringify(profile.rules, null, 2);
  $("settings-profile-enabled").checked = profile.enabled;
}
async function loadWorkspace() {
  notice("");
  const [sections, profiles, models] = await Promise.all([api("/sections"), api("/profiles"), api("/models")]);
  Object.assign(state, {sections, profiles, models});
  for (const id of ["adapt-section", "compare-section", "chat-section"]) options(id, sections, "section_id", s => s.display_title);
  for (const id of ["compare-profile", "translation-profile", "chat-profile"]) options(id, profiles.filter(p => p.enabled), "id", p => p.name);
  options("settings-profile", profiles, "id", p => p.name); editProfile();
  const available = models.filter(m => m.enabled && m.available && m.role === "generator");
  options("adapt-model", available, "id", m => m.display_name);
  options("translation-model", available, "id", m => m.display_name);
  options("chat-model", available, "id", m => m.display_name);
  $("model-notice").hidden = !!available.length;
  $("model-notice").textContent = "No generation model is ready. Configure a model ID and credentials in your server environment, sync the registry, then test the connection.";
  $("compare-models").replaceChildren(...available.map(m => {
    const label = node("label", null, "model-choice"), input = node("input"); input.type = "checkbox"; input.value = m.id; input.onchange = readyButtons;
    label.append(input, node("span", m.display_name)); return label;
  }));
  const count = sections.reduce((sum, s) => sum + s.chunk_count, 0);
  $("sidebar-corpus").textContent = `${sections.length} sections · ${count} passages`;
  $("collection-summary").textContent = `${sections.length} sections, ${count} original source passages. Preserved in reading order.`;
  $("connection-status").textContent = "Library connected";
  renderSections(); readyButtons(); modes(); renderModels(); await loadPromptStatus();
  $("translation-create").disabled = !available.length || !profiles.some(p => p.enabled);
  $("chat-send").disabled = !available.length || !profiles.some(p => p.enabled);
}
async function authenticate() {
  try {
    const status = await api("/auth/status");
    $("auth-screen").hidden = status.authenticated; $("workspace").hidden = !status.authenticated;
    $("login-form").hidden = !status.configured;
    $("auth-setup").hidden = status.configured; $("auth-retry").hidden = status.configured;
    $("auth-title").textContent = status.configured ? "Welcome back." : "Your studio needs setup.";
    if (status.authenticated) await loadWorkspace().catch(err => { notice(err.message); $("connection-status").textContent = "Library unavailable"; });
  } catch (err) {
    $("auth-screen").hidden = false; $("auth-retry").hidden = false;
    $("login-error").hidden = false; $("login-error").textContent = err.message;
  }
}
$("login-form").onsubmit = async event => {
  event.preventDefault(); $("login-button").disabled = true; $("login-error").hidden = true;
  try { await api("/auth/login", {method: "POST", body: JSON.stringify({password: $("password").value})}); $("password").value = ""; await authenticate(); }
  catch (err) { $("login-error").textContent = err.message; $("login-error").hidden = false; }
  finally { $("login-button").disabled = false; }
};
$("auth-retry").onclick = authenticate;
$("logout").onclick = action(async () => { await api("/auth/logout", {method: "POST"}); location.reload(); });
function showPage(page) {
  if (!labels[page]) return;
  if (state.promptDirty && state.page === "harness" && page !== "harness" && !window.confirm("Discard unsaved addendum changes?")) return;
  state.page = page;
  document.querySelectorAll(".page").forEach(el => { el.hidden = el.id !== `page-${page}`; });
  document.querySelectorAll("[data-page]").forEach(el => { el.classList.toggle("active", el.dataset.page === page); el.removeAttribute("aria-current"); if (el.dataset.page === page) el.setAttribute("aria-current", "page"); });
  $("breadcrumb-page").textContent = labels[page]; closeMenu();
  if (page === "usage") loadUsage().catch(err => notice(err.message));
  if (page === "settings") loadSettings().catch(err => notice(err.message));
  if (page === "translate") loadTranslations().catch(err => notice(err.message));
  if (page === "chat") loadThreads().catch(err => notice(err.message));
  if (page === "harness") loadInstructions().catch(err => showPromptBlockingError(err.message));
}
document.querySelectorAll("[data-page]").forEach(el => { el.onclick = () => showPage(el.dataset.page); });
function closeMenu() { $("sidebar").classList.remove("open"); $("mobile-scrim").hidden = true; $("mobile-menu").setAttribute("aria-expanded", "false"); }
$("mobile-menu").onclick = () => { $("sidebar").classList.add("open"); $("mobile-scrim").hidden = false; $("mobile-menu").setAttribute("aria-expanded", "true"); };
$("mobile-scrim").onclick = closeMenu;
document.addEventListener("keydown", e => { if (e.key === "Escape") closeMenu(); });
$("compare-mode").onchange = modes;
$("section-search").oninput = renderSections;
function payload(prefix) {
  if (prefix === "adapt") return {section_id: $("adapt-section").value, model_config_id: $("adapt-model").value};
  const mode = $("compare-mode").value;
  return {target_mode: mode, section_id: mode === "section" ? $(prefix + "-section").value : null, scenario: mode === "scenario" ? $(prefix + "-scenario").value : null, profile_id: $(prefix + "-profile").value, operator_instruction: $(prefix + "-instruction").value || null};
}
function resultView(run) {
  const view = node("article", null, "run-result");
  const top = node("div", null, "run-topline"); top.append(node("span", run.model_name || "Adaptation", "tiny-label"), node("span", run.status.replaceAll("_", " "), "badge" + (run.exportable ? "" : " warn")));
  view.append(top, node("h2", run.title || (run.exportable ? "Your adaptation" : "This run needs attention")));
  if (run.error) {
    const box = node("div", null, "run-error"); box.setAttribute("role", "alert");
    box.append(node("strong", run.error.type.replaceAll("_", " ")), node("p", run.error.message));
    if (run.metadata?.failed_stage) box.append(node("p", `Stage: ${run.metadata.failed_stage}`));
    box.append(node("code", `Run ID: ${run.run_id}`));
    view.append(box);
  }
  const prose = node("div", null, "run-prose");
  if (run.exportable && run.provenance?.length) run.provenance.forEach(p => prose.append(node("p", p.paragraph_text)));
  else prose.append(node("p", run.output_markdown || run.candidate_output || "No output was saved."));
  view.append(prose);
  const usage = run.usage || {};
  view.append(node("p", `${usage.total_tokens ?? "Unknown"} tokens · ${usage.latency_ms == null ? "Unknown duration" : (usage.latency_ms / 1000).toFixed(1) + "s"} · cost ${usage.estimated_cost_usd == null ? "unknown" : "$" + usage.estimated_cost_usd}`, "run-metrics"));
  if (run.exportable) {
    const actions = node("div", null, "run-actions"), copy = node("button", "Copy text", "button secondary"); copy.type = "button";
    copy.onclick = action(async () => { await navigator.clipboard.writeText(run.output_markdown); toast("Adaptation copied"); }); actions.append(copy);
    for (const format of ["markdown", "json", "text"]) { const link = node("a", format === "markdown" ? "Markdown" : format.toUpperCase(), "button secondary"); link.href = `/runs/${encodeURIComponent(run.run_id)}/export?format=${format}`; actions.append(link); }
    view.append(actions);
  }
  if (run.output_markdown || run.candidate_output) {
    const revision = node("form", null, "revision-form");
    const heading = node("h3", "Ask the AI to revise this adaptation");
    const hint = node("p", "Describe the change you want. The original source, this draft, and the same verified harness will be used.", "field-hint");
    const label = node("label", "Revision request"); label.htmlFor = `revision-${run.run_id}`;
    const input = node("textarea"); input.id = `revision-${run.run_id}`; input.rows = 3; input.maxLength = 4000; input.required = true; input.placeholder = "For example: make the examples feel more familiar to British Pakistani women without changing the author's claims.";
    const button = node("button", "Revise adaptation", "button primary"); button.type = "submit";
    revision.append(heading, hint, label, input, button);
    revision.onsubmit = async event => {
      event.preventDefault(); const instruction = input.value.trim(); if (!instruction || state.busy) return;
      state.busy = true; button.disabled = true; button.textContent = "Revising…"; notice("");
      try {
        const revised = await api(`/adaptations/${encodeURIComponent(run.run_id)}/revise`, {method: "POST", headers: {"Idempotency-Key": crypto.randomUUID()}, body: JSON.stringify({instruction})});
        $("adapt-output").replaceChildren(resultView(revised)); toast("Revised adaptation created as a new audited run");
      } catch (err) { notice(err.message); button.disabled = false; button.textContent = "Revise adaptation"; }
      finally { state.busy = false; readyButtons(); }
    };
    view.append(revision);
  }
  const details = node("details", null, "advanced"); details.append(node("summary", "Source references & validation"));
  for (const p of run.provenance || []) details.append(node("p", `Paragraph ${p.paragraph_index + 1}: ${p.source_chunk_ids.join(", ")} · ${p.transformation_type.replaceAll("_", " ")}`, "provenance-item"));
  const validation = run.validation || {};
  const validationList = node("div", null, "validation-results");
  for (const item of validation.hard_failures || []) validationList.append(node("div", `${item.message}${item.span ? ` — ${item.span}` : ""}`, "validation-item error"));
  for (const item of validation.warnings || []) validationList.append(node("div", `${item.message}${item.span ? ` — ${item.span}` : ""}`, "validation-item warning"));
  if (validationList.childNodes.length) view.append(validationList);
  if (run.ai_run_id) {
    const promptLink = node("button", "Prompt used", "text-button prompt-used"); promptLink.type = "button";
    promptLink.onclick = action(() => openPromptRun(run.ai_run_id)); view.append(promptLink);
  }
  if ((validation.hard_failures || []).length && (validation.attempt_outputs || []).length > 1) {
    const attempts = node("section", null, "failed-attempts");
    attempts.append(node("h3", "Validation attempts"));
    validation.attempt_outputs.forEach((output, index) => attempts.append(node("h4", `Attempt ${index + 1}`), node("pre", output)));
    details.append(attempts);
  }
  details.append(node("pre", JSON.stringify(validation, null, 2)), node("p", `Run ID: ${run.run_id}`, "field-hint")); view.append(details);
  return view;
}
for (const prefix of ["adapt", "compare"]) $(prefix + "-form").onsubmit = async event => {
  event.preventDefault(); if (state.busy) return;
  const body = payload(prefix);
  if (prefix !== "adapt") body.model_config_ids = [...document.querySelectorAll('#compare-models input:checked')].map(el => el.value);
  state.busy = true; readyButtons(); notice("");
  const output = $(prefix + "-output"); output.replaceChildren(node("p", "Adapting and checking the language… This can take a few minutes. Keep this page open.", "loading-state"));
  try {
    const data = await api(prefix === "adapt" ? "/generate" : "/compare", {method: "POST", headers: {"Idempotency-Key": crypto.randomUUID()}, body: JSON.stringify(body)});
    if (prefix === "adapt") output.replaceChildren(resultView(data));
    else { const grid = node("div", null, "comparison-grid"); data.results.forEach(run => grid.append(resultView(run))); output.replaceChildren(node("p", `Shared context: ${data.retrieved_chunk_ids.length} source passages`, "comparison-context"), grid); }
  } catch (err) { output.replaceChildren(node("p", `${err.message} Check adaptation history before retrying: a disconnected request may still finish.`, "notice")); }
  finally { state.busy = false; readyButtons(); }
};
function libraryTab(history) {
  $("source-library").hidden = history; $("run-library").hidden = !history;
  for (const [id, selected] of [["source-tab", !history], ["history-tab", history]]) { $(id).classList.toggle("active", selected); $(id).setAttribute("aria-selected", String(selected)); $(id).tabIndex = selected ? 0 : -1; }
  if (history) loadHistory(true).catch(err => notice(err.message));
}
$("source-tab").onclick = () => libraryTab(false); $("history-tab").onclick = () => libraryTab(true);
for (const id of ["source-tab", "history-tab"]) $(id).onkeydown = event => { if (["ArrowLeft", "ArrowRight"].includes(event.key)) { event.preventDefault(); const history = id === "source-tab"; libraryTab(history); $(history ? "history-tab" : "source-tab").focus(); } };
async function loadHistory(reset = false) {
  if (reset) { state.offset = 0; $("history-list").replaceChildren(); }
  const status = $("history-filter").value;
  const runs = await api(`/runs?limit=25&offset=${state.offset}${status ? `&status=${encodeURIComponent(status)}` : ""}`);
  for (const run of runs) {
    const row = node("button", null, "run-row"); row.type = "button";
    const detail = node("div"); detail.append(node("strong", run.mode.replaceAll("_", " ")), node("p", new Date(run.created_at).toLocaleString(), "muted"));
    row.append(detail, node("span", run.status.replaceAll("_", " "), "badge"));
    row.onclick = action(() => openPromptRun(run.id));
    $("history-list").append(row);
  }
  if (!runs.length && !state.offset) $("history-list").append(node("p", "No governed AI runs yet.", "quiet-empty"));
  state.offset += runs.length; $("history-more").hidden = runs.length < 25;
}
$("history-filter").onchange = action(() => loadHistory(true)); $("history-more").onclick = action(() => loadHistory());
$("library-refresh").onclick = action(async () => { await loadWorkspace(); if (!$("run-library").hidden) await loadHistory(true); });
$("close-run").onclick = () => $("run-dialog").close();
async function openReader(section) {
  $("reader-title").textContent = section.display_title;
  $("reader-content").replaceChildren(node("p", "Loading original passages…", "muted"));
  $("reader-dialog").showModal();
  const passages = await api(`/sections/${encodeURIComponent(section.section_id)}/passages`);
  const header = node("div", null, "reader-meta");
  header.append(node("span", `${passages.length} source passage${passages.length === 1 ? "" : "s"}`, "badge"), node("span", `Pages ${section.page_start ?? "—"}–${section.page_end ?? "—"}`, "muted"));
  const body = node("article", null, "reader-prose");
  passages.forEach(passage => {
    const part = node("section", null, "reader-passage");
    part.append(node("p", `${passage.chunk_id} · passage ${passage.chunk_index + 1}`, "tiny-label"));
    passage.text.split(/\n\s*\n/).filter(Boolean).forEach(text => part.append(node("p", text)));
    body.append(part);
  });
  const adapt = node("button", "Adapt this section", "button secondary");
  adapt.onclick = () => { $("reader-dialog").close(); $("adapt-section").value = section.section_id; readyButtons(); showPage("adapt"); };
  $("reader-content").replaceChildren(header, body, adapt);
}
$("close-reader").onclick = () => $("reader-dialog").close();

const activeTranslationStatuses = new Set(["pending", "running", "paused"]);
const translationStatusLabels = {pending: "Ready to start", running: "In progress", paused: "Paused", completed: "Completed", review_required: "Review needed", cancelled: "Cancelled", failed: "Failed"};
const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
function translationName(items, id, fallback) { return items.find(item => item.id === id)?.display_name || items.find(item => item.id === id)?.name || fallback; }
function openTranslationEditor(job) {
  const available = state.models.filter(model => model.enabled && model.available && model.role === "generator");
  options("translation-edit-model", available, "id", model => model.display_name);
  options("translation-edit-profile", state.profiles.filter(profile => profile.enabled), "id", profile => profile.name);
  $("translation-edit-model").value = job.model_config_id;
  $("translation-edit-profile").value = job.profile_id;
  $("translation-edit-dialog").dataset.jobId = job.job_id;
  $("translation-edit-dialog").showModal();
}
async function pauseTranslation(job) {
  state.translationRunner = null;
  await api(`/translations/${job.job_id}/pause`, {method: "POST"});
  toast(job.next_segment?.status === "processing" ? "Pausing after the current passage" : "Translation paused");
  await loadTranslations();
}
async function cancelTranslation(job) {
  if (!window.confirm("Cancel this translation? Completed passages will be kept, but no new passages will start.")) return;
  if (state.translationRunner === job.job_id) state.translationRunner = null;
  await api(`/translations/${job.job_id}/cancel`, {method: "POST"});
  toast("Translation cancelled"); await loadTranslations();
}
async function deleteTranslation(job) {
  if (!window.confirm("Permanently delete this job and all of its translated passages? This cannot be undone.")) return;
  await api(`/translations/${job.job_id}`, {method: "DELETE"});
  toast("Translation job deleted"); await loadTranslations();
}
function translationCard(job, primary = false) {
  const card = node("article", null, `translation-job${primary ? " active" : ""}`);
  const done = job.completed_segments + job.flagged_segments;
  const processing = job.next_segment?.status === "processing";
  const head = node("div", null, "translation-job-head");
  const title = node("div"); title.append(node("strong", job.book_title), node("p", `${done} of ${job.total_segments} passages completed`, "muted"));
  const badgeClass = job.status === "cancelled" || job.failed_segments ? "badge error" : (job.status === "paused" || job.flagged_segments ? "badge warn" : "badge");
  head.append(title, node("span", translationStatusLabels[job.status] || job.status.replaceAll("_", " "), badgeClass));
  card.append(head);
  if (job.next_segment && activeTranslationStatuses.has(job.status)) {
    const current = node("div", null, `translation-now${processing ? " processing" : ""}`);
    current.append(node("i"), node("div"));
    current.lastChild.append(
      node("strong", processing ? `${job.status === "paused" ? "Finishing" : "Translating"} passage ${job.next_segment.segment_number} of ${job.total_segments}` : `Next: passage ${job.next_segment.segment_number} of ${job.total_segments}`),
      node("p", job.next_segment.section_title, "muted"),
    );
    card.append(current);
  }
  const progressLabel = node("div", null, "progress-label");
  progressLabel.append(node("span", `${job.source_coverage_percent.toFixed(2)}% source coverage`), node("span", `${job.pending_segments} remaining`));
  const track = node("div", null, "progress-track"), fill = node("span"); fill.style.width = `${Math.min(100, job.source_coverage_percent)}%`; track.append(fill);
  const facts = node("div", null, "translation-facts");
  for (const [label, value] of [["Clean", job.completed_segments], ["Flagged", job.flagged_segments], ["Failed", job.failed_segments], ["Remaining", job.pending_segments]]) { const item = node("span"); item.append(node("b", value), document.createTextNode(` ${label}`)); facts.append(item); }
  const settings = node("p", `${translationName(state.models, job.model_config_id, "Model")} · ${translationName(state.profiles, job.profile_id, "Cultural profile")}`, "translation-job-settings");
  card.append(progressLabel, track, facts, settings);
  const actions = node("div", null, "translation-actions");
  if (!job.exportable && activeTranslationStatuses.has(job.status)) {
    if (job.status === "paused" && processing) {
      const waiting = node("button", "Finishing current passage…", "button secondary"); waiting.type = "button"; waiting.disabled = true; actions.append(waiting);
    } else if (job.status === "running" && (processing || state.translationRunner === job.job_id)) {
      const pause = node("button", processing ? "Pause after this passage" : "Pause", "button primary"); pause.type = "button"; pause.onclick = action(() => pauseTranslation(job)); actions.append(pause);
    } else {
      const play = node("button", job.status === "pending" ? "Start translating" : "Resume translating", "button primary"); play.type = "button"; play.onclick = () => continueTranslation(job.job_id); actions.append(play);
    }
    if ((job.status === "pending" || job.status === "paused") && !processing) { const edit = node("button", "Edit settings", "button secondary"); edit.type = "button"; edit.onclick = () => openTranslationEditor(job); actions.append(edit); }
    const cancel = node("button", "Cancel job", "button quiet-danger"); cancel.type = "button"; cancel.onclick = action(() => cancelTranslation(job)); actions.append(cancel);
  }
  if (job.failed_segments || job.flagged_segments) { const retry = node("button", "Retry flagged passages", "button secondary"); retry.type = "button"; retry.onclick = action(async () => { await api(`/translations/${job.job_id}/retry`, {method: "POST"}); toast("Passages queued for retry"); await loadTranslations(); }); actions.append(retry); }
  if (job.exportable) { const download = node("a", "Download full translation", "button primary"); download.href = `/translations/${job.job_id}/export.txt`; actions.append(download); }
  const report = node("a", "Coverage report", "button secondary"); report.href = `/translations/${job.job_id}/loss-report.txt`; actions.append(report);
  if (!processing && !activeTranslationStatuses.has(job.status)) { const remove = node("button", "Delete", "button quiet-danger"); remove.type = "button"; remove.onclick = action(() => deleteTranslation(job)); actions.append(remove); }
  if (job.prompt_run_id) { const promptLink = node("button", "Prompt used", "text-button prompt-used"); promptLink.type = "button"; promptLink.onclick = action(() => openPromptRun(job.prompt_run_id)); actions.append(promptLink); }
  card.append(actions, node("p", `Created ${new Date(job.created_at).toLocaleString()} · Job ${job.job_id}`, "job-meta")); return card;
}
async function loadTranslations() {
  if (state.translationPollBusy) return;
  state.translationPollBusy = true;
  try {
    const jobs = await api("/translations");
    const active = jobs.find(job => activeTranslationStatuses.has(job.status));
    const featured = active || jobs[0];
    state.activeTranslationJob = active || null;
    const available = state.models.some(model => model.enabled && model.available && model.role === "generator") && state.profiles.some(profile => profile.enabled);
    $("translation-create").disabled = !available || !!active;
    $("translation-create").textContent = active ? "One active translation already exists" : "Create translation job";
    $("translation-create-note").textContent = active ? "Duplicate protection is active. Pause, resume, edit, cancel, or delete the job on the right." : "All 108 passages will be queued once, in reading order.";
    if (!jobs.length) { $("translation-jobs").replaceChildren(node("div", "No translation yet. Choose your model and cultural profile to begin.", "translation-empty")); return; }
    const content = document.createDocumentFragment();
    if (featured) content.append(translationCard(featured, true));
    const history = jobs.filter(job => job.job_id !== featured?.job_id);
    if (history.length) {
      const details = node("details", null, "translation-history");
      details.append(node("summary", `${history.length} past or cancelled job${history.length === 1 ? "" : "s"}`));
      history.forEach(job => details.append(translationCard(job)));
      content.append(details);
    }
    $("translation-jobs").replaceChildren(content);
  } finally { state.translationPollBusy = false; }
}
async function continueTranslation(jobId) {
  if (state.translationRunner && state.translationRunner !== jobId) return;
  state.translationRunner = jobId; notice("");
  try {
    await api(`/translations/${jobId}/resume`, {method: "POST"});
    await loadTranslations();
    while (state.translationRunner === jobId) {
      const job = await api(`/translations/${jobId}/next`, {method: "POST"});
      await loadTranslations();
      if (job.exportable || job.status === "cancelled" || job.status === "paused" || (!job.pending_segments && job.failed_segments)) break;
      if (job.next_segment?.status === "processing") await delay(1500);
    }
  } catch (err) { notice(err.message); }
  finally { if (state.translationRunner === jobId) state.translationRunner = null; await loadTranslations().catch(() => {}); }
}
$("translation-form").onsubmit = action(async event => {
  event.preventDefault();
  const job = await api("/translations", {method: "POST", body: JSON.stringify({model_config_id: $("translation-model").value, profile_id: $("translation-profile").value})});
  toast(job.duplicate_prevented ? "The existing active translation was opened — no duplicate was created" : "Translation job created");
  await loadTranslations();
});
$("translation-refresh").onclick = action(loadTranslations);
$("translation-edit-close").onclick = () => $("translation-edit-dialog").close();
$("translation-edit-cancel").onclick = () => $("translation-edit-dialog").close();
$("translation-edit-form").onsubmit = action(async event => {
  event.preventDefault(); const jobId = $("translation-edit-dialog").dataset.jobId;
  await api(`/translations/${jobId}`, {method: "PATCH", body: JSON.stringify({model_config_id: $("translation-edit-model").value, profile_id: $("translation-edit-profile").value})});
  $("translation-edit-dialog").close(); toast("Settings updated for remaining passages"); await loadTranslations();
});
setInterval(() => { if (state.page === "translate" && !document.hidden && !$("workspace").hidden) loadTranslations().catch(err => notice(err.message)); }, 1500);

function renderChatMessage(message) {
  const bubble = node("article", null, `chat-message ${message.role}`);
  bubble.append(node("span", message.role === "user" ? "You" : "Book guide", "tiny-label"), node("p", message.content));
  if (message.role === "assistant" && message.expected_chunk_count != null) {
    bubble.append(node(
      "p",
      `${message.context_complete ? "Complete context" : "Partial context"}: ${message.context_chunk_count}/${message.expected_chunk_count} passages${message.context_section_count ? ` across ${message.context_section_count} sections` : ""}`,
      `chat-coverage ${message.context_complete ? "complete" : "partial"}`,
    ));
  }
  if (message.ai_run_id) { const promptLink = node("button", "Prompt used", "text-button prompt-used"); promptLink.type = "button"; promptLink.onclick = action(() => openPromptRun(message.ai_run_id)); bubble.append(promptLink); }
  if (message.source_chunk_ids?.length) {
    const details = node("details", null, "chat-sources");
    details.append(node("summary", `Source passage IDs (${message.source_chunk_ids.length})`), node("p", message.source_chunk_ids.join(", ")));
    bubble.append(details);
  }
  return bubble;
}
async function openThread(id) {
  const thread = await api(`/chat/threads/${id}`); state.activeThread = thread;
  $("chat-scope").value = thread.scope; $("chat-section-field").hidden = thread.scope !== "section";
  if (thread.section_id) $("chat-section").value = thread.section_id;
  $("chat-model").value = thread.model_config_id; $("chat-profile").value = thread.profile_id;
  $("chat-messages").replaceChildren(...(thread.messages.length ? thread.messages.map(renderChatMessage) : [node("p", "Ask your first question.", "quiet-empty")]));
  $("chat-messages").scrollTop = $("chat-messages").scrollHeight;
}
async function loadThreads() {
  const threads = await api("/chat/threads");
  $("chat-thread-list").replaceChildren(...threads.map(thread => { const button = node("button", null, "chat-thread"); button.type = "button"; button.append(node("strong", thread.title), node("span", thread.scope === "whole_book" ? "Whole book" : "One section", "muted")); button.onclick = action(() => openThread(thread.thread_id)); return button; }));
}
$("chat-scope").onchange = () => { $("chat-section-field").hidden = $("chat-scope").value !== "section"; state.activeThread = null; };
$("chat-new").onclick = () => { state.activeThread = null; $("chat-messages").replaceChildren(node("p", "New conversation ready. Send a question to begin.", "quiet-empty")); $("chat-input").focus(); };
$("chat-form").onsubmit = action(async event => {
  event.preventDefault(); const content = $("chat-input").value.trim(); if (!content) return;
  $("chat-send").disabled = true; notice("");
  if (!state.activeThread) {
    const section = state.sections.find(item => item.section_id === $("chat-section").value);
    state.activeThread = await api("/chat/threads", {method: "POST", body: JSON.stringify({title: content.slice(0, 72), scope: $("chat-scope").value, section_id: $("chat-scope").value === "section" ? $("chat-section").value : null, model_config_id: $("chat-model").value, profile_id: $("chat-profile").value})});
  }
  $("chat-messages").append(renderChatMessage({role: "user", content, source_chunk_ids: []})); $("chat-input").value = "";
  const waitingText = state.activeThread.scope === "whole_book" ? "Loading all 108 passages and the verified instructions…" : "Loading the complete selected section and the verified instructions…";
  const waiting = renderChatMessage({role: "assistant", content: waitingText, source_chunk_ids: []}); waiting.classList.add("pending"); $("chat-messages").append(waiting);
  try { const reply = await api(`/chat/threads/${state.activeThread.thread_id}/messages`, {method: "POST", body: JSON.stringify({content})}); waiting.replaceWith(renderChatMessage(reply)); await loadThreads(); }
  finally { $("chat-send").disabled = false; $("chat-messages").scrollTop = $("chat-messages").scrollHeight; }
});
async function loadUsage() {
  const summary = await api("/usage/summary"), grid = node("div", null, "metric-grid");
  for (const [label, value] of [["Model calls today", summary.requests_today], ["Adaptations", summary.adaptation_calls_today], ["Translation passages", summary.translation_calls_today], ["Chat answers", summary.chat_calls_today], ["Tokens today (reported)", summary.total_tokens_today], ["Estimated cost (reported)", "$" + Number(summary.estimated_cost_today).toFixed(4)], ["Language pass rate", (summary.roman_urdu_pass_rate * 100).toFixed(0) + "%"], ["Active adaptations", summary.active_runs]]) {
    const card = node("div", null, "panel metric"); card.append(node("span", label, "tiny-label"), node("strong", value)); grid.append(card);
  }
  $("usage-content").replaceChildren(grid, node("p", "Totals include reported usage only. Unknown provider usage is not a free request or a zero-cost guarantee.", "notice"));
}
$("usage-refresh").onclick = action(loadUsage);
setInterval(() => { if (state.page === "usage" && !document.hidden && !$("workspace").hidden) loadUsage().catch(err => notice(err.message)); }, 30000);
function approximateTokens(text) { return Math.ceil((text || "").length / 4); }
function showPromptBlockingError(message) { $("prompt-blocking-error").textContent = message; $("prompt-blocking-error").hidden = !message; $("instructions-verified").textContent = "Blocked"; $("instructions-verified").className = "badge error"; }
async function loadPromptStatus() {
  try {
    const effective = await api("/prompt/effective");
    $("active-prompt-version").textContent = `Harness v${effective.addendumVersion} · ${effective.assembledSha256.slice(0, 8)}`;
  } catch (err) {
    $("active-prompt-version").textContent = "Harness blocked";
    $("active-prompt-version").classList.add("badge", "error");
  }
}
function promptVersionLabel(version) { return version.is_active ? `v${version.version} · Active` : `v${version.version}`; }
function lineDiff(left, right) {
  const a = (left || "").split("\n"), b = (right || "").split("\n"), max = Math.max(a.length, b.length);
  const leftColumn = node("div", null, "diff-column"), rightColumn = node("div", null, "diff-column");
  leftColumn.append(node("h3", "Earlier")); rightColumn.append(node("h3", "Later"));
  for (let index = 0; index < max; index += 1) {
    const same = a[index] === b[index];
    leftColumn.append(node("span", a[index] ?? "", `diff-line${same ? "" : " removed"}`));
    rightColumn.append(node("span", b[index] ?? "", `diff-line${same ? "" : " added"}`));
  }
  return [leftColumn, rightColumn];
}
function selectedDiffContent(value) {
  if (value === "draft") return $("addendum-content").value;
  return state.prompt?.addendum.history.find(item => String(item.version) === value)?.content || "";
}
function renderPromptDiff() {
  $("prompt-diff").replaceChildren(...lineDiff(selectedDiffContent($("diff-from").value), selectedDiffContent($("diff-to").value)));
}
function updatePromptCounts() {
  const content = $("addendum-content").value;
  $("addendum-counts").textContent = `${content.length.toLocaleString()} characters · approximately ${approximateTokens(content).toLocaleString()} tokens`;
  if (state.prompt) {
    state.promptDirty = content !== state.prompt.editorContent || $("addendum-note").value !== state.prompt.editorNote;
    $("page-harness").classList.toggle("unsaved", state.promptDirty);
  }
  renderPromptDiff();
}
function renderInstructions() {
  const {base, addendum, effective} = state.prompt;
  showPromptBlockingError("");
  $("instructions-verified").textContent = base.verified ? "Verified" : "Blocked";
  $("instructions-verified").className = base.verified ? "badge" : "badge error";
  $("base-meta").replaceChildren(node("span", `Version ${base.version}`), node("span", base.sha256));
  $("base-content").textContent = base.content;
  const editor = addendum.draft || addendum.active;
  $("addendum-content").value = editor.content;
  $("addendum-note").value = editor === addendum.active ? "" : editor.note;
  $("addendum-status").textContent = addendum.active.content === "" ? `Base only · v${addendum.active.version}` : `Active v${addendum.active.version}`;
  state.prompt.editorContent = editor.content; state.prompt.editorNote = editor === addendum.active ? "" : editor.note; state.promptDirty = false;
  const versions = addendum.history.map(item => { const option = node("option", promptVersionLabel(item)); option.value = String(item.version); return option; });
  const draftOption = node("option", "Current editor / draft"); draftOption.value = "draft";
  $("diff-from").replaceChildren(...versions.map(item => item.cloneNode(true)));
  $("diff-to").replaceChildren(draftOption, ...versions.map(item => item.cloneNode(true)));
  $("diff-from").value = String(addendum.active.version); $("diff-to").value = "draft";
  $("prompt-history").replaceChildren(...addendum.history.map(item => {
    const row = node("div", null, "prompt-history-row"), detail = node("div");
    detail.append(node("strong", promptVersionLabel(item)), node("p", `${new Date(item.created_at).toLocaleString()} · ${item.note || "No note"} · ${item.sha256.slice(0, 12)}`));
    row.append(detail);
    if (!item.is_active) { const rollback = node("button", "Rollback", "button secondary"); rollback.type = "button"; rollback.onclick = action(async () => { if (!window.confirm(`Create a new active version from v${item.version}?`)) return; await api("/prompt/addendum/rollback", {method: "POST", body: JSON.stringify({toVersion: item.version})}); toast("Rollback published as a new version"); await loadInstructions(); }); row.append(rollback); }
    return row;
  }));
  $("effective-meta").replaceChildren(node("span", `Base v${effective.baseVersion} · Addendum v${effective.addendumVersion}`), node("span", effective.assembledSha256), node("span", `${effective.text.length.toLocaleString()} characters · approximately ${approximateTokens(effective.text).toLocaleString()} tokens`));
  $("effective-content").textContent = effective.text;
  updatePromptCounts(); renderPromptDiff();
}
async function loadInstructions() {
  const [base, addendum, effective] = await Promise.all([api("/prompt/base"), api("/prompt/addendum"), api("/prompt/effective")]);
  state.prompt = {base, addendum, effective, editorContent: "", editorNote: ""};
  renderInstructions(); await loadPromptStatus();
}
async function savePromptDraft() {
  const saved = await api("/prompt/addendum/draft", {method: "POST", body: JSON.stringify({content: $("addendum-content").value, note: $("addendum-note").value})});
  state.prompt.editorContent = $("addendum-content").value; state.prompt.editorNote = $("addendum-note").value; state.promptDirty = false;
  toast(`Draft v${saved.version} saved. It is not active.`); await loadInstructions();
}
async function publishPromptAddendum() {
  try {
    const published = await api("/prompt/addendum/publish", {method: "POST", body: JSON.stringify({content: $("addendum-content").value, note: $("addendum-note").value, expectedActiveVersion: state.prompt.addendum.active.version})});
    toast(`Addendum v${published.version} published`); await loadInstructions();
  } catch (err) {
    if (err.status === 409) {
      const newer = err.payload?.error?.active;
      showPromptBlockingError("A newer addendum was published. Review the conflict below; nothing was merged automatically.");
      if (newer) $("prompt-diff").replaceChildren(...lineDiff(newer.content, $("addendum-content").value));
      return;
    }
    throw err;
  }
}
function discardPromptChanges() {
  const active = state.prompt.addendum.active; $("addendum-content").value = active.content; $("addendum-note").value = "";
  state.prompt.editorContent = active.content; state.prompt.editorNote = ""; state.promptDirty = false; $("page-harness").classList.remove("unsaved"); updatePromptCounts();
}
async function openPromptRun(id) {
  const run = await api(`/runs/${encodeURIComponent(id)}`), detail = $("prompt-run-detail");
  const list = node("dl");
  for (const [label, value] of [["Run", run.id], ["Mode", run.mode], ["Status", run.status], ["Model", run.model], ["Base", `v${run.base_version} · ${run.base_sha256}`], ["Addendum", `v${run.addendum_version} · ${run.addendum_sha256}`], ["Assembled hash", run.assembled_prompt_sha256], ["Created", new Date(run.created_at).toLocaleString()]]) { list.append(node("dt", label), node("dd", value)); }
  const validation = node("pre", JSON.stringify(run.validation_json || {}, null, 2));
  const prompt = node("pre", run.assembled_prompt_text);
  detail.replaceChildren(list, node("h3", "Validation"), validation, node("h3", "Exact assembled prompt"), prompt);
  $("prompt-dialog").showModal();
}
$("addendum-content").oninput = updatePromptCounts;
$("addendum-note").oninput = updatePromptCounts;
$("diff-from").onchange = renderPromptDiff; $("diff-to").onchange = renderPromptDiff;
$("addendum-save-draft").onclick = action(savePromptDraft);
$("addendum-publish").onclick = action(publishPromptAddendum);
$("addendum-discard").onclick = discardPromptChanges;
$("copy-effective-prompt").onclick = action(async () => { await navigator.clipboard.writeText($("effective-content").textContent); toast("Effective prompt copied"); });
$("close-prompt-dialog").onclick = () => $("prompt-dialog").close();
window.addEventListener("beforeunload", event => { if (state.promptDirty) { event.preventDefault(); event.returnValue = ""; } });
function renderModels() {
  $("settings-models").replaceChildren(...state.models.map(model => {
    const row = node("div", null, "model-setting"), detail = node("div"), actions = node("div");
    const billing = state.freeOnlyMode ? (model.parameters?.free_tier === true ? "Free-tier confirmed" : "Free tier not confirmed") : "Paid provider";
    detail.append(node("strong", model.display_name), node("p", `${model.available ? "Configured" : "Not ready"} · ${model.enabled ? "Enabled" : "Disabled"} · ${billing}`, "field-hint"));
    if (state.freeOnlyMode && model.parameters?.free_tier !== true) { const confirmFree = node("button", "Confirm free tier", "button secondary"); confirmFree.type = "button"; confirmFree.onclick = action(async () => { if (!window.confirm("Confirm only if your provider currently offers this model within a free allowance with no paid fallback.")) return; await put(`/models/${model.id}`, {parameters: {...model.parameters, free_tier: true}}); await loadWorkspace(); toast("Free-tier declaration saved"); }); actions.append(confirmFree); }
    if (model.litellm_model) { const test = node("button", "Test", "button secondary"); test.type = "button"; test.onclick = action(async () => { const result = await api(`/models/${model.id}/test`, {method: "POST"}); await loadWorkspace(); toast(result.available ? "Model connection succeeded" : result.error); }); actions.append(test); }
    row.append(detail, actions); return row;
  }));
}
async function loadSettings() {
  const data = await api("/settings");
  state.freeOnlyMode = data.free_only_mode !== false;
  $("glossary-json").value = JSON.stringify(data.glossary, null, 2);
  $("retrieval-status").textContent = data.dense_retrieval_enabled ? "Optional dense retrieval enabled." : "Optional embeddings are off. Source retrieval remains available.";
  renderModels(); editProfile(); apiExample();
}
$("settings-refresh").onclick = action(async () => { await loadWorkspace(); await loadSettings(); });
$("sync-models").onclick = action(async () => { state.models = await api("/models/sync", {method: "POST"}); await loadWorkspace(); toast("Model environment synchronized"); });
$("settings-profile").onchange = editProfile;
$("profile-form").onsubmit = action(async event => { event.preventDefault(); await put(`/profiles/${encodeURIComponent($("settings-profile").value)}`, {description: $("settings-profile-description").value, rules: JSON.parse($("settings-profile-rules").value), enabled: $("settings-profile-enabled").checked}); await loadWorkspace(); toast("Profile saved"); });
$("glossary-form").onsubmit = action(async event => { event.preventDefault(); await put("/settings/glossary", {glossary: JSON.parse($("glossary-json").value)}); toast("Glossary saved"); });
function apiExample() { $("api-example").textContent = `curl --fail '${location.origin}/runs/RUN_ID/export?format=${$("api-format").value}' \\\n  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"`; }
$("api-format").onchange = apiExample;
$("copy-api").onclick = action(async () => { await navigator.clipboard.writeText($("api-example").textContent); toast("API example copied"); });
authenticate();
