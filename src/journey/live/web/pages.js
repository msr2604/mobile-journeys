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
import { dayTime, esc, plural, runStarted } from "./format.js";
import { STOPPED, journeysOf, stopsByReason } from "./model.js";
import { statusPill, shotStrip, sourceLinks, evidenceChips } from "./render.js";
import { plainKind, plainVerdict, peopleIcon, peopleName } from "./plain.js";

const VERDICT_TONE = {"passes": "ok", "no problem found": "ok", "check": "warn", "to look at": "warn", "fails": "stop"};
// anything else comes last ("passes" is how results saved before 0.2.2 said it)
const VERDICT_ORDER = {"fails": 0, "check": 1, "no problem found": 2, "passes": 2};
const SEVERITY_ORDER = {blocks: 0, serious: 1, minor: 2, hint: 3};
const DEFAULT_VALUE = "fr";          // shown for a pick that takes a value (a language)
const BACK = `<p class="back"><a href="#issues">← Issues</a></p>`;
const EXAMPLES = 5;                  // the most repeated findings shown under an issue
const SEVERITY_WORDS = {blocks: "🚫 stops people", serious: "⚠️ serious", minor: "minor", hint: "worth a look"};

// The way back from one journey: to the list it was opened from (`ui.back`).
function backToList(ui) {
  return `<p class="back"><a href="${esc((ui && ui.back) || "#")}">← Back to the list</a></p>`;
}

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
  // the platform the page shows: the command's own default is android
  const platform = state.app.platform && state.app.platform !== "android" ? ` --platform ${state.app.platform}` : "";
  return `journey build ${state.app.id}${platform} --with ${names.join(",")}` + (journeyId ? ` --journey ${journeyId}` : "");
}

// The picks in three short groups, by what running them takes.
const GROUPS = [
  ["Quick: judged from the walk you already have", c => !c.module.opt_in && c.walk === "light"],
  ["Needs a second pass on the emulator", c => !c.module.opt_in && c.walk !== "light"],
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
  if (found.at) bits.push(`judged ${esc(dayTime(found.at) || found.at)}`);     // local time, like every other
  return bits.length ? `<p class="fine">${bits.join(" · ")}</p>` : "";
}

// Which walk a result was judged on, and when that walk was made: "Judged on the second
// pass of Nov 29, 10:26 AM". The server names the kind of walk (`judged_on`) and says when
// a newer walk would be judged now (`out_of_date`). "" when the result names no run: it was
// not judged on any walk.
export function judgedOn(found) {
  if (!found.run) return "";
  const when = dayTime(runStarted(found.run));
  const what = found.judged_on || (found.walk ? `the ${found.walk} walk` : "");
  if (!what) return "";
  const stale = found.out_of_date
    ? ` · <span class="stale" title="${esc(found.out_of_date_why || "")}">out of date: build again</span>` : "";
  return `<p class="fine">Judged on ${esc(what)}${when ? ` of ${esc(when)}` : ""}${stale}</p>`;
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

// Who a result is for, in a few words with a picture: "🎨 Colour-blind and low-vision
// people · dark". `who`: the module's own words for them; without them, the module's label.
// `twin`: another check on the page is for the same people, so this one names its module.
function resultTitle(key, found, who, twin) {
  if (!who) return esc(found.label || key);
  const walk = key.includes(":") ? ` · ${key.split(":")[1]}`
    : twin ? ` · ${String(found.label || key).toLowerCase()}` : "";
  return `<span aria-hidden="true">${peopleIcon(who)}</span> ${esc(peopleName(who) + walk)}`;
}

function verdictMark(verdict) {
  const v = plainVerdict(verdict);
  return `<span class="chip tone-${v.tone}"><span aria-hidden="true">${v.mark}</span> ${esc(v.words)}</span>`;
}

// What one module said about one journey: for whom, how it went, one sentence. What it
// found, which walk it judged and when, are one click away; with nothing found, there is
// nothing to open.
export function resultBlock(key, found, ui, where, who, twin) {
  const groups = byKind(found.findings);
  const counted = groups.map(g => `${esc(plainKind(g.kind))} (${g.items.length})`).join(" · ");
  const detail = groups.map(g =>
    `<h4>${esc(words(g.kind))} <small>${esc(g.severity === "hint" ? "a place to look" : g.severity)}</small></h4>` +
    list(g.items.map(f => `${f.where ? `<b>${esc(f.where)}</b>: ` : ""}${esc(f.detail)}`))).join("");
  return `<div class="check"><h3>${resultTitle(key, found, who, twin)} ${verdictMark(found.verdict)}</h3>` +
    (found.summary ? `<p>${esc(found.summary)}</p>` : "") +
    (groups.length ? fold(`result:${where || ""}:${key}`, counted,
      detail + (who ? `<p class="fine">Checked by ${esc(found.label || key)}</p>` : "") + judgedOn(found) + about(found), ui) : "") +
    `</div>`;
}

function inOrder(results) {
  return Object.entries(results || {}).sort(([, a], [, b]) =>
    (VERDICT_ORDER[a.verdict] ?? 3) - (VERDICT_ORDER[b.verdict] ?? 3));
}

// One journey, in full: the walk, what the modules said, and the builder for more.
// ui = {picks, value, open}: what is ticked in the builder, and which folds are open
export function journeyPage(state, journeyId, embedded, ui) {
  const j = journeysOf(state).find(x => x.id === journeyId);
  if (!j) return `${backToList(ui)}<div class="empty">This journey is not on the list (any more).</div>`;
  const entry = (state.results && state.results.journeys[journeyId]) || {};
  const steps = (j.steps || []).map(s => `<li>${esc(s)}</li>`).join("");
  const links = sourceLinks(j), pictures = shotStrip(state, j, embedded);
  const plan = (steps ? `<h3>Expected steps</h3><ol>${steps}</ol>` : "") +
    (j.done_when ? `<p><b>Done when:</b> ${esc(j.done_when)}</p>` : "") +
    (links ? `<h3>Sources</h3><div class="src">${links}</div>` : "");
  const walk = `<section class="panel"><h2>What happened</h2>` +
    `<div class="chips"><span class="chip">${j.origin === "explorer" ? "found in the app" : "from research"}</span>` +
    (j.corrected ? `<span class="chip tone-info">changed by the walk</span>` : "") +
    (j.stopped_by ? `<span class="chip">stopped: ${esc(STOPPED[j.stopped_by] || j.stopped_by)}</span>` : "") +
    evidenceChips(state, j) + `</div>` +
    (j.outcome ? `<p>${esc(j.outcome)}</p>` : "") +
    (j.check ? `<p><b>Second look:</b> ${esc(j.check)}</p>` : "") +
    (j.stop_note ? `<p><b>What stopped it:</b> ${esc(j.stop_note)}</p>` : "") +
    (j.app_note ? `<p><b>What the app showed:</b> ${esc(j.app_note)}</p>` : "") +
    (j.needs_first ? `<p><b>Needed first:</b> ${esc(j.needs_first)}</p>` : "") +
    ((j.conditions || []).length ? `<p><b>Only available under:</b> ${
      j.conditions.map(c => esc(`${c.kind.replace("_", " ")}: ${c.detail}`)).join("; ")}</p>` : "") +
    (pictures ? `<div class="strip">${pictures}</div>` : "") +
    (plan ? fold(`plan:${j.id}`, "Expected steps and sources", plan, ui) : "") + `</section>`;
  const found = inOrder(entry.results);
  const who = new Map((state.modules || []).map(m => [m.key, m.who]));
  const whoOf = key => who.get(key.split(":")[0]);
  const plainOnes = found.filter(([key]) => !key.includes(":")).map(([key]) => whoOf(key));
  const twin = key => !key.includes(":") && plainOnes.filter(w => w === whoOf(key)).length > 1;
  // one line per group of people, the ones with trouble first
  const glance = found.length
    ? `<ul class="glance">${found.map(([key, r]) => `<li><span>${resultTitle(key, r, whoOf(key), twin(key))}</span> ${verdictMark(r.verdict)}</li>`).join("")}</ul>` : "";
  const results = found.length ? fold(`results:${j.id}`, "What each check found",
      found.map(([key, r]) => resultBlock(key, r, ui, j.id, whoOf(key), twin(key))).join(""), ui)
    : `<p class="fine">No module has been run on this journey yet.</p>`;
  const builder = builderPanel(state, ui, j.id);
  return backToList(ui) + `<div class="pagehead">${statusPill(j.status)}<h2>${esc(j.name)}</h2></div>` +
    `<p class="goal">${esc(j.goal)}</p>` + walk +
    `<section class="panel"><h2>Who could do this? <a class="link" href="#scorecard">rule by rule →</a></h2>${glance}${results}</section>` +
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

// Issues, not findings: one row per kind of problem a module found, with the journeys
// it was found in. The same problem seen in twelve journeys is one issue, not twelve.
// Each row: {pick, label, kind, severity, worse, findings, journeys: [[id, name]], examples:
// [[text, journeys]], stale}. `stale`: how many of those journeys have this result out of
// date (judged on an older walk than a build would judge now). `severity` is how bad its findings mostly are; `worse` names a
// worse one and how many findings have it ([severity, count]), or is null. The worst and
// the most widespread come first.
export function issues(results) {
  const rows = new Map();
  for (const [id, entry] of Object.entries((results && results.journeys) || {})) {
    for (const [pick, r] of Object.entries(entry.results || {})) {
      for (const f of r.findings || []) {
        const key = `${pick}\n${f.kind}`;
        if (!rows.has(key)) {
          rows.set(key, {pick, label: r.label || pick, kind: f.kind, by: new Map(),
                         findings: 0, seen: new Map(), texts: new Map(), stale: new Set()});
        }
        const row = rows.get(key);
        row.findings += 1;
        row.seen.set(id, entry.name || id);
        if (r.out_of_date) row.stale.add(id);
        row.by.set(f.severity, (row.by.get(f.severity) || 0) + 1);
        if (!row.texts.has(f.detail)) row.texts.set(f.detail, new Set());
        row.texts.get(f.detail).add(id);
      }
    }
  }
  const rank = severity => SEVERITY_ORDER[severity] ?? 9;
  return [...rows.values()].map(row => {
    const worstFirst = [...row.by.entries()].sort((a, b) => rank(a[0]) - rank(b[0]));
    const usual = worstFirst.reduce((best, each) => (each[1] > best[1] ? each : best));
    return {...row, severity: usual[0], worse: worstFirst[0][0] === usual[0] ? null : worstFirst[0]};
  }).map(row => ({
    pick: row.pick, label: row.label, kind: row.kind, severity: row.severity, worse: row.worse,
    findings: row.findings,
    journeys: [...row.seen.entries()],
    stale: row.stale.size,
    examples: [...row.texts.entries()].map(([text, ids]) => [text, ids.size])
      .sort((a, b) => b[1] - a[1]).slice(0, EXAMPLES),
  })).sort((a, b) => (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9)
    || b.journeys.length - a.journeys.length);
}

// One problem: what it is in plain words, how bad, in how many journeys. Its examples,
// the journeys and which module found it are one click away.
function issueRow(row, ui) {
  const inside = list(row.examples.map(([text, n]) =>
      `${esc(text)}${n > 1 ? ` <b>(${plural(n, "journey")})</b>` : ""}`)) +
    `<h4>Journeys</h4>` + list(row.journeys.map(([id, name]) =>
      `<a href="#journey/${encodeURIComponent(id)}">${esc(name)}</a>`)) +
    `<p class="fine">Found by ${esc((row.labels || [row.label]).join(", "))} (${esc(words(row.kind))})` +
    (row.worse ? ` · ${esc(row.worse[1])} of ${esc(row.findings)} ${esc(SEVERITY_WORDS[row.worse[0]] || row.worse[0])}` : "") + `</p>`;
  return `<li><div class="what"><b>${esc(plainKind(row.kind))}</b> ` +
    `<small class="sev sev-${esc(row.severity)}">${esc(SEVERITY_WORDS[row.severity] || row.severity)}</small>` +
    fold(`issue:${row.pick}:${row.kind}`, "examples", inside, ui) + `</div>` +
    `<div class="many"><b>${esc(row.journeys.length)}</b><small>${row.journeys.length === 1 ? "journey" : "journeys"}</small></div></li>`;
}

// The problems by who they affect: [{who, name, icon, rows}], the group with the most
// serious problems first. A pick whose module is not listed is a group of its own label.
export function issuesByPeople(state) {
  const who = new Map((state.modules || []).map(m => [m.key, m.who]));
  const groups = new Map();
  for (const row of issues(state.results)) {
    const w = who.get(row.pick.split(":")[0]) || row.label;
    if (!groups.has(w)) groups.set(w, {who: w, name: peopleName(w), icon: peopleIcon(w), byText: new Map()});
    // one problem in plain words, however many modules or walks found it (light and dark)
    const g = groups.get(w), text = plainKind(row.kind), same = g.byText.get(text);
    if (!same) { g.byText.set(text, {...row, labels: [row.label]}); continue; }
    const seen = new Map([...same.journeys, ...row.journeys]);
    g.byText.set(text, {...same, journeys: [...seen.entries()], findings: same.findings + row.findings,
      labels: [...new Set([...same.labels, row.label])],
      severity: (SEVERITY_ORDER[row.severity] ?? 9) < (SEVERITY_ORDER[same.severity] ?? 9) ? row.severity : same.severity,
      examples: [...same.examples, ...row.examples].sort((a, b) => b[1] - a[1]).slice(0, EXAMPLES)});
  }
  for (const g of groups.values()) {
    g.rows = [...g.byText.values()].sort((a, b) => (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9)
      || b.journeys.length - a.journeys.length);
    delete g.byText;
  }
  const weight = g => g.rows.filter(r => r.severity === "blocks").length * 100 +
    g.rows.filter(r => r.severity === "serious").length * 10 + g.rows.length;
  return [...groups.values()].sort((a, b) => weight(b) - weight(a));
}

function peoplePanel(g, ui) {
  const main = g.rows.filter(r => r.severity !== "hint"), hints = g.rows.filter(r => r.severity === "hint");
  return `<section class="panel who"><h2><span aria-hidden="true">${g.icon}</span> ${esc(g.name)} ` +
    `<small>${esc(plural(g.rows.length, "kind of problem", "kinds of problem"))}</small></h2>` +
    (main.length ? `<ul class="problems">${main.map(r => issueRow(r, ui)).join("")}</ul>` : "") +
    (hints.length ? fold(`hints:${g.who}`, `${plural(hints.length, "thing")} worth a look`,
                         `<ul class="problems">${hints.map(r => issueRow(r, ui)).join("")}</ul>`, ui) : "") +
    `</section>`;
}

// The walks that stopped short, one row per reason, with the journeys and what stopped each.
// Nothing when none did.
function stopsPanel(state, ui) {
  const groups = stopsByReason(journeysOf(state));
  if (!groups.length) return "";
  const count = groups.reduce((n, g) => n + g.journeys.length, 0);
  const rows = groups.map(g => {
    const inside = list(g.journeys.map(j =>
      `<a href="#journey/${encodeURIComponent(j.id)}">${esc(j.name)}</a>${j.note ? `: ${esc(j.note)}` : ""}`));
    return `<tr><td>${esc(g.label)}</td><td>${plural(g.journeys.length, "journey")}` +
      fold(`stops:${g.reason}`, "which", inside, ui) + `</td></tr>`;
  }).join("");
  return `<section class="panel"><h2>Walks that stopped short</h2>` +
    `<p class="goal"><b>${esc(count)}</b> ${count === 1 ? "walk" : "walks"} did not reach the journey's result.</p>` +
    `<table class="card issues"><thead><tr><th>Why</th><th>Journeys</th></tr></thead><tbody>${rows}</tbody></table></section>`;
}

// What the modules found, grouped by who it affects, and why walks stopped short. The
// rule-by-rule table and the modules are a link away.
export function issuesPage(state, ui) {
  const head = `<div class="pagehead"><h2>Issues</h2></div>`;
  const stops = stopsPanel(state, ui);
  if (!state.results) {
    return head + `<div class="empty">No module has been run yet. After a walk: <code>journey build ${esc(state.app.id)}</code></div>` +
      `<p class="goal"><a class="link" href="#build">Pick modules</a></p>` + stops;
  }
  const groups = issuesByPeople(state);
  const kinds = groups.reduce((n, g) => n + g.rows.length, 0);
  const judged = Object.keys(state.results.journeys).length;
  const stale = Number(state.results.out_of_date) || 0;
  return head + `<p class="goal"><b>${kinds}</b> ${kinds === 1 ? "kind of problem" : "kinds of problem"} in ` +
    `<b>${esc(judged)}</b> ${judged === 1 ? "journey" : "journeys"} judged, by who they affect. ` +
    `<a class="link" href="#scorecard">Rule by rule</a> · <a class="link" href="#build">Modules</a></p>` +
    (groups.length ? groups.map(g => peoplePanel(g, ui)).join("")
      : `<div class="empty">The modules that ran found no problem.</div>`) + stops +
    (stale ? `<p class="fine stale">${esc(plural(stale, "result"))} ${stale === 1 ? "is" : "are"} from an older walk: build again to update ${stale === 1 ? "it" : "them"}.</p>` : "");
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
  // a failing rule may also carry findings only to look at: say how many really fail
  const failing = r.failing ?? r.findings;
  const count = r.status === "fails" && failing < r.findings
    ? `${esc(failing)} fail, ${esc(r.findings - failing)} to look at` : esc(r.findings);
  const found = `${count} in ${esc(plural(r.journeys, "journey"))}`;
  return `<tr class="${r.status === "fails" ? "bad" : ""}"><td>${esc(r.means)}<br><span class="fine">${esc(r.id)} ${esc(r.name)} · level ${esc(r.level)}</span></td>` +
    `<td>${r.status === "fails" ? found : r.status === "to look at" ? `${verdictChip("", r.status)} ${found}` : verdictChip("", r.status)}` +
    (r.examples.length ? fold(`card:examples:${r.id}`, "examples", list(r.examples.map(esc)), ui) : "") +
    // a module that ran on some journeys only says how far it got; else which to run
    (r.status === "not checked" ? `<br><span class="fine">${esc(r.why || `run: ${(r.covered_by || []).join(", ")}`)}</span>` : "") + `</td></tr>`;
}

function ruleTable(rows, second, ui) {
  return `<table class="card"><thead><tr><th>The rule asks that</th><th>${esc(second)}</th></tr></thead><tbody>${rows.map(r => ruleRow(r, ui)).join("")}</tbody></table>`;
}

// The whole app against the WCAG 2.2 rules: the rules a finding breaks first, then the
// ones with something for a person to look at; the rest folded.
export function scorecardPage(state, ui) {
  const results = state.results, card = results && results.scorecard;
  if (!card) {
    return `${BACK}<div class="empty">No module has been run yet. Start with ` +
      `<code>journey build ${esc(state.app.id)}</code> after a walk, or <a href="#build">pick modules</a>.</div>`;
  }
  const of = status => card.rows.filter(r => r.status === status);
  const failing = of("fails"), look = of("to look at"), clear = of("no problem found"), unchecked = of("not checked");
  return BACK + `<div class="pagehead"><h2>Accessibility scorecard: ${esc(state.app.name)}</h2></div>` +
    `<p class="goal"><b>${failing.length}</b> rules with findings · <b>${look.length}</b> to look at · <b>${clear.length}</b> with no problem found · ` +
    `<b>${unchecked.length}</b> not checked</p>` +
    `<section class="panel"><h2>Rules with findings</h2>` +
    (failing.length ? ruleTable(failing, "Findings", ui) : `<p class="fine">None of the rules that were checked has a finding that breaks it.</p>`) +
    (look.length ? `<h2>To look at</h2><p class="fine">Something a person should judge: it does not by itself show the rule is broken.</p>` + ruleTable(look, "Found", ui) : "") +
    (clear.length ? fold("card:clear", `${plural(clear.length, "rule")} with no problem found`, ruleTable(clear, "Result", ui), ui) : "") +
    (unchecked.length ? fold("card:unchecked", `${plural(unchecked.length, "rule")} not checked yet`, ruleTable(unchecked, "Result", ui), ui) : "") +
    `<p class="fine">${esc(card.note)}</p></section>` + byJourney(results);
}
