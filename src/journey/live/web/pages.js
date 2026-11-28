// The two full pages: one journey with everything known about it, and the accessibility
// scorecard. Pure, like render.js: HTML strings from the state, everything through `esc`.
import { esc } from "./format.js";
import { STOPPED, journeysOf } from "./model.js";
import { statusPill, shotStrip, sourceLinks, evidenceChips } from "./render.js";

// The accessibility checks, in the order they are shown, with how to run each.
export const CHECKS = [
  {key: "reader", label: "Screen reader, replayed", how: "journey access APP --only reader",
   about: "Each step of the walk, judged by ear: only what a screen reader says."},
  {key: "blind", label: "Walked by ear", how: "journey access-walk APP blind",
   about: "The agent walked it again with no picture, only what a screen reader says."},
  {key: "keys", label: "Keyboard and switch", how: "journey access APP --only keys",
   about: "Does every control it needs say it can take focus, with no gesture a key cannot make?"},
  {key: "colours", label: "Colour and contrast", how: "journey access APP --only colours",
   about: "Measured text contrast, and each screen as people with other colour vision see it."},
  {key: "dark", label: "Dark mode", how: "journey access-walk APP dark",
   about: "Walked again with the phone in dark mode, then colour and contrast reviewed."},
  {key: "high_contrast", label: "High-contrast text", how: "journey access-walk APP high-contrast",
   about: "Walked again with high-contrast text on, then colour and contrast reviewed."},
  {key: "large_text", label: "Largest text", how: "journey access-walk APP large-text",
   about: "Walked again with text at 200%: is anything cut off, overlapping or out of reach?"},
  {key: "motion", label: "Motion and time", how: "journey access-walk APP motion",
   about: "Does a screen move by itself, or show messages that vanish?"},
  {key: "words", label: "Plain words", how: "journey access APP --only words",
   about: "Are the app's own words plain enough to follow?"},
];
const VERDICT_TONE = {"can be done": "ok", "passes": "ok", "no problem found": "ok",
                      "hard": "warn", "check": "warn", "said done, not confirmed": "warn",
                      "blocked": "stop", "fails": "stop"};

export function verdictChip(label, verdict) {
  const text = label ? `${label}: ${verdict}` : verdict;
  return `<span class="chip tone-${VERDICT_TONE[verdict] || "idle"}">${esc(text)}</span>`;
}

function findingList(items) {
  return items.length ? `<ul class="access">${items.map(i => `<li>${i}</li>`).join("")}</ul>` : "";
}

function screenFindings(screens) {
  return findingList((screens || []).filter(s => s.verdict !== "passes").map(s =>
    `<b>${esc(s.screen || "a screen")}: ${esc(s.verdict)}</b>` + (s.summary ? ` · ${esc(s.summary)}` : "") +
    (s.contrast_failures || []).map(c => `<br>contrast ${esc(c.ratio)} to 1 (needs ${esc(c.needed)}): “${esc(c.text)}”`).join("") +
    (s.problems || []).map(p => `<br>${esc(p.detail)}`).join("") +
    (s.seen || []).map(f => `<br>${esc(f.severity)}: ${esc(f.where)}: ${esc(f.what)}`).join("")));
}

// What one check found, as a block of the journey page.
function checkDetail(key, found) {
  if (key === "reader") {
    const seen = new Set(), also = [];
    for (const s of found.steps || []) for (const f of s.findings || []) {
      const id = `${s.screen}|${f.kind}|${f.index}`;
      if (!seen.has(id)) { seen.add(id); also.push(`<b>${esc(f.severity)}</b> on ${esc(s.screen || "a screen")}: ${esc(f.detail)}`); }
    }
    return findingList((found.steps || []).filter(s => !["found", "skipped"].includes(s.outcome)).map(s =>
      `<b>step ${esc(s.number)}, ${esc(s.outcome)}</b>${s.screen ? ` on ${esc(s.screen)}` : ""}: ` +
      (s.wanted ? `needed “${esc(s.wanted)}”` : "") + (s.picked ? `, chose “${esc(s.picked)}”` : "") +
      (s.why ? ` · ${esc(s.why)}` : ""))) +
      (also.length ? `<details><summary>${also.length} problems on the screens along the way</summary>${findingList(also)}</details>` : "");
  }
  if (key === "keys") {
    return findingList((found.steps || []).filter(s => !["ok", "skipped"].includes(s.outcome)).map(s =>
      `<b>step ${esc(s.number)}, ${esc(s.outcome)}</b>${s.screen ? ` on ${esc(s.screen)}` : ""}: ${esc(s.why)}`));
  }
  if (key === "words") {
    const r = found.reading;
    return (r ? `<p class="fine">Reading level of its sentences: about school grade ${esc(r.grade)} (${esc(r.words_per_sentence)} words a sentence).</p>` : "") +
      findingList((found.seen || []).map(s =>
        `<b>${esc(s.severity)}</b>${s.screen ? ` on ${esc(s.screen)}` : ""}: “${esc(s.words)}” · ${esc(s.why)}` +
        (s.plainer ? `<br>plainer: “${esc(s.plainer)}”` : "")));
  }
  if (key === "motion") {
    return findingList((found.findings || []).map(f =>
      `<b>${esc(f.kind === "moves" ? "moves by itself" : "message vanishes")}</b>${f.screen ? ` on ${esc(f.screen)}` : ""}: ${esc(f.detail)}`));
  }
  if (key === "blind") {
    return `<p class="fine">${esc(found.moves)} moves` + (found.stopped_by ? ` · stopped: ${esc(STOPPED[found.stopped_by] || found.stopped_by)}` : "") + `</p>`;
  }
  return (found.walk ? `<p class="fine">The walk under this setting: ${esc(found.walk)} in ${esc(found.moves)} moves.</p>` : "") +
    screenFindings(found.screens);
}

// One journey, in full: the walk, then every accessibility check.
export function journeyPage(state, journeyId, embedded) {
  const j = journeysOf(state).find(x => x.id === journeyId);
  const back = `<p class="back"><a href="#">← All journeys</a></p>`;
  if (!j) return `${back}<div class="empty">This journey is not on the list (any more).</div>`;
  const entry = (state.access && state.access.journeys[journeyId]) || {};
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
  const app = esc(state.app.id);
  const checks = CHECKS.map(c => {
    const found = entry[c.key];
    const how = `${c.how.replace("APP", app)} --journey ${esc(j.id)}`;
    if (!found) {
      return `<div class="check idle"><h3>${esc(c.label)}</h3><p class="fine">${esc(c.about)}</p>` +
        `<p class="fine">Not run yet: <code>${how}</code></p></div>`;
    }
    return `<div class="check"><h3>${esc(c.label)} ${verdictChip("", found.verdict)}</h3>` +
      `<p class="fine">${esc(c.about)}</p>` + (found.summary ? `<p>${esc(found.summary)}</p>` : "") +
      checkDetail(c.key, found) + `</div>`;
  }).join("");
  return back + `<div class="pagehead">${statusPill(j.status)}<h2>${esc(j.name)}</h2></div>` +
    `<p class="goal">${esc(j.goal)}</p>` + walk +
    `<section class="panel"><h2>Accessibility <a class="link" href="#scorecard">scorecard for the whole app →</a></h2>${checks}</section>`;
}

// The whole app against the WCAG 2.2 rules, then every journey against every check.
export function scorecardPage(state) {
  const back = `<p class="back"><a href="#">← All journeys</a></p>`;
  const access = state.access, card = access && access.scorecard;
  if (!card) {
    return `${back}<div class="empty">No accessibility check has been run yet. Start with ` +
      `<code>journey access ${esc(state.app.id)}</code> after a walk.</div>`;
  }
  const c = card.counts;
  const rows = card.rows.map(r =>
    `<tr class="${r.status === "fails" ? "bad" : ""}"><td><b>${esc(r.id)}</b> ${esc(r.name)}<br><span class="fine">${esc(r.means)}</span></td>` +
    `<td>${esc(r.level)}</td><td>${verdictChip("", r.status)}</td>` +
    `<td>${r.findings ? `${esc(r.findings)} in ${esc(r.journeys)} journeys` : ""}` +
    (r.examples.length ? `<details><summary>examples</summary>${findingList(r.examples.map(esc))}</details>` : "") + `</td></tr>`).join("");
  const run = CHECKS.filter(k => card.checks_run.includes(k.key));
  const journeys = Object.entries(access.journeys).map(([id, entry]) =>
    `<tr><td><a href="#journey/${encodeURIComponent(id)}">${esc(entry.name || id)}</a></td>` +
    run.map(k => `<td>${entry[k.key] ? verdictChip("", entry[k.key].verdict) : ""}</td>`).join("") + `</tr>`).join("");
  return back + `<div class="pagehead"><h2>Accessibility scorecard: ${esc(state.app.name)}</h2></div>` +
    `<p class="goal"><b>${c.fails}</b> rules with evidence against them · <b>${c["no problem found"]}</b> with no problem found · ` +
    `<b>${c["not checked"]}</b> not checked. ${esc(card.note)}</p>` +
    `<section class="panel"><h2>Against the WCAG 2.2 rules</h2><table class="card"><thead><tr><th>Rule</th><th>Level</th><th>Result</th><th>Evidence</th></tr></thead><tbody>${rows}</tbody></table></section>` +
    `<section class="panel"><h2>Journey by journey</h2><div class="wide"><table class="card"><thead><tr><th>Journey</th>${run.map(k => `<th>${esc(k.label)}</th>`).join("")}</tr></thead><tbody>${journeys}</tbody></table></div></section>`;
}
