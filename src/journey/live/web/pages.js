// The full pages: one journey with everything known about it, the builder (pick modules,
// see their results), and the accessibility scorecard. Pure, like render.js: HTML strings
// from the state, everything through `esc`.
//
// Nothing here knows a module. The state carries the list of modules there are
// (`state.modules`) and what each said (`state.results`), all in one shape: a verdict, a
// summary, findings. A new module shows up here without a change to this file.
//
// Each page shows the short answer first and folds the rest: a verdict and one sentence
// before the findings, the rules that fail before the ones that do not. `ui.open` is the
// set of folds a person has opened, so a fold stays open when the page is drawn again.
import { esc, plural } from "./format.js";
import { STOPPED, journeysOf } from "./model.js";
import { statusPill, shotStrip, sourceLinks, evidenceChips } from "./render.js";

const VERDICT_TONE = {"passes": "ok", "no problem found": "ok", "check": "warn", "fails": "stop"};
const VERDICT_ORDER = {"fails": 0, "check": 1, "passes": 2};      // anything else comes last
const SEVERITY_ORDER = {blocks: 0, serious: 1, minor: 2, hint: 3};
const DEFAULT_VALUE = "fr";          // shown for a pick that takes a value (a language)
const BACK = `<p class="back"><a href="#">← All journeys</a></p>`;

export function verdictChip(label, verdict) {
  const text = label ? `${label}: ${verdict}` : verdict;
  return `<span class="chip tone-${VERDICT_TONE[verdict] || "idle"}">${esc(text)}</span>`;
}

function list(items) {
  return items.length ? `<ul class="access">${items.map(i => `<li>${i}</li>`).join("")}</ul>` : "";
}

const words = kind => String(kind).replace(/_/g, " ");

// A part of the page that is closed until asked for, and stays as the person left it.
function fold(key, summary, body, ui, cls) {
  const open = ui && ui.open && ui.open.has(key);
  return `<details${cls ? ` class="${cls}"` : ""} data-key="${esc(key)}"${open ? " open" : ""}>` +
    `<summary>${summary}</summary>${body}</details>`;
}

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

// The picks in three short groups, by what running them takes.
const GROUPS = [
  ["Quick: judged from the walk you already have", c => !c.module.opt_in && c.walk === "light"],
  ["Needs one more walk on the emulator", c => !c.module.opt_in && c.walk !== "light"],
  ["Only when you ask for it", c => c.module.opt_in],
];

// Pick modules, get the command. The dashboard is read-only: it starts nothing.
// ui = {picks: Set of picks, value: string}
export function builderPanel(state, ui, journeyId) {
  const all = choices(state.modules);
  if (!all.length) return "";
  const picks = (ui && ui.picks) || new Set(), value = (ui && ui.value) || "";
  const row = c =>
    `<label class="pick" title="For ${esc(c.module.who)}"><input type="checkbox" data-pick="${esc(c.pick)}"${picks.has(c.pick) ? " checked" : ""}>` +
    `<span><b>${esc(c.label)}</b>` +
    (c.value ? ` <input type="text" class="pickvalue" data-pickvalue size="6" value="${esc(value || DEFAULT_VALUE)}" aria-label="${esc(c.walk)} code">` : "") +
    `<br><small>${esc(c.module.about)}</small></span></label>`;
  const groups = GROUPS.map(([title, belongs]) => [title, all.filter(belongs)]).filter(([, items]) => items.length)
    .map(([title, items]) => `<h3 class="pickgroup">${esc(title)}</h3><div class="picks">${items.map(row).join("")}</div>`).join("");
  const command = buildCommand(state, picks, value, journeyId);
  return `<div class="builder" data-journey="${esc(journeyId || "")}">${groups}` +
    `<div class="cmd"><code id="buildcmd">${esc(command || "tick at least one module")}</code>` +
    `<button type="button" data-copy="buildcmd"${command ? "" : " disabled"}>Copy</button></div>` +
    `<p class="fine">Run the command in a terminal. This page only shows results: it starts nothing.</p></div>`;
}

// ---- results --------------------------------------------------------------------------------
function about(found) {
  const bits = Object.entries(found.facts || {})
    .filter(([, v]) => typeof v !== "object").map(([k, v]) => `${esc(words(k))}: ${esc(v)}`);
  if (found.cost_usd) bits.push(`model cost $${esc(Number(found.cost_usd).toFixed(2))}`);
  if (found.walk) bits.push(`walk: ${esc(found.walk)}`);
  if (found.at) bits.push(`judged ${esc(String(found.at).slice(0, 16).replace("T", " "))}`);
  return bits.length ? `<p class="fine">${bits.join(" · ")}</p>` : "";
}

// Findings of one kind together, the kinds that matter most first: {kind, severity, items}.
export function byKind(findings) {
  const groups = new Map();
  for (const f of findings || []) {
    if (!groups.has(f.kind)) groups.set(f.kind, {kind: f.kind, severity: f.severity, items: []});
    const g = groups.get(f.kind);
    g.items.push(f);
    if ((SEVERITY_ORDER[f.severity] ?? 9) < (SEVERITY_ORDER[g.severity] ?? 9)) g.severity = f.severity;
  }
  return [...groups.values()].sort((a, b) =>
    (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9) || b.items.length - a.items.length);
}

// What one module said about one journey: the verdict and one sentence. The findings are
// one click away, counted by kind in the line that opens them.
export function resultBlock(key, found, ui, where) {
  const groups = byKind(found.findings);
  const counted = groups.map(g => `${esc(words(g.kind))} (${g.items.length})`).join(" · ");
  const detail = groups.map(g =>
    `<h4>${esc(words(g.kind))} <small>${esc(g.severity === "hint" ? "a place to look" : g.severity)}</small></h4>` +
    list(g.items.map(f => `${f.where ? `<b>${esc(f.where)}</b>: ` : ""}${esc(f.detail)}`))).join("");
  return `<div class="check"><h3>${esc(found.label || key)} ${verdictChip("", found.verdict)}</h3>` +
    (found.summary ? `<p>${esc(found.summary)}</p>` : "") +
    (groups.length ? fold(`result:${where || ""}:${key}`, counted, detail + about(found), ui) : "") + `</div>`;
}

function inOrder(results) {
  return Object.entries(results || {}).sort(([, a], [, b]) =>
    (VERDICT_ORDER[a.verdict] ?? 3) - (VERDICT_ORDER[b.verdict] ?? 3));
}

// One journey, in full: the walk, what the modules said, and the builder for more.
// ui = {picks, value, open}: what is ticked in the builder, and which folds are open
export function journeyPage(state, journeyId, embedded, ui) {
  const j = journeysOf(state).find(x => x.id === journeyId);
  if (!j) return `${BACK}<div class="empty">This journey is not on the list (any more).</div>`;
  const entry = (state.results && state.results.journeys[journeyId]) || {};
  const steps = (j.steps || []).map(s => `<li>${esc(s)}</li>`).join("");
  const links = sourceLinks(j), pictures = shotStrip(state, j, embedded);
  const plan = (steps ? `<h3>Expected steps</h3><ol>${steps}</ol>` : "") +
    (j.done_when ? `<p><b>Done when:</b> ${esc(j.done_when)}</p>` : "") +
    (links ? `<h3>Sources</h3><div class="src">${links}</div>` : "");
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
    (plan ? fold(`plan:${j.id}`, "Expected steps and sources", plan, ui) : "") + `</section>`;
  const found = inOrder(entry.results);
  const glance = found.length
    ? `<div class="chips glance">${found.map(([key, r]) => verdictChip(r.label || key, r.verdict)).join("")}</div>` : "";
  const results = found.length ? found.map(([key, r]) => resultBlock(key, r, ui, j.id)).join("")
    : `<p class="fine">No module has been run on this journey yet.</p>`;
  const builder = builderPanel(state, ui, j.id);
  return BACK + `<div class="pagehead">${statusPill(j.status)}<h2>${esc(j.name)}</h2></div>` +
    `<p class="goal">${esc(j.goal)}</p>` + walk +
    `<section class="panel"><h2>What the modules found <a class="link" href="#scorecard">scorecard →</a></h2>${glance}${results}</section>` +
    (builder ? `<section class="panel">${fold(`builder:${j.id}`, "<h2>Run more modules on this journey</h2>", builder, ui, "section")}</section>` : "");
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
  return `<section class="panel"><h2>Journey by journey</h2><div class="wide"><table class="card grid"><thead><tr><th>Journey</th>` +
    `${keys.map(k => `<th>${esc(labels[k])}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div></section>`;
}

// The builder for the whole app: pick modules, then every journey against what was run.
export function buildPage(state, ui) {
  const builder = builderPanel(state, ui, "");
  return BACK + `<div class="pagehead"><h2>Modules: ${esc(state.app.name)}</h2></div>` +
    `<p class="goal">A module asks one question about each walked journey. Tick the ones you want.</p>` +
    (builder ? `<section class="panel"><h2>Pick modules</h2>${builder}</section>`
      : `<div class="empty">The list of modules is shown when this page is served by <code>journey serve</code>. See <code>journey modules</code>.</div>`) +
    (state.results ? byJourney(state.results) : "");
}

// One rule: what it asks in plain words first, its number and name after.
function ruleRow(r, ui) {
  return `<tr class="${r.status === "fails" ? "bad" : ""}"><td>${esc(r.means)}<br><span class="fine">${esc(r.id)} ${esc(r.name)} · level ${esc(r.level)}</span></td>` +
    `<td>${r.status === "fails" ? `${esc(r.findings)} in ${plural(r.journeys, "journey")}` : verdictChip("", r.status)}` +
    (r.examples.length ? fold(`card:examples:${r.id}`, "examples", list(r.examples.map(esc)), ui) : "") +
    (r.status === "not checked" ? `<br><span class="fine">run: ${esc((r.covered_by || []).join(", "))}</span>` : "") + `</td></tr>`;
}

function ruleTable(rows, second, ui) {
  return `<table class="card"><thead><tr><th>The rule asks that</th><th>${esc(second)}</th></tr></thead><tbody>${rows.map(r => ruleRow(r, ui)).join("")}</tbody></table>`;
}

// The whole app against the WCAG 2.2 rules: the rules with findings first, the rest folded.
export function scorecardPage(state, ui) {
  const results = state.results, card = results && results.scorecard;
  if (!card) {
    return `${BACK}<div class="empty">No module has been run yet. Start with ` +
      `<code>journey build ${esc(state.app.id)}</code> after a walk, or <a href="#build">pick modules</a>.</div>`;
  }
  const of = status => card.rows.filter(r => r.status === status);
  const failing = of("fails"), clear = of("no problem found"), unchecked = of("not checked");
  return BACK + `<div class="pagehead"><h2>Accessibility scorecard: ${esc(state.app.name)}</h2></div>` +
    `<p class="goal"><b>${failing.length}</b> rules with findings · <b>${clear.length}</b> with no problem found · ` +
    `<b>${unchecked.length}</b> not checked</p>` +
    `<section class="panel"><h2>Rules with findings</h2>` +
    (failing.length ? ruleTable(failing, "Findings", ui) : `<p class="fine">None of the rules that were checked has a finding.</p>`) +
    (clear.length ? fold("card:clear", `${plural(clear.length, "rule")} with no problem found`, ruleTable(clear, "Result", ui), ui) : "") +
    (unchecked.length ? fold("card:unchecked", `${plural(unchecked.length, "rule")} not checked yet`, ruleTable(unchecked, "Result", ui), ui) : "") +
    `<p class="fine">${esc(card.note)}</p></section>` + byJourney(results);
}
