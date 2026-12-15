// The answer first: the top of the "Now" view, in plain words. Who has trouble with the
// app, the few problems that matter most, and how the journeys went. Pure, like render.js:
// HTML strings from the state, everything through `esc`. Like pages.js it knows no module:
// the groups of people come from each module's own `who`.
import { esc, plural } from "./format.js";
import { plainKind, peopleIcon, peopleName } from "./plain.js";
import { counts, journeysOf } from "./model.js";
import { issues } from "./pages.js";

const TOP_PROBLEMS = 5;
const RED_SHARE = 0.3;       // a group has a hard time when this share of journeys has problems
const HOW = [
  ["🔎", "Find", "what people do in the app"],
  ["🤖", "Walk", "each one on a phone"],
  ["👂", "Walk again", "by ear, with big text, in dark mode"],
  ["📋", "List", "what's hard, and for whom"],
];

const DEVICE = {ios: "iPhone", android: "Android"};

// The groups of people the modules are for, each with how the journeys went for them.
// A journey counts once per group, by the worst any of the group's modules said about it.
// [{who, icon, keys, fails, check, fine, untested, judged}], only groups with results.
export function peopleGroups(state) {
  const results = (state.results && state.results.journeys) || {};
  const groups = new Map();
  for (const m of state.modules || []) {
    if (!groups.has(m.who)) groups.set(m.who, {who: m.who, name: peopleName(m.who), icon: peopleIcon(m.who), keys: []});
    groups.get(m.who).keys.push(m.key);
  }
  const RANK = {"fails": 0, "check": 1, "to look at": 1, "no problem found": 2, "passes": 2, "not checked": 3};
  const out = [];
  for (const g of groups.values()) {
    const tally = {fails: 0, check: 0, fine: 0, untested: 0};
    for (const entry of Object.values(results)) {
      let worst = 9;
      for (const [pick, r] of Object.entries(entry.results || {}))
        if (g.keys.includes(pick.split(":")[0])) worst = Math.min(worst, RANK[r.verdict] ?? 3);
      if (worst === 9) continue;
      tally[["fails", "check", "fine", "untested"][worst]] += 1;
    }
    const judged = tally.fails + tally.check + tally.fine;
    if (judged + tally.untested) out.push({...g, ...tally, judged});
  }
  return out;
}

// How hard a group has it, as a light and words: never colour alone.
export function groupLight(g) {
  if (!g.judged) return {icon: "⚪", words: "not tested yet", tone: "idle"};
  if (g.fails >= g.judged * RED_SHARE) return {icon: "🔴", words: "hard to use", tone: "stop"};
  if (g.fails || g.check >= g.judged * RED_SHARE) return {icon: "🟡", words: "some trouble", tone: "warn"};
  return {icon: "🟢", words: "works well", tone: "ok"};
}

// The problems that matter most: the same plain problem found by several modules (a light
// and a dark walk) is one. Things only "worth a look" are left out. The worst first, then
// the most widespread. [{text, icon, severity, journeys, example, where}]
export function topProblems(state, howMany = TOP_PROBLEMS) {
  const who = new Map((state.modules || []).map(m => [m.key, m.who]));
  const merged = new Map();
  for (const row of issues(state.results)) {
    if (row.severity === "hint") continue;
    const text = plainKind(row.kind);
    if (!merged.has(text)) {
      merged.set(text, {text, icon: peopleIcon(who.get(row.pick.split(":")[0])), severity: row.severity,
                        ids: new Map(), example: (row.examples[0] || [""])[0]});
    }
    const p = merged.get(text);
    for (const [id, name] of row.journeys) p.ids.set(id, name);
    if (row.severity === "blocks") p.severity = "blocks";
    else if (row.severity === "serious" && p.severity !== "blocks") p.severity = "serious";
  }
  const RANK = {blocks: 0, serious: 1, minor: 2};
  return [...merged.values()]
    .map(p => ({...p, journeys: p.ids.size, first: [...p.ids.values()][0] || ""}))
    .sort((a, b) => (RANK[a.severity] ?? 3) - (RANK[b.severity] ?? 3) || b.journeys - a.journeys)
    .slice(0, howMany);
}

// The one sentence at the top: what was tried, how much worked, who has the hardest time.
export function heroLine(state, groups) {
  const c = counts(journeysOf(state));
  if (!state.book || !c.walked) return `Nothing has been tried in ${esc(state.app.name)} yet.`;
  // the two groups with the largest share of journeys with problems; the rest as a count
  const hard = groups.filter(g => groupLight(g).tone === "stop")
    .sort((a, b) => b.fails / b.judged - a.fails / a.judged).map(g => g.name.toLowerCase());
  const named = hard.length > 2 ? `${hard.slice(0, 2).join(", ")} and ${plural(hard.length - 2, "other group")}`
    : hard.join(" and ");
  return `We tried <b>${esc(c.walked)}</b> things people do in ${esc(state.app.name)}. ` +
    `<b>${esc(c.completed)}</b> worked all the way through.` +
    (named ? ` Hardest for <b>${esc(named)}</b>.` : "");
}

function peopleBar(g) {
  const parts = [["stop", g.fails], ["warn", g.check], ["ok", g.fine], ["idle", g.untested]];
  const all = parts.reduce((n, [, v]) => n + v, 0) || 1;
  const label = `${g.fine} fine, ${g.check} worth a look, ${g.fails} with problems` +
    (g.untested ? `, ${g.untested} not tested` : "");
  return `<div class="sbar" role="img" aria-label="${esc(label)}">` +
    parts.filter(([, v]) => v).map(([tone, v]) => `<i class="tone-${tone}" style="width:${(100 * v / all).toFixed(1)}%"></i>`).join("") +
    `</div><small>${esc(label)}</small>`;
}

function personCard(g) {
  const light = groupLight(g);
  return `<div class="person"><div class="face" aria-hidden="true">${g.icon}</div>` +
    `<b>${esc(g.name)}</b>` +
    `<div class="light"><span aria-hidden="true">${light.icon}</span> ${esc(light.words)}</div>` + peopleBar(g) + `</div>`;
}

const SEVERITY = {blocks: "🚫 stops people", serious: "⚠️ serious", minor: "minor"};

function problemRow(p) {
  return `<li><span class="face" aria-hidden="true">${p.icon}</span>` +
    `<div class="what"><b>${esc(p.text)}</b> <small class="sev sev-${esc(p.severity)}">${esc(SEVERITY[p.severity] || p.severity)}</small>` +
    (p.example ? `<small class="eg">For example: ${esc(p.example)}${p.first ? ` (in “${esc(p.first)}”)` : ""}</small>` : "") +
    `</div><div class="many"><b>${esc(p.journeys)}</b><small>${p.journeys === 1 ? "journey" : "journeys"}</small></div></li>`;
}

function journeyCounts(state) {
  const c = counts(journeysOf(state));
  const tiles = [["✅", c.completed, "finished"], ["🟡", c.look, "got part way"],
                 ["🛑", c.stopped, "stopped for safety"], ["🔒", c.locked, "need an account"],
                 ["⏳", c.todo, "still to try"]].filter(([, n]) => n);
  return `<div class="jcounts">${tiles.map(([icon, n, words]) =>
    `<div><span aria-hidden="true">${icon}</span> <b>${esc(n)}</b> ${esc(words)}</div>`).join("")}</div>`;
}

// The whole top of the page. "" when there is nothing to say yet.
export function summaryTop(state) {
  if (!state || !state.app) return "";
  const groups = peopleGroups(state), top = topProblems(state);
  const device = DEVICE[state.app.platform] || state.app.platform || "";
  const how = `<ol class="how" aria-label="How it works">${HOW.map(([icon, verb, rest]) =>
    `<li><span aria-hidden="true">${icon}</span> <b>${esc(verb)}</b> ${esc(rest)}</li>`).join("")}</ol>`;
  const people = groups.length
    ? `<h2>Who has trouble?</h2><div class="people">${groups.map(personCard).join("")}</div>` : "";
  const problems = top.length
    ? `<h2>The ${top.length === 1 ? "biggest problem" : `${top.length} biggest problems`}</h2>` +
      `<ul class="problems">${top.map(problemRow).join("")}</ul>` +
      `<p class="seeall"><a class="link" href="#issues">See every problem →</a></p>` : "";
  const walked = journeysOf(state).length
    ? `<h2>The journeys <small>${esc(journeysOf(state).length)} found</small></h2>${journeyCounts(state)}` : "";
  return `<h1 class="apptitle">${esc(state.app.name)}${device ? ` <small>on ${esc(device)}</small>` : ""}</h1>` +
    `<p class="heroline">${heroLine(state, groups)}</p>` + how + people + problems + walked;
}
