// The full pages: one journey with everything known about it, the builder (pick modules,
// see their results), and the accessibility scorecard. Pure, like render.js: HTML strings
// from the state, everything through `esc`.
//
// Nothing here knows a module. The state carries the list of modules there are
// (`state.modules`) and what each said (`state.results`), all in one shape: a verdict, a
// summary, findings. A new module shows up here without a change to this file.
import { esc } from "./format.js";
import { STOPPED, journeysOf } from "./model.js";
import { statusPill, shotStrip, sourceLinks, evidenceChips } from "./render.js";

const VERDICT_TONE = {"passes": "ok", "no problem found": "ok", "check": "warn", "fails": "stop"};
const SEVERITY_TONE = {blocks: "stop", serious: "stop", minor: "warn", hint: "idle"};
const DEFAULT_VALUE = "fr";          // shown for a pick that takes a value (a language)

export function verdictChip(label, verdict) {
  const text = label ? `${label}: ${verdict}` : verdict;
  return `<span class="chip tone-${VERDICT_TONE[verdict] || "idle"}">${esc(text)}</span>`;
}

function list(items) {
  return items.length ? `<ul class="access">${items.map(i => `<li>${i}</li>`).join("")}</ul>` : "";
}

const words = kind => String(kind).replace(/_/g, " ");

// ---- picks ----------------------------------------------------------------------------------
// Everything that can be picked: each module on its usual walk, then on every other walk it
// can judge. A walk that takes a value ("language=") is picked with a value: localization:fr.
export function choices(modules) {
  const out = [];
  for (const m of modules || []) {
    const takesValue = m.walk.endsWith("=");
    out.push({pick: m.key, module: m, label: m.label, value: takesValue,
              walk: takesValue ? m.walk.slice(0, -1) : m.walk});
    for (const w of m.walks.filter(w => w !== m.walk && !w.endsWith("=")))
      out.push({pick: `${m.key}:${w}`, module: m, label: `${m.label} (${w})`, value: false, walk: w});
  }
  return out;
}

// The command that runs the picked modules. `picked`: the picks that are ticked;
// `value`: what a pick that takes a value is given (a language code).
export function buildCommand(state, picked, value, journeyId) {
  const all = choices(state.modules);
  const names = all.filter(c => picked.has(c.pick))
    .map(c => c.value ? `${c.pick}:${(value || DEFAULT_VALUE).trim() || DEFAULT_VALUE}` : c.pick);
  if (!names.length) return "";
  return `journey build ${state.app.id} --with ${names.join(",")}` + (journeyId ? ` --journey ${journeyId}` : "");
}

// Pick modules, get the command. The dashboard is read-only: it starts nothing.
// ui = {picks: Set of picks, value: string}
export function builderPanel(state, ui, journeyId) {
  const all = choices(state.modules);
  if (!all.length) return "";
  const picks = (ui && ui.picks) || new Set(), value = (ui && ui.value) || "";
  const rows = all.map(c =>
    `<label class="pick"><input type="checkbox" data-pick="${esc(c.pick)}"${picks.has(c.pick) ? " checked" : ""}>` +
    `<span><b>${esc(c.label)}</b>` +
    (c.value ? ` <input type="text" class="pickvalue" data-pickvalue size="6" value="${esc(value || DEFAULT_VALUE)}" aria-label="${esc(c.walk)} code">` : "") +
    `<br><small>${esc(c.module.about)} For ${esc(c.module.who)}.` +
    ` Walk: ${esc(c.walk)}${c.module.uses_model ? "" : " · judged in code"}` +
    `${c.module.opt_in ? " · opt-in: runs only when named" : ""}</small></span></label>`).join("");
  const command = buildCommand(state, picks, value, journeyId);
  return `<div class="builder" data-journey="${esc(journeyId || "")}"><div class="picks">${rows}</div>` +
    `<p class="fine">Tick what you want, then run this in a terminal. A walk that is already saved is reused; ` +
    `a missing one is made on the emulator first. This page only shows results: it starts nothing.</p>` +
    `<div class="cmd"><code id="buildcmd">${esc(command || "tick at least one module")}</code>` +
    `<button type="button" data-copy="buildcmd"${command ? "" : " disabled"}>Copy</button></div></div>`;
}

// ---- results --------------------------------------------------------------------------------
function facts(found) {
  const bits = Object.entries(found.facts || {})
    .filter(([, v]) => typeof v !== "object").map(([k, v]) => `${esc(words(k))}: ${esc(v)}`);
  if (found.cost_usd) bits.push(`model cost $${esc(Number(found.cost_usd).toFixed(2))}`);
  if (found.walk) bits.push(`walk: ${esc(found.walk)}`);
  if (found.at) bits.push(`judged ${esc(String(found.at).slice(0, 16).replace("T", " "))}`);
  return bits.length ? `<p class="fine">${bits.join(" · ")}</p>` : "";
}

// What one module said about one journey.
export function resultBlock(key, found) {
  const all = found.findings || [];
  const shown = all.filter(f => f.severity !== "hint"), hints = all.filter(f => f.severity === "hint");
  const item = f => `<span class="chip tone-${SEVERITY_TONE[f.severity] || "idle"}">${esc(f.severity)}</span> ` +
    `<b>${esc(words(f.kind))}</b>${f.where ? ` · ${esc(f.where)}` : ""}: ${esc(f.detail)}`;
  return `<div class="check"><h3>${esc(found.label || key)} ${verdictChip("", found.verdict)}</h3>` +
    (found.summary ? `<p>${esc(found.summary)}</p>` : "") + list(shown.map(item)) +
    (hints.length ? `<details><summary>${hints.length} places to look</summary>${list(hints.map(item))}</details>` : "") +
    facts(found) + `</div>`;
}

// One journey, in full: the walk, what the modules said, and the builder for more.
// ui = {picks, value}: what is ticked in the builder
export function journeyPage(state, journeyId, embedded, ui) {
  const j = journeysOf(state).find(x => x.id === journeyId);
  const back = `<p class="back"><a href="#">← All journeys</a></p>`;
  if (!j) return `${back}<div class="empty">This journey is not on the list (any more).</div>`;
  const entry = (state.results && state.results.journeys[journeyId]) || {};
  const steps = (j.steps || []).map(s => `<li>${esc(s)}</li>`).join("");
  const links = sourceLinks(j), pictures = shotStrip(state, j, embedded);
  const walk = `<section class="panel"><h2>The walk</h2>` +
    `<div class="chips"><span class="chip">${j.origin === "explorer" ? "found in the app" : "from research"}</span>` +
    (j.corrected ? `<span class="chip tone-info">changed by the walk</span>` : "") +
    (j.stopped_by ? `<span class="chip">stopped: ${esc(STOPPED[j.stopped_by] || j.stopped_by)}</span>` : "") +
    evidenceChips(state, j) + `</div>` +
    (j.outcome ? `<p>${esc(j.outcome)}</p>` : "") +
    (j.check ? `<p><b>Second look:</b> ${esc(j.check)}</p>` : "") +
    (j.app_note ? `<p><b>What the app showed:</b> ${esc(j.app_note)}</p>` : "") +
    (j.needs_first ? `<p><b>Needed first:</b> ${esc(j.needs_first)}</p>` : "") +
    (pictures ? `<div class="strip">${pictures}</div>` : "") +
    `<h3>Expected steps</h3><ol>${steps}</ol>` +
    (j.done_when ? `<p><b>Done when:</b> ${esc(j.done_when)}</p>` : "") +
    (links ? `<h3>Sources</h3><div class="src">${links}</div>` : "") + `</section>`;
  const found = Object.entries(entry.results || {});
  const results = found.length ? found.map(([key, r]) => resultBlock(key, r)).join("")
    : `<p class="fine">No module has been run on this journey yet. Pick some below.</p>`;
  const builder = builderPanel(state, ui, j.id);
  return back + `<div class="pagehead">${statusPill(j.status)}<h2>${esc(j.name)}</h2></div>` +
    `<p class="goal">${esc(j.goal)}</p>` + walk +
    `<section class="panel"><h2>What the modules found <a class="link" href="#scorecard">accessibility scorecard for the whole app →</a></h2>${results}</section>` +
    (builder ? `<section class="panel"><h2>Run modules on this journey</h2>${builder}</section>` : "");
}

// Every journey against every pick that has a result.
function byJourney(results) {
  const keys = [], labels = {};
  for (const entry of Object.values(results.journeys))
    for (const [key, r] of Object.entries(entry.results || {}))
      if (!(key in labels)) { keys.push(key); labels[key] = r.label || key; }
  if (!keys.length) return "";
  const rows = Object.entries(results.journeys).map(([id, entry]) =>
    `<tr><td><a href="#journey/${encodeURIComponent(id)}">${esc(entry.name || id)}</a></td>` +
    keys.map(k => `<td>${(entry.results || {})[k] ? verdictChip("", entry.results[k].verdict) : ""}</td>`).join("") + `</tr>`).join("");
  return `<section class="panel"><h2>Journey by journey</h2><div class="wide"><table class="card"><thead><tr><th>Journey</th>` +
    `${keys.map(k => `<th>${esc(labels[k])}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div></section>`;
}

// The builder for the whole app: pick modules, then every journey against what was run.
export function buildPage(state, ui) {
  const back = `<p class="back"><a href="#">← All journeys</a></p>`;
  const builder = builderPanel(state, ui, "");
  return back + `<div class="pagehead"><h2>Modules: ${esc(state.app.name)}</h2></div>` +
    `<p class="goal">A module is one question about a walked journey: could a blind person do it, does it work in dark mode, is it translated. ` +
    `Each stands alone. Pick the ones you want; only those run.</p>` +
    (builder ? `<section class="panel"><h2>Pick modules</h2>${builder}` +
      `<p class="fine">Without <code>--journey</code> the modules run on every completed journey. One module on one screenshot, with no app: ` +
      `<code>journey use MODULE --png FILE</code>.</p></section>`
      : `<div class="empty">The list of modules is shown when this page is served by <code>journey serve</code>. See <code>journey modules</code>.</div>`) +
    (state.results ? byJourney(state.results) : "");
}

// The whole app against the WCAG 2.2 rules, then every journey against what was run.
export function scorecardPage(state) {
  const back = `<p class="back"><a href="#">← All journeys</a></p>`;
  const results = state.results, card = results && results.scorecard;
  if (!card) {
    return `${back}<div class="empty">No module has been run yet. Start with ` +
      `<code>journey build ${esc(state.app.id)} --with all</code> after a walk, or <a href="#build">pick modules</a>.</div>`;
  }
  const c = card.counts;
  const rows = card.rows.map(r =>
    `<tr class="${r.status === "fails" ? "bad" : ""}"><td><b>${esc(r.id)}</b> ${esc(r.name)}<br><span class="fine">${esc(r.means)}</span></td>` +
    `<td>${esc(r.level)}</td><td>${verdictChip("", r.status)}</td>` +
    `<td>${r.findings ? `${esc(r.findings)} in ${esc(r.journeys)} journeys` : ""}` +
    (r.examples.length ? `<details><summary>examples</summary>${list(r.examples.map(esc))}</details>` : "") +
    (r.status === "not checked" ? `<span class="fine">covered by: ${esc((r.covered_by || []).join(", "))}</span>` : "") + `</td></tr>`).join("");
  return back + `<div class="pagehead"><h2>Accessibility scorecard: ${esc(state.app.name)}</h2></div>` +
    `<p class="goal"><b>${c.fails}</b> rules with evidence against them · <b>${c["no problem found"]}</b> with no problem found · ` +
    `<b>${c["not checked"]}</b> not checked. ${esc(card.note)}</p>` +
    `<section class="panel"><h2>Against the WCAG 2.2 rules</h2><table class="card"><thead><tr><th>Rule</th><th>Level</th><th>Result</th><th>Evidence</th></tr></thead><tbody>${rows}</tbody></table></section>` +
    byJourney(results);
}
