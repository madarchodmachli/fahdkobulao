"use strict";
// No provider keys or workflow tokens are stored in the browser.
const $ = id => document.getElementById(id);
const state = {sections: [], profiles: [], models: [], knowledge: null, page: "adapt", offset: 0, busy: false, translationRunning: false, activeThread: null, freeOnlyMode: true};
const labels = {adapt: "Adapt", library: "Library", translate: "Translate book", chat: "Book chat", compare: "Compare models", usage: "Usage", knowledge: "Knowledge base", settings: "Settings & API"};
function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = String(text);
  if (className) el.className = className;
  return el;
}
function initialPage() {
  const page = location.hash.replace(/^#/, "");
  return labels[page] ? page : "adapt";
}
function chatEmpty(message = "Ask for an explanation, compare ideas across chapters, or localize an example.") {
  const view = node("div", null, "quiet-empty chat-empty");
  view.append(node("span", "“", "quiet-symbol"), node("h2", "Start with a question."), node("p", message));
  const suggestions = node("div", null, "prompt-suggestions"); suggestions.setAttribute("aria-label", "Suggested questions");
  for (const [label, prompt] of [
    ["Explain the main argument", "Explain the book's main argument in plain language."],
    ["Break down chapter 4", "What does chapter 4 mean, and why does it matter?"],
    ["Localize an example", "Localize one important example for a Pakistani reader."],
  ]) {
    const button = node("button", label); button.type = "button"; button.dataset.chatPrompt = prompt; suggestions.append(button);
  }
  view.append(suggestions); return view;
}
function richText(text) {
  const view = node("div", null, "message-prose");
  for (const block of String(text || "").trim().split(/\n\s*\n/).filter(Boolean)) {
    const lines = block.split("\n").map(line => line.trim()).filter(Boolean);
    if (lines.length && lines.every(line => /^[-*]\s+/.test(line))) {
      const list = document.createElement("ul"); lines.forEach(line => list.append(node("li", line.replace(/^[-*]\s+/, "")))); view.append(list); continue;
    }
    const heading = lines.length === 1 && lines[0].match(/^#{1,3}\s+(.+)/);
    if (heading) { view.append(node("h3", heading[1])); continue; }
    const copy = lines.join(" ").replace(/^\*([^*]+)\*$/, "$1"); view.append(node("p", copy));
  }
  return view;
}
function notice(message) { $("global-notice").textContent = message; $("global-notice").hidden = !message; }
function toast(message) { $("toast").textContent = message; $("toast").hidden = false; setTimeout(() => { $("toast").hidden = true; }, 4000); }
async function api(path, options = {}) {
  const response = await fetch(path, {credentials: "same-origin", ...options, headers: {"Content-Type": "application/json", ...options.headers}});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401) { $("workspace").hidden = true; $("auth-screen").hidden = false; }
    const detail = data.error?.message || data.detail || "The request could not be completed.";
    throw new Error(typeof detail === "string" ? detail : "Please check the form values and try again.");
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
  for (const prefix of ["adapt", "compare"]) {
    const section = prefix === "adapt" ? document.querySelector('[name="adapt-mode"]:checked').value === "section" : $("compare-mode").value === "section";
    $(prefix + "-section-field").hidden = !section;
    $(prefix + "-scenario-field").hidden = section;
    $(prefix + "-section").required = section;
    $(prefix + "-scenario").required = !section;
  }
}
function readyButtons() {
  $("generate-button").disabled = state.busy || !$("adapt-model").value || !$("adapt-profile").value;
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
  for (const id of ["adapt-profile", "compare-profile", "translation-profile", "chat-profile"]) options(id, profiles.filter(p => p.enabled), "id", p => p.name);
  options("settings-profile", profiles, "id", p => p.name); editProfile();
  const available = models.filter(m => m.enabled && m.available && m.role === "generator");
  options("adapt-model", available, "id", m => m.display_name);
  options("translation-model", available, "id", m => m.display_name);
  options("chat-model", available, "id", m => m.display_name);
  const primary = available.find(model => model.config_key === "primary");
  const bookChat = available.find(model => model.config_key === "secondary");
  if (primary) { $("adapt-model").value = primary.id; $("translation-model").value = primary.id; }
  if (bookChat && !state.activeThread) $("chat-model").value = bookChat.id;
  $("model-notice").hidden = !!available.length;
  $("model-notice").textContent = "No generation model is ready. Configure a model ID and credentials in your server environment, sync the registry, then test the connection.";
  $("compare-models").replaceChildren(...available.map(m => {
    const label = node("label", null, "model-choice"), input = node("input"); input.type = "checkbox"; input.value = m.id; input.onchange = readyButtons;
    label.append(input, node("span", m.display_name)); return label;
  }));
  const count = sections.reduce((sum, s) => sum + s.chunk_count, 0);
  const reviewer = models.find(model => model.role === "reviewer");
  $("sidebar-corpus").textContent = `${sections.length} sections · ${count} passages`;
  $("collection-summary").textContent = `${sections.length} sections, ${count} original source passages. Preserved in reading order.`;
  $("heading-passage-count").textContent = count;
  $("heading-model-count").textContent = available.length;
  $("reviewer-status").textContent = reviewer?.available && reviewer?.enabled ? "Reviewer ready" : "Deterministic checks";
  $("reviewer-status").classList.toggle("ready", reviewer?.available && reviewer?.enabled);
  $("connection-status").textContent = "Library connected";
  renderSections(); readyButtons(); modes(); renderModels();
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
    if (status.authenticated) {
      await loadWorkspace().catch(err => { notice(err.message); $("connection-status").textContent = "Library unavailable"; });
      showPage(initialPage(), false);
    }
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
function showPage(page, addHistory = true) {
  if (!labels[page]) return;
  state.page = page;
  document.querySelectorAll(".page").forEach(el => { el.hidden = el.id !== `page-${page}`; });
  document.querySelectorAll("[data-page]").forEach(el => { el.classList.toggle("active", el.dataset.page === page); el.removeAttribute("aria-current"); if (el.dataset.page === page) el.setAttribute("aria-current", "page"); });
  $("breadcrumb-page").textContent = labels[page]; closeMenu();
  if (addHistory && location.hash !== `#${page}`) history.pushState({page}, "", `#${page}`);
  if (page === "usage") loadUsage().catch(err => notice(err.message));
  if (page === "settings") loadSettings().catch(err => notice(err.message));
  if (page === "translate") loadTranslations().catch(err => notice(err.message));
  if (page === "chat") loadThreads().catch(err => notice(err.message));
  if (page === "knowledge") loadKnowledgeBase().catch(err => notice(err.message));
}
document.querySelectorAll("[data-page]").forEach(el => { el.onclick = () => showPage(el.dataset.page); });
window.addEventListener("popstate", () => showPage(initialPage(), false));
window.addEventListener("hashchange", () => showPage(initialPage(), false));
function closeMenu() { $("sidebar").classList.remove("open"); $("mobile-scrim").hidden = true; $("mobile-menu").setAttribute("aria-expanded", "false"); }
$("mobile-menu").onclick = () => { $("sidebar").classList.add("open"); $("mobile-scrim").hidden = false; $("mobile-menu").setAttribute("aria-expanded", "true"); };
$("mobile-scrim").onclick = closeMenu;
document.addEventListener("keydown", e => { if (e.key === "Escape") closeMenu(); });
document.querySelectorAll('[name="adapt-mode"]').forEach(el => { el.onchange = modes; });
$("compare-mode").onchange = modes;
$("adapt-profile").onchange = () => { $("profile-description").textContent = state.profiles.find(p => p.id === $("adapt-profile").value)?.description || ""; };
$("section-search").oninput = renderSections;
function payload(prefix) {
  const mode = prefix === "adapt" ? document.querySelector('[name="adapt-mode"]:checked').value : $("compare-mode").value;
  return {target_mode: mode, section_id: mode === "section" ? $(prefix + "-section").value : null, scenario: mode === "scenario" ? $(prefix + "-scenario").value : null, profile_id: $(prefix + "-profile").value, operator_instruction: $(prefix + "-instruction").value || null};
}
function readableCandidate(run) {
  if (!run.candidate_output) return null;
  try {
    const draft = JSON.parse(run.candidate_output);
    if (typeof draft?.title !== "string" || !Array.isArray(draft?.paragraphs)) return null;
    if (!draft.paragraphs.every(item => typeof item?.text === "string")) return null;
    return draft;
  } catch (_error) { return null; }
}
function reviewerFindings(run) {
  const details = run.validation?.reviewer_check?.details || {};
  return [
    ["Missing source material", details.omissions],
    ["Unsupported additions", details.unsupported_additions],
    ["Meaning changes", details.meaning_changes],
  ].filter(([, values]) => Array.isArray(values) && values.length);
}
function resultView(run) {
  const view = node("article", null, "run-result");
  const draft = readableCandidate(run), findings = reviewerFindings(run);
  const top = node("div", null, "run-topline"); top.append(node("span", run.model_name || "Adaptation", "tiny-label"), node("span", run.status.replaceAll("_", " "), "badge" + (run.exportable ? "" : " warn")));
  view.append(top, node("h2", run.title || draft?.title || (run.exportable ? "Your adaptation" : "This run needs attention")));
  if (run.exportable) {
    const integrity = node("div", null, "integrity-strip");
    const validation = run.validation || {};
    for (const [label, passed] of [
      [`${run.provenance?.length || 0} source-linked paragraphs`, !!run.provenance?.length],
      ["Roman Urdu script passed", validation.script_check?.passed === true],
      [validation.reviewer_check ? "Integrity review passed" : "Structural checks passed", validation.reviewer_check ? validation.reviewer_check.passed === true : validation.passed === true],
    ]) integrity.append(node("span", `${passed ? "✓" : "·"} ${label}`, passed ? "passed" : "neutral"));
    view.append(integrity);
  }
  if (run.status === "validation_failed") {
    view.append(node("p", "A readable draft was produced, but it changed, omitted, or added source material. It is shown below for review and is not approved for export.", "notice"));
    if (findings.length) {
      const summary = node("section", null, "validation-summary"); summary.append(node("h3", "What the source-integrity checker found"));
      findings.forEach(([label, values]) => { const group = node("div"); group.append(node("strong", label)); const list = document.createElement("ul"); values.forEach(value => list.append(node("li", value))); group.append(list); summary.append(group); });
      view.append(summary);
    }
  } else if (run.error) view.append(node("p", run.error.message, "notice"));
  const prose = node("div", null, "run-prose");
  if (run.exportable && run.provenance?.length) run.provenance.forEach(p => prose.append(node("p", p.paragraph_text)));
  else if (draft) draft.paragraphs.forEach(paragraph => prose.append(node("p", paragraph.text)));
  else prose.append(node("p", run.output_markdown || "No readable draft was saved."));
  view.append(prose);
  const usage = run.usage || {};
  view.append(node("p", `${usage.total_tokens ?? "Unknown"} tokens · ${usage.latency_ms == null ? "Unknown duration" : (usage.latency_ms / 1000).toFixed(1) + "s"} · cost ${usage.estimated_cost_usd == null ? "unknown" : "$" + usage.estimated_cost_usd}`, "run-metrics"));
  if (run.exportable) {
    const actions = node("div", null, "run-actions"), copy = node("button", "Copy text", "button secondary"); copy.type = "button";
    copy.onclick = action(async () => { await navigator.clipboard.writeText(run.output_markdown); toast("Adaptation copied"); }); actions.append(copy);
    for (const format of ["markdown", "json", "text"]) { const link = node("a", format === "markdown" ? "Markdown" : format.toUpperCase(), "button secondary"); link.href = `/runs/${encodeURIComponent(run.run_id)}/export?format=${format}`; actions.append(link); }
    view.append(actions);
  }
  const details = node("details", null, "advanced"); details.append(node("summary", "Source references & validation"));
  for (const p of run.provenance || []) details.append(node("p", `Paragraph ${p.paragraph_index + 1}: ${p.source_chunk_ids.join(", ")} · ${p.transformation_type.replaceAll("_", " ")}`, "provenance-item"));
  details.append(node("pre", JSON.stringify(run.validation || {}, null, 2)));
  if (run.candidate_output) details.append(node("h3", "Raw candidate JSON"), node("pre", run.candidate_output));
  details.append(node("p", `Run ID: ${run.run_id}`, "field-hint")); view.append(details);
  return view;
}
for (const prefix of ["adapt", "compare"]) $(prefix + "-form").onsubmit = async event => {
  event.preventDefault(); if (state.busy) return;
  const body = payload(prefix);
  if (prefix === "adapt") body.model_config_id = $("adapt-model").value;
  else body.model_config_ids = [...document.querySelectorAll('#compare-models input:checked')].map(el => el.value);
  state.busy = true; readyButtons(); notice("");
  const output = $(prefix + "-output"), loading = node("div", null, "loading-state");
  loading.append(node("span", null, "spinner"), node("h2", "Reading the source carefully…"), node("p", "Shaping the language, preserving the meaning, and running integrity checks.")); output.replaceChildren(loading);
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
  const runs = await api(`/runs?limit=25&offset=${state.offset}&status=${encodeURIComponent($("history-filter").value)}`);
  for (const run of runs) {
    const row = node("button", null, "run-row"); row.type = "button";
    const detail = node("div"); detail.append(node("strong", state.sections.find(s => s.section_id === run.target_section_id)?.display_title || "Situation adaptation"), node("p", new Date(run.started_at).toLocaleString(), "muted"));
    row.append(detail, node("span", run.status.replaceAll("_", " "), "badge"));
    row.onclick = action(async () => { const data = await api(`/runs/${encodeURIComponent(run.run_id)}`); $("run-detail").replaceChildren(resultView(data)); $("run-dialog").showModal(); });
    $("history-list").append(row);
  }
  if (!runs.length && !state.offset) $("history-list").append(node("p", "No adaptations yet. Your saved runs will appear here.", "quiet-empty"));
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
  adapt.onclick = () => { $("reader-dialog").close(); $("adapt-section").value = section.section_id; document.querySelector('[name="adapt-mode"][value="section"]').checked = true; modes(); showPage("adapt"); };
  $("reader-content").replaceChildren(header, body, adapt);
}
$("close-reader").onclick = () => $("reader-dialog").close();

function translationCard(job) {
  const card = node("article", null, "translation-job");
  const done = job.completed_segments + job.flagged_segments;
  const head = node("div", null, "translation-job-head");
  const title = node("div"); title.append(node("strong", job.book_title), node("p", `${done} of ${job.total_segments} passages · ${job.source_coverage_percent.toFixed(2)}% source coverage`, "muted"));
  head.append(title, node("span", job.status.replaceAll("_", " "), "badge" + (job.flagged_segments || job.failed_segments ? " warn" : "")));
  const track = node("div", null, "progress-track"), fill = node("span"); fill.style.width = `${Math.min(100, job.source_coverage_percent)}%`; track.append(fill);
  const facts = node("div", null, "translation-facts");
  for (const [label, value] of [["Clean", job.completed_segments], ["Flagged", job.flagged_segments], ["Failed", job.failed_segments], ["Pending", job.pending_segments]]) { const item = node("span"); item.append(node("b", value), document.createTextNode(` ${label}`)); facts.append(item); }
  card.append(head, track, facts);
  const note = node("p", job.exact_structural_coverage ? "Every source passage passed the automated structural checks." : "Coverage measures passage, paragraph, number, length, and truncation signals; it does not prove semantic equivalence.", "field-hint"); card.append(note);
  const actions = node("div", null, "run-actions");
  if (!job.exportable && job.pending_segments) {
    const resume = node("button", state.translationRunning ? "Stop after this passage" : "Continue translation", "button primary"); resume.type = "button";
    resume.onclick = () => state.translationRunning ? (state.translationRunning = false) : continueTranslation(job.job_id);
    actions.append(resume);
  }
  if (job.failed_segments || job.flagged_segments) { const retry = node("button", "Retry flagged or failed passages", "button secondary"); retry.onclick = action(async () => { await api(`/translations/${job.job_id}/retry`, {method: "POST"}); await loadTranslations(); }); actions.append(retry); }
  if (job.exportable) { const download = node("a", "Download full translation (.txt)", "button primary"); download.href = `/translations/${job.job_id}/export.txt`; actions.append(download); }
  const report = node("a", "Download coverage report (.txt)", "button secondary"); report.href = `/translations/${job.job_id}/loss-report.txt`; actions.append(report);
  card.append(actions, node("p", `Job ID: ${job.job_id}`, "field-hint")); return card;
}
async function loadTranslations() {
  const jobs = await api("/translations");
  $("translation-jobs").replaceChildren(...(jobs.length ? jobs.map(translationCard) : [node("p", "No complete-book translation jobs yet.", "muted")]));
}
async function continueTranslation(jobId) {
  state.translationRunning = true; notice("");
  try {
    while (state.translationRunning) {
      const job = await api(`/translations/${jobId}/next`, {method: "POST"});
      $("translation-jobs").replaceChildren(translationCard(job));
      if (job.exportable || (!job.pending_segments && job.failed_segments)) break;
    }
  } catch (err) { notice(err.message); }
  finally { state.translationRunning = false; await loadTranslations().catch(() => {}); }
}
$("translation-form").onsubmit = action(async event => {
  event.preventDefault();
  const job = await api("/translations", {method: "POST", body: JSON.stringify({model_config_id: $("translation-model").value, profile_id: $("translation-profile").value})});
  $("translation-jobs").replaceChildren(translationCard(job)); toast("Translation job created");
});
$("translation-refresh").onclick = action(loadTranslations);

function renderChatMessage(message) {
  const bubble = node("article", null, `chat-message ${message.role}`);
  bubble.append(node("span", message.role === "user" ? "You" : "Book guide", "tiny-label"), richText(message.content));
  if (message.role === "assistant" && message.expected_chunk_count != null) {
    const coverage = node("p", `${message.context_complete ? "Complete context" : "Partial context"}: ${message.context_chunk_count}/${message.expected_chunk_count} passages${message.context_section_count ? ` across ${message.context_section_count} section${message.context_section_count === 1 ? "" : "s"}` : ""}`, `chat-coverage ${message.context_complete ? "complete" : "partial"}`);
    bubble.append(coverage);
  }
  if (message.source_chunk_ids?.length) {
    const details = node("details", null, "chat-sources"), summary = node("summary", `Source passage IDs (${message.source_chunk_ids.length})`), list = node("p", message.source_chunk_ids.join(", "));
    details.append(summary, list); bubble.append(details);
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
  document.querySelectorAll(".chat-thread").forEach(button => button.classList.toggle("active", button.dataset.threadId === id));
}
async function loadThreads() {
  const threads = await api("/chat/threads");
  $("chat-thread-list").replaceChildren(...threads.map(thread => { const button = node("button", null, "chat-thread"); button.type = "button"; button.dataset.threadId = thread.thread_id; button.classList.toggle("active", state.activeThread?.thread_id === thread.thread_id); button.append(node("strong", thread.title), node("span", thread.scope === "whole_book" ? "Whole book" : "One section", "muted")); button.onclick = action(() => openThread(thread.thread_id)); return button; }));
}
$("chat-scope").onchange = () => { $("chat-section-field").hidden = $("chat-scope").value !== "section"; state.activeThread = null; };
$("chat-new").onclick = () => { state.activeThread = null; $("chat-messages").replaceChildren(chatEmpty("A fresh conversation is ready. Choose a prompt or write your own question.")); document.querySelectorAll(".chat-thread").forEach(button => button.classList.remove("active")); $("chat-input").focus(); };
$("chat-messages").onclick = event => {
  const button = event.target.closest("[data-chat-prompt]"); if (!button) return;
  $("chat-input").value = button.dataset.chatPrompt; $("chat-input").focus();
};
$("chat-input").onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); $("chat-form").requestSubmit(); }
};
$("chat-form").onsubmit = action(async event => {
  event.preventDefault(); if ($("chat-send").disabled) return; const content = $("chat-input").value.trim(); if (!content) return;
  $("chat-send").disabled = true; notice("");
  if (!state.activeThread) {
    const section = state.sections.find(item => item.section_id === $("chat-section").value);
    state.activeThread = await api("/chat/threads", {method: "POST", body: JSON.stringify({title: content.slice(0, 72), scope: $("chat-scope").value, section_id: $("chat-scope").value === "section" ? $("chat-section").value : null, model_config_id: $("chat-model").value, profile_id: $("chat-profile").value})});
  }
  $("chat-messages").querySelector(".chat-empty, .quiet-empty")?.remove();
  $("chat-messages").append(renderChatMessage({role: "user", content, source_chunk_ids: []})); $("chat-input").value = "";
  const waitingText = state.activeThread.scope === "whole_book" ? "Loading and reading all 108 passages…" : "Reading every passage in this section…";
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
function renderKnowledgeBase() {
  const data = state.knowledge;
  if (!data) return;
  const corpus = data.corpus || {};
  const status = node("div", null, "knowledge-status-inner");
  const summary = node("div"); summary.append(node("span", corpus.complete ? "COMPLETE CORPUS" : "CORPUS NEEDS ATTENTION", `badge${corpus.complete ? "" : " warn"}`), node("h2", corpus.book_title || "Source corpus"), node("p", `${corpus.chunks ?? 0}/108 passages · ${corpus.sections ?? 0}/31 sections · ${corpus.chapters ?? 0}/27 chapters`, "muted"));
  const persona = data.author_persona || {};
  const integrity = node("div", null, "knowledge-integrity"); integrity.append(node("strong", corpus.chain_valid ? "Reading-order chain verified" : "Reading-order chain incomplete"), node("span", `Author harness v${persona.version || "?"} active · ${(persona.applied_modules || []).length} model paths`, "muted"), node("span", `${data.components.length} component guides available`, "muted"));
  status.append(summary, integrity); $("knowledge-status").replaceChildren(status);
  const term = $("knowledge-search").value.trim().toLowerCase();
  const components = data.components.filter(item => !term || JSON.stringify(item).toLowerCase().includes(term));
  $("knowledge-list").replaceChildren(...components.map(item => {
    const card = node("article", null, "panel knowledge-card");
    const top = node("div", null, "knowledge-card-head"); top.append(node("span", item.id.toUpperCase(), "tiny-label"), node("h2", item.title));
    card.append(top, node("p", item.purpose, "knowledge-purpose"));
    for (const [heading, values] of [["How to use it", item.instructions], ["What it guarantees", item.guarantees]]) {
      const section = node("section"); section.append(node("h3", heading));
      const list = node("ol"); values.forEach(value => list.append(node("li", value))); section.append(list); card.append(section);
    }
    if (item.id === "author_persona" && persona.content) {
      const details = document.createElement("details"); details.className = "persona-harness";
      const summary = document.createElement("summary"); summary.textContent = `Read permanent harness v${persona.version}`;
      const fingerprint = node("p", `SHA-256: ${persona.sha256}`, "field-hint persona-fingerprint");
      const content = node("pre", persona.content, "persona-content"); details.append(summary, fingerprint, content); card.append(details);
    }
    const routes = node("div", null, "knowledge-routes"); routes.append(node("h3", "API")); item.api.forEach(route => routes.append(node("code", route))); card.append(routes);
    return card;
  }));
  if (!components.length) $("knowledge-list").append(node("p", "No component guide matches that search.", "quiet-empty"));
}
async function loadKnowledgeBase() { state.knowledge = await api("/knowledge-base"); renderKnowledgeBase(); }
$("knowledge-search").oninput = renderKnowledgeBase;
$("knowledge-refresh").onclick = action(loadKnowledgeBase);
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
  $("english-ratio").value = data.values.english_ratio_threshold ?? 0.25;
  $("english-words").value = data.values.maximum_consecutive_english_words ?? 5;
  $("reviewer-enabled").checked = data.values.reviewer_enabled === true;
  $("glossary-json").value = JSON.stringify(data.glossary, null, 2);
  $("retrieval-status").textContent = data.dense_retrieval_enabled ? "Optional dense retrieval enabled." : "Optional embeddings are off. Source retrieval remains available.";
  renderModels(); editProfile(); apiExample();
}
$("settings-refresh").onclick = action(async () => { await loadWorkspace(); await loadSettings(); });
$("sync-models").onclick = action(async () => { state.models = await api("/models/sync", {method: "POST"}); await loadWorkspace(); toast("Model environment synchronized"); });
$("settings-profile").onchange = editProfile;
$("profile-form").onsubmit = action(async event => { event.preventDefault(); await put(`/profiles/${encodeURIComponent($("settings-profile").value)}`, {description: $("settings-profile-description").value, rules: JSON.parse($("settings-profile-rules").value), enabled: $("settings-profile-enabled").checked}); await loadWorkspace(); toast("Profile saved"); });
$("validation-form").onsubmit = action(async event => { event.preventDefault(); await put("/settings", {values: {english_ratio_threshold: Number($("english-ratio").value), maximum_consecutive_english_words: Number($("english-words").value), reviewer_enabled: $("reviewer-enabled").checked}}); toast("Language and integrity checks saved"); });
$("glossary-form").onsubmit = action(async event => { event.preventDefault(); await put("/settings/glossary", {glossary: JSON.parse($("glossary-json").value)}); toast("Glossary saved"); });
function apiExample() { $("api-example").textContent = `curl --fail '${location.origin}/runs/RUN_ID/export?format=${$("api-format").value}' \\\n+  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"`; }
$("api-format").onchange = apiExample;
$("copy-api").onclick = action(async () => { await navigator.clipboard.writeText($("api-example").textContent); toast("API example copied"); });
authenticate();
