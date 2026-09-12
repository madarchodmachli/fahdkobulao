"use strict";
// No provider keys or workflow tokens are stored in the browser.
const $ = id => document.getElementById(id);
const state = {sections: [], profiles: [], models: [], page: "adapt", offset: 0, busy: false};
const labels = {adapt: "Adapt", library: "Library", compare: "Compare models", usage: "Usage", settings: "Settings & API"};
function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = String(text);
  if (className) el.className = className;
  return el;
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
    card.onclick = () => { $("adapt-section").value = s.section_id; document.querySelector('[name="adapt-mode"][value="section"]').checked = true; modes(); showPage("adapt"); };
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
  for (const id of ["adapt-section", "compare-section"]) options(id, sections, "section_id", s => s.display_title);
  for (const id of ["adapt-profile", "compare-profile"]) options(id, profiles.filter(p => p.enabled), "id", p => p.name);
  options("settings-profile", profiles, "id", p => p.name); editProfile();
  const available = models.filter(m => m.enabled && m.available && m.role === "generator");
  options("adapt-model", available, "id", m => m.display_name);
  $("model-notice").hidden = !!available.length;
  $("model-notice").textContent = "No generation model is ready. Configure a free-tier model and credentials in your server environment, seed the model registry, then refresh.";
  $("compare-models").replaceChildren(...available.map(m => {
    const label = node("label", null, "model-choice"), input = node("input"); input.type = "checkbox"; input.value = m.id; input.onchange = readyButtons;
    label.append(input, node("span", m.display_name)); return label;
  }));
  const count = sections.reduce((sum, s) => sum + s.chunk_count, 0);
  $("sidebar-corpus").textContent = `${sections.length} sections · ${count} passages`;
  $("collection-summary").textContent = `${sections.length} sections, ${count} original source passages. Preserved in reading order.`;
  $("connection-status").textContent = "Library connected";
  renderSections(); readyButtons(); modes(); renderModels();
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
  state.page = page;
  document.querySelectorAll(".page").forEach(el => { el.hidden = el.id !== `page-${page}`; });
  document.querySelectorAll("[data-page]").forEach(el => { el.classList.toggle("active", el.dataset.page === page); el.removeAttribute("aria-current"); if (el.dataset.page === page) el.setAttribute("aria-current", "page"); });
  $("breadcrumb-page").textContent = labels[page]; closeMenu();
  if (page === "usage") loadUsage().catch(err => notice(err.message));
  if (page === "settings") loadSettings().catch(err => notice(err.message));
}
document.querySelectorAll("[data-page]").forEach(el => { el.onclick = () => showPage(el.dataset.page); });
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
function resultView(run) {
  const view = node("article", null, "run-result");
  const top = node("div", null, "run-topline"); top.append(node("span", run.model_name || "Adaptation", "tiny-label"), node("span", run.status.replaceAll("_", " "), "badge" + (run.exportable ? "" : " warn")));
  view.append(top, node("h2", run.title || (run.exportable ? "Your adaptation" : "This run needs attention")));
  if (run.error) view.append(node("p", run.error.message, "notice"));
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
  const details = node("details", null, "advanced"); details.append(node("summary", "Source references & validation"));
  for (const p of run.provenance || []) details.append(node("p", `Paragraph ${p.paragraph_index + 1}: ${p.source_chunk_ids.join(", ")} · ${p.transformation_type.replaceAll("_", " ")}`, "provenance-item"));
  details.append(node("pre", JSON.stringify(run.validation || {}, null, 2)), node("p", `Run ID: ${run.run_id}`, "field-hint")); view.append(details);
  return view;
}
for (const prefix of ["adapt", "compare"]) $(prefix + "-form").onsubmit = async event => {
  event.preventDefault(); if (state.busy) return;
  const body = payload(prefix);
  if (prefix === "adapt") body.model_config_id = $("adapt-model").value;
  else body.model_config_ids = [...document.querySelectorAll('#compare-models input:checked')].map(el => el.value);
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
async function loadUsage() {
  const summary = await api("/usage/summary"), grid = node("div", null, "metric-grid");
  for (const [label, value] of [["Requests today", summary.requests_today], ["Completed today", summary.completed_runs], ["Tokens today (reported)", summary.total_tokens_today], ["Estimated cost (reported)", "$" + Number(summary.estimated_cost_today).toFixed(4)], ["Language pass rate", (summary.roman_urdu_pass_rate * 100).toFixed(0) + "%"], ["Active runs", summary.active_runs]]) {
    const card = node("div", null, "panel metric"); card.append(node("span", label, "tiny-label"), node("strong", value)); grid.append(card);
  }
  $("usage-content").replaceChildren(grid, node("p", "Totals include reported usage only. Unknown provider usage is not a free request or a zero-cost guarantee.", "notice"));
}
$("usage-refresh").onclick = action(loadUsage);
setInterval(() => { if (state.page === "usage" && !document.hidden && !$("workspace").hidden) loadUsage().catch(err => notice(err.message)); }, 30000);
function renderModels() {
  $("settings-models").replaceChildren(...state.models.map(model => {
    const row = node("div", null, "model-setting"); row.append(node("strong", model.display_name), node("p", `${model.available ? "Configured" : "Not ready"} · ${model.enabled ? "Enabled" : "Disabled"} · ${model.parameters?.free_tier === true ? "Free-tier declared" : "Free tier not confirmed"}`, "field-hint")); return row;
  }));
}
async function loadSettings() {
  const data = await api("/settings");
  $("english-ratio").value = data.values.english_ratio_threshold ?? 0.25;
  $("english-words").value = data.values.maximum_consecutive_english_words ?? 5;
  $("glossary-json").value = JSON.stringify(data.glossary, null, 2);
  $("retrieval-status").textContent = data.dense_retrieval_enabled ? "Optional dense retrieval enabled." : "Optional embeddings are off. Source retrieval remains available.";
  renderModels(); editProfile(); apiExample();
}
$("settings-refresh").onclick = action(async () => { await loadWorkspace(); await loadSettings(); });
$("settings-profile").onchange = editProfile;
$("profile-form").onsubmit = action(async event => { event.preventDefault(); await put(`/profiles/${encodeURIComponent($("settings-profile").value)}`, {description: $("settings-profile-description").value, rules: JSON.parse($("settings-profile-rules").value), enabled: $("settings-profile-enabled").checked}); await loadWorkspace(); toast("Profile saved"); });
$("validation-form").onsubmit = action(async event => { event.preventDefault(); await put("/settings", {values: {english_ratio_threshold: Number($("english-ratio").value), maximum_consecutive_english_words: Number($("english-words").value)}}); toast("Language checks saved"); });
$("glossary-form").onsubmit = action(async event => { event.preventDefault(); await put("/settings/glossary", {glossary: JSON.parse($("glossary-json").value)}); toast("Glossary saved"); });
function apiExample() { $("api-example").textContent = `curl --fail '${location.origin}/runs/RUN_ID/export?format=${$("api-format").value}' \\\n+  --header "Authorization: Bearer $WORKFLOW_API_TOKEN"`; }
$("api-format").onchange = apiExample;
$("copy-api").onclick = action(async () => { await navigator.clipboard.writeText($("api-example").textContent); toast("API example copied"); });
authenticate();
