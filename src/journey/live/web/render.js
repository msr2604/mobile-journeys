// HTML for each part of the page, as strings built from the state. Pure: no DOM, no clock
// except the `now` passed in. Everything that came from a model or a web page goes through
// `esc`, so a journey name can never become markup.
//
// The page has three views. "Now": what is running, and the run it is making (or the
// latest one). "Runs": every run so far; one click opens any of them. "Issues": what the
// modules found (pages.js). Each shows the short answer; the rest is one click away.
import { esc, pct, span, localTime, clockTime, dayTime, webAddress, plural } from "./format.js";
import { STATUS, STOPPED, counts, visible, grouped, evidence, timing, shotUrl, journeysOf, narrowed, stepNow, stepLeftMs, showsNow, walkAbout, walkLabel, shownRun, runState, runLength, onPhone, isRunning } from "./model.js";

const FEED_SHOWN = 8;        // changes shown at once; the earlier ones are one click away
const PHONE_MOVES = 4;       // the agent's last moves shown beside the phone's screen
// a read of the phone's screen slower than this (median, seconds) is worth a word: on a
// quiet computer it takes about 1 s (journey.lessons.signals says the same)
const SLOW_READ_S = 3;
const CHECK_MARK = {found: "quote found", not_found: "quote not on the page",
                    unreachable: "page could not be read",
                    blocked: "not opened: a source-code host"};

export function statusPill(status) {
  const s = STATUS[status] || {icon: "·", label: status, tone: "idle"};
  return `<span class="status tone-${s.tone}"><span aria-hidden="true">${s.icon}</span>${esc(s.label)}</span>`;
}

// Where a heading already says the status: the icon alone. The words are still there for
// a screen reader and on hover, so the status is never colour alone.
export function statusBadge(s) {
  return `<span class="badge tone-${s.tone}" title="${esc(s.label)}"><span aria-hidden="true">${s.icon}</span>` +
    `<span class="sr">${esc(s.label)}</span></span>`;
}

// The views, as links: which one is showing, and how much is in the other two.
// n = {runs, issues, embedded}. A saved report holds one run, so it has no list of runs.
export function tabs(at, n) {
  const tab = (key, href, label, count) =>
    `<a href="${href}"${at === key ? ` aria-current="page"` : ""}>${label}` +
    (count ? ` <span class="count">${esc(count)}</span>` : "") + `</a>`;
  return tab("now", "#", n.embedded ? "Report" : "Now") +
    (n.embedded ? "" : tab("runs", "#runs", "Runs", n.runs)) +
    tab("issues", "#issues", "Issues", n.issues) +
    (n.notes || []).map(note => tab("note:" + note.name, `#note/${encodeURIComponent(note.name)}`, esc(note.title))).join("");
}

// The bar's parts in order, each with the words its key uses. "todo" is the bar's empty rest.
const BAR = [["completed", "completed"], ["look", "worth a look"], ["stopped", "stopped at a safety limit"],
             ["absent", "not in the app"], ["todo", "to walk"]];

// The headline: how far the walk is, in one number, with the split underneath.
export function headline(state) {
  const js = journeysOf(state);
  if (!state.book) {
    return `<div class="n">No journeys yet</div><div class="l">Start by listing what people do in ${esc(state.app.name)}:</div>` +
      `<div class="l"><code>journey research ${esc(state.app.id)}</code></div>`;
  }
  const c = counts(js);
  const share = n => (c.inScope ? (100 * n / c.inScope).toFixed(1) : 0);
  return `<div class="n">${c.walked} <small>of ${c.inScope} journeys walked</small></div>` +
    `<div class="bar" role="img" aria-label="${BAR.map(([k, words]) => `${c[k]} ${words}`).join(", ")}">` +
    BAR.filter(([k]) => k !== "todo").map(([k]) => `<i class="${k}" style="width:${share(c[k])}%"></i>`).join("") + `</div>` +
    `<div class="legend">${BAR.filter(([k]) => c[k]).map(([k, words]) => `<span><i class="key ${k}" aria-hidden="true"></i><b>${c[k]}</b> ${words}</span>`).join("")}</div>`;
}

// The line above the numbers: which run they are of, and how it stands. `picked`: the run
// was opened from the list of runs (so the way back is offered).
export function runHead(state, picked) {
  const row = shownRun(state);
  if (!row) return "";
  const st = runState(row);
  const what = !picked && !row.walk && !row.live ? "Latest full run" : walkLabel(row.walk);
  const about = walkAbout(state, row.walk);
  return (picked ? `<a class="link" href="#runs">← All runs</a>` : "") +
    `<b>${esc(what)}</b><span>${esc(dayTime(row.started_at) || row.run_id)}</span>` +
    `<span class="status tone-${st.tone}"><span aria-hidden="true">${st.icon}</span>${st.label}</span>` +
    (about ? `<small class="about">${esc(about)}</small>` : "");
}

// " · across 2 walks" when coverage is of more than one walk of the app, all together.
function across(cov) {
  return cov && cov.walks > 1 ? ` · across ${esc(cov.walks)} walks` : "";
}

function tile(label, value, sub) {
  return `<div class="tile"><small>${label}</small><b>${value}</b>${sub ? `<span>${sub}</span>` : ""}</div>`;
}

// Coverage is a share of the screens counted in the app's source. An app with no source
// listed has nothing to measure against: that is said, never shown as 0% or left out.
const NO_SOURCE = "unavailable (no source code for this app, so there is no list of screens to measure against)";
const noSource = (state) => !!state.app && state.app.has_source === false;

// The few numbers most people want, one tile each. The rest is in `moreNumbers`.
export function tiles(state, now) {
  const out = [], cov = state.coverage, src = state.source, run = state.run;
  if (cov && src) {
    out.push(tile("Screens covered", pct(cov.screen_share),
      `<button type="button" class="link" data-open="coverage">${esc(cov.screens_reached)} of ${esc(src.screens_in_scope)}</button>${across(cov)}`));
  } else if (state.book && noSource(state)) {
    out.push(tile("Screens covered", "unavailable", "no source code for this app"));
  }
  const t = run ? timing(state, now) : null;
  if (t && (t.finished || t.going)) out.push(tile(t.finished ? "Time" : "Running for", `<span id="elapsed">${span(t.elapsedMs)}</span>`, ""));
  else if (t) out.push(tile("Time", "not known", "it did not finish"));
  const cost = run && run.spent ? run.spent.cost_usd : null;
  if (cost !== null && cost !== undefined) out.push(tile("Model cost", `$${cost.toFixed(2)}`, ""));
  // what the modules found is about the app's whole list, not about one walk made for them
  const card = !state.following && state.results && state.results.scorecard;
  if (card) {
    const look = card.counts["to look at"] || 0;
    out.push(tile("Rules with issues", esc(card.counts.fails),
      `<a class="link" href="#issues">see them</a>${look ? ` · ${esc(look)} more to look at` : ""}`));
  }
  return out.join("");
}

function millions(n) {
  return n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n);
}

// Everything else there is to count, one plain line each: for whoever wants it.
export function moreNumbers(state, now) {
  const out = [], run = state.run, src = state.source, cov = state.coverage, est = state.estimate;
  const c = counts(journeysOf(state));
  if (src && cov) out.push(`Paths covered: ${pct(cov.path_share)} (${cov.paths_covered} of ${src.paths_in_scope} in scope)${across(cov)}`);
  else if (src) out.push(`Coverage: not walked yet (${src.screens_in_scope} screens and ${src.paths_in_scope} paths in scope)`);
  else if (state.book && noSource(state)) out.push(`Coverage: ${NO_SOURCE}`);
  else if (state.book) out.push("Coverage: the source is not analysed (journey analyze)");
  if (run) {
    out.push(`Moves: ${run.moves} · ${run.refused} refused by the guard` + (run.missed ? ` · ${run.missed} did not work` : ""));
    const t = timing(state, now), sp = run.spent;
    if (t && t.perMoveMs) {
      out.push(`Each move: ${Math.round(t.perMoveMs / 1000)} s` +
        (t.split ? ` (look ${t.split.look_s} s · model ${t.split.model_s} s · act ${t.split.act_s} s)` : "") +
        (sp && sp.cost_usd && sp.costed_moves ? ` · $${(sp.cost_usd / sp.costed_moves).toFixed(3)}` : ""));
    }
    const r = run.screen_reads;
    if (r && r.reads) {
      out.push(`Reading the screen: ${r.median_s.toFixed(1)} s a read (slowest 1 in 10: ${r.p90_s.toFixed(1)} s, ${plural(r.reads, "read")})` +
        (r.median_s > SLOW_READ_S ? " · slow: something else may be keeping this computer busy" : ""));
    }
    const ex = run.extra || {}, back = ex.restores;
    if (back && back.count && back.kind === "clear") {
      out.push(`Each journey starts from the app's data cleared: ${plural(back.count, "time")}, ${(back.seconds / back.count).toFixed(1)} s each · settings outside onboarding are not restored`);
    } else if (back && back.count) {
      out.push(`Each journey starts from the snapshot: loaded ${plural(back.count, "time")} again, ${(back.seconds / back.count).toFixed(1)} s each`);
    } else if (ex.not_fresh) {
      out.push(`No reset: settings may carry between journeys`);
    }
    if (sp) {
      out.push(`Model: ${millions(sp.tokens_in)} tokens in · ${millions(sp.tokens_out)} out` +
        (sp.cost_usd === null || sp.cost_usd === undefined ? " · cost not recorded for this run"
          : " · cost at API list prices" + (sp.costed_moves < run.moves ? `, from ${sp.costed_moves} of ${run.moves} moves` : "")));
    }
  }
  if (est) out.push(`Journeys found: ${est.found} of about ${Math.round(est.estimated)} (estimated) · ${est.once} found by one search only`);
  if (c.locked) out.push(`Not counted: ${c.locked} need sign-in`);
  if (c.found) out.push(`Found in the app, not by research: ${c.found}`);
  if (src) {
    out.push(`Source: ${src.screens} screens and ${src.paths} paths in the code. Out of scope: ${src.screens_sign_in} need sign-in` +
      (src.screens_safety ? `, ${src.screens_safety} open only past a safety limit` : "") +
      (src.screens_unseen ? `, ${src.screens_unseen} cannot be told apart on the phone` : ""));
  }
  return out;
}

// Each lesson waiting for a decision: how sure, how many apps raised it, and why it should
// hold beyond the app that showed it.
function lessonItems(lessons) {
  if (!lessons.items) return (lessons.titles || []).map(t => `<li>${esc(t)}</li>`);
  return lessons.items.map(x =>
    `<li>${esc(x.title)} <small>(${esc(x.confidence)} confidence · ${esc(x.reach)})` +
    (x.beyond ? `<br>Beyond this app: ${esc(x.beyond)}` : "") + `</small></li>`);
}

// The fold under the tiles. `open`: the folds a person has opened.
export function numbersFold(state, now, open) {
  const lines = moreNumbers(state, now), lessons = state.lessons;
  const waiting = state.book && lessons && lessons.to_review
    ? `<p>${esc(plural(lessons.to_review, "suggested change"))} to journey itself:</p><ul>${lessonItems(lessons).join("")}</ul>` : "";
  if (!lines.length && !waiting) return "";
  return `<details data-key="more"${open && open.has("more") ? " open" : ""}><summary>More numbers</summary>` +
    `<ul>${lines.map(line => `<li>${esc(line)}</li>`).join("")}</ul>${waiting}</details>`;
}

export function evidenceChips(state, j) {
  const seen = (j.seen_by || []).length;
  let html = seen ? `<span class="chip">found by ${plural(seen, "search", "searches")}</span>` : "";
  const e = evidence(j, state.app.first_party);
  if (e) html += `<span class="chip tone-${e.weak ? "warn" : "ok"}">${e.found} of ${plural(e.cited, "source")} confirmed${e.why ? " · " + e.why : ""}</span>`;
  return html;
}

export function sourceLinks(j) {
  return (j.evidence || []).map(e => {
    const url = webAddress(e.source);
    if (!url) return "";
    return `<div><a href="${esc(url.href)}" target="_blank" rel="noopener noreferrer">${esc(url.hostname)}</a>` +
      (e.checked ? ` · ${esc(CHECK_MARK[e.checked] || e.checked)}` : "") +
      (e.page_date ? ` · ${esc(e.page_date)}` : "") + (e.platform ? ` · ${esc(e.platform)}` : "") +
      (e.quote ? `<br><q>${esc(e.quote)}</q>` : "") + `</div>`;
  }).join("");
}

export function shotStrip(state, j, embedded) {
  return (j.shots || []).map((s, i) =>
    `<button type="button" class="shot" data-journey="${esc(j.id)}" data-index="${i}" aria-label="Screenshot ${esc(s.seq)}: ${esc(s.screen)}">` +
    `<img loading="lazy" src="${esc(shotUrl(state, j, s, true, embedded))}" alt="">` +
    `<div class="cap"><b>${esc(s.seq)}. ${esc(s.screen)}</b><br>${esc(s.action)}</div></button>`).join("");
}

// One journey. Closed, it is a name and a mark; open, it shows what happened and the
// screenshots. Everything else (steps, sources, what the modules found) is on its own page.
const ROW_NOTE = {unverified: "not confirmed", partial: "not finished"};
export function journeyRow(state, j, open, embedded) {
  const shots = (j.shots || []).length;
  const absent = state.run && !state.run.is_latest && j.in_run === false;
  const note = absent ? "not walked in this run"
    : [ROW_NOTE[j.status], shots ? plural(shots, "screen") : ""].filter(Boolean).join(" · ");
  const head = `<button type="button" data-toggle="${esc(j.id)}" aria-expanded="${open}">` +
    statusBadge(STATUS[j.status] || {icon: "·", label: j.status, tone: "idle"}) +
    `<span class="name">${esc(j.name)}</span>` +
    `<span class="side">${note}<span class="caret" aria-hidden="true">›</span></span></button>`;
  if (!open) return `<article class="journey ${esc(j.status)}${absent ? " absent" : ""}" data-id="${esc(j.id)}">${head}</article>`;
  const pictures = shotStrip(state, j, embedded);
  const checked = state.results && state.results.journeys[j.id];
  const body = `<div class="body"><p class="goal">${esc(j.goal)}</p>` +
    (j.stopped_by ? `<div class="chips"><span class="chip">stopped: ${esc(STOPPED[j.stopped_by] || j.stopped_by)}</span></div>` : "") +
    (j.outcome ? `<p>${esc(j.outcome)}</p>` : "") +
    (j.stop_note && j.stop_note !== j.outcome ? `<p><b>What stopped it:</b> ${esc(j.stop_note)}</p>` : "") +
    (j.check ? `<p><b>Second look:</b> ${esc(j.check)}</p>` : "") +
    (pictures ? `<div class="strip">${pictures}</div>` : "") +
    `<p class="more"><a href="#journey/${encodeURIComponent(j.id)}">Full details` +
    (checked ? ` and what the modules found` : "") + ` →</a></p></div>`;
  return `<article class="journey open ${esc(j.status)}${absent ? " absent" : ""}" data-id="${esc(j.id)}">${head}${body}</article>`;
}

// The whole list: grouped by what to do about each journey, after the search.
// ui = {query, open: Set of journey ids, closed: Set of section keys}
export function journeyList(state, ui, embedded) {
  const all = journeysOf(state);
  if (!all.length) return `<div class="empty">No journeys yet.</div>`;
  const shown = visible(all, ui.query);
  if (!shown.length) return `<div class="empty">No journey matches.</div>`;
  // a search shows what it found: nothing stays folded away under a section
  const found = narrowed(ui);
  return grouped(shown).map(section => {
    const closed = !found && ui.closed.has(section.key);
    const rows = closed ? "" : section.items.map(j =>
      journeyRow(state, j, ui.open.has(j.id) || j.status === "walking", embedded)).join("");
    const title = `${esc(section.title)} <span class="count">${section.items.length}</span>`;
    return `<h2 class="group">` + (found ? title
      : `<button type="button" data-section="${section.key}" aria-expanded="${!closed}">${title}</button>`) +
      `</h2>${rows}`;
  }).join("");
}

// While a journey is being walked: the phone's latest screen (a click opens it full size)
// and the agent's last few moves on that journey, newest first.
export function phonePanel(state, embedded) {
  const at = onPhone(state);
  if (!isRunning(state) || !at) return "";
  const j = at.journey, s = at.index >= 0 ? j.shots[at.index] : null;
  const moves = ((state.moves && state.moves.items) || []).filter(m => m.journey === j.name)
    .slice(-PHONE_MOVES).reverse();
  const picture = s
    ? `<button type="button" class="shot" data-journey="${esc(j.id)}" data-index="${at.index}" aria-label="Latest screenshot: ${esc(s.screen)}">` +
      `<img src="${esc(shotUrl(state, j, s, false, embedded))}" alt=""></button>` : "";
  const rows = moves.map(m => `<li>${m.replayed ? `<span class="tag">replayed</span> ` : ""}${esc(m.action)}` +
    (m.outcome ? ` <small>→ ${esc(m.outcome)}</small>` : "") + `</li>`).join("");
  return picture + `<div class="doing"><h2>On the phone</h2><b>${esc(j.name)}</b>` +
    (s ? `<small>${esc(s.screen)}</small>` : "") + (rows ? `<ol class="last">${rows}</ol>` : "") + `</div>`;
}

// Every run so far, newest first: what it was, when, how much it did, how it stands.
function runRow(state, r, now) {
  const took = runLength(r, now), about = walkAbout(state, r.walk);
  const bits = [plural(r.journeys, "journey"), plural(r.moves, "move"), took ? span(took) : "",
                r.cost_usd === null || r.cost_usd === undefined ? "" : `$${Number(r.cost_usd).toFixed(2)}`];
  return `<a class="runrow" href="#run/${encodeURIComponent(r.id)}"${about ? ` title="${esc(about)}"` : ""}>` +
    statusBadge(runState(r)) + `<b>${esc(walkLabel(r.walk))}</b>` +
    `<span class="when">${esc(dayTime(r.started_at) || r.run_id)}</span>` +
    `<span class="side">${esc(bits.filter(Boolean).join(" · "))}<span class="caret" aria-hidden="true">›</span></span></a>`;
}

export function runsPage(state, now) {
  const rows = state.history || [];
  return `<div class="pagehead"><h2>Runs</h2></div>` + (rows.length
    ? `<p class="goal">Newest first. Open one to see its journeys and screenshots.</p>` +
      `<div class="runs">${rows.map(r => runRow(state, r, now)).join("")}</div>`
    : `<div class="empty">No runs yet.</div>`);
}

export function feed(state, everyEvent, openGroups) {
  const time = at => `<time title="${esc(at)}">${esc(localTime(at))}</time>`;
  let html;
  if (everyEvent) {
    html = (state.events || []).slice().reverse().map(e =>
      `<div class="ev">${time(e.at)}<span class="k">${esc(e.kind)}</span> ${esc(e.summary)} · ${esc(e.actor)}</div>`).join("");
  } else {
    const rows = (state.feed || []).slice().reverse().map(row => {
      const key = `feed:${row.since || row.at}`;       // the same row while it grows
      const items = (row.items || []).length
        ? `<details data-key="${esc(key)}"${openGroups.has(key) ? " open" : ""}><summary>show them</summary>` +
          `<ul>${row.items.map(i => `<li>${esc(i)}</li>`).join("")}</ul></details>` : "";
      return `<div class="ev">${time(row.at)}<span class="k">${esc(row.title)}</span>` +
        (row.detail ? `<div class="why">${esc(row.detail)}</div>` : "") + items + `</div>`;
    });
    const earlier = rows.slice(FEED_SHOWN);
    html = rows.slice(0, FEED_SHOWN).join("") + (earlier.length
      ? `<details class="earlier" data-key="earlier"${openGroups.has("earlier") ? " open" : ""}>` +
        `<summary>${earlier.length} earlier changes</summary>${earlier.join("")}</details>` : "");
  }
  return html || `<div class="empty">Nothing yet.</div>`;
}

// The agent's latest moves, newest first: what it did, what came of it, on which screen.
// Its reasoning for a move is one click away. A run of moves for one journey is headed by
// the journey's name once.
export function moveLog(state, openGroups) {
  const moves = state.moves;
  if (!moves || !(moves.items || []).length) return `<div class="empty">No moves yet.</div>`;
  const time = at => `<time title="${esc(at)}">${esc(localTime(at))}</time>`;
  let last = null;
  const rows = moves.items.slice().reverse().map(m => {
    const head = m.journey !== last ? `<div class="movehead">${esc(m.journey || "")}</div>` : "";
    last = m.journey;
    const key = `move:${moves.of}:${m.seq}`;
    const why = m.thinking ? `<details data-key="${esc(key)}"${openGroups && openGroups.has(key) ? " open" : ""}>` +
      `<summary>why</summary><div class="why">${esc(m.thinking)}</div></details>` : "";
    return head + `<div class="ev move">${time(m.at)}<span class="k">#${esc(m.seq)}</span>` +
      (m.replayed ? `<span class="tag">replayed</span>` : "") +
      `<span class="what">${esc(m.action)}${m.outcome ? ` → ${esc(m.outcome)}` : ""}</span>` +
      (m.screen ? `<span class="where">on ${esc(m.screen)}</span>` : "") + why + `</div>`;
  });
  return `<p class="note">${esc(plural(moves.count, "move"))} in ${esc(moves.of)}; the latest ${moves.items.length}, newest first.</p>` + rows.join("");
}

export function coverageSheet(c) {
  const list = (title, items, empty) => `<div><h2>${esc(title)} (${items.length})</h2>` +
    (items.length ? `<ul>${items.map(i => `<li>${esc(i)}</li>`).join("")}</ul>`
                  : `<p class="note">${esc(empty)}</p>`) + `</div>`;
  return `<p class="note">${esc(c.screens_reached)} of ${esc(c.screens_in_scope)} in-scope screens reached ` +
    `(${pct(c.screen_share)}) · ${esc(c.paths_covered)} of ${esc(c.paths_in_scope)} paths taken (${pct(c.path_share)})${across(c)}</p>` +
    `<div class="cols">` +
    list("Screens reached", c.reached, "none yet") +
    list("Reached, seen by their own words (Compose)", c.reached_by_text || [], "none") +
    list("Screens not reached", c.missed, "every in-scope screen was reached") +
    list("Paths taken", c.covered_paths, "none yet") +
    list("Reached, but out of scope", c.out_of_scope_reached, "none") +
    list("Reached, not in the source map", c.unknown_reached, "none") + `</div>`;
}

// ---- what is running now ---------------------------------------------------------------------
const STEP_MARK = {done: ["✓", "done"], now: ["▶", "now"], todo: ["○", "to come"]};
const ENDED = {
  done: {tone: "ok", icon: "✓", words: "finished"},
  paused: {tone: "warn", icon: "⏸", words: "paused at the plan's limit"},
  failed: {tone: "stop", icon: "✕", words: "failed"},
  stopped: {tone: "idle", icon: "■", words: "stopped by a person"},
  died: {tone: "stop", icon: "✕", words: "stopped unexpectedly"},
};
const AGAIN = {paused: "Run the same command again later to go on.",
               died: "Run the same command again to go on.",
               failed: "Run the same command again to go on."};
const IDLE = `<div class="nowhead"><span class="status"><span aria-hidden="true">■</span>idle</span>` +
  `<span class="when">Nothing is running.</span></div>`;

function stepCount(s) {
  if (s.status === "todo") return "";
  if (s.total) return `${s.done} of ${s.total}`;
  return s.done ? `${s.done} so far` : "";
}

// The card at the top of "Now". While a command runs: its name, its steps (done, now, to
// come), how far the step in hand is and what it is on. When it is over: how it ended and,
// if it did not finish, where it stopped and what to do. With nothing to say: "idle".
export function nowCard(state, now) {
  const a = state.activity;
  if (!showsNow(a, now)) return IDLE;
  const step = stepNow(a);
  if (a.state !== "running") {
    const end = ENDED[a.state] || ENDED.done;
    const last = a.ended_at || a.updated_at;
    const took = a.started_at && last ? ` · took ${span(new Date(last) - new Date(a.started_at))}` : "";
    const where = step && a.state !== "done" ? ` during ${esc(step.label)}` + (stepCount(step) ? ` (${stepCount(step)})` : "") : "";
    return `<div class="nowhead"><span class="status tone-${end.tone}"><span aria-hidden="true">${end.icon}</span>${end.words}</span>` +
      `<b>${esc(a.title)}</b><span class="when">${where ? where.trim() + " · " : ""}${esc(clockTime(last))}${took}</span></div>` +
      (a.outcome && a.state !== "done" ? `<p class="nowline">${esc(a.outcome)}</p>` : "") +
      (AGAIN[a.state] ? `<p class="nowline">${AGAIN[a.state]}</p>` : "");
  }
  const so_far = a.started_at ? `${span(now - new Date(a.started_at).getTime())} so far` : "";
  const steps = (a.steps || []).map(s => {
    const [mark, words] = STEP_MARK[s.status] || STEP_MARK.todo;
    const about = walkAbout(state, s.key.startsWith("walk:") ? s.key : "");
    return `<li class="s-${esc(s.status)}"${s.status === "now" ? ` aria-current="step"` : ""}${about ? ` title="${esc(about)}"` : ""}>` +
      `<span class="mark" aria-hidden="true">${mark}</span><span class="sr">${words}: </span>${esc(s.label)}` +
      (stepCount(s) ? ` <small>${stepCount(s)}</small>` : "") + `</li>`;
  }).join("");
  const bar = step && step.total
    ? `<div class="bar" role="progressbar" aria-label="${esc(step.label)}" aria-valuemin="0" aria-valuemax="${step.total}" aria-valuenow="${step.done}">` +
      `<i style="width:${(100 * step.done / step.total).toFixed(1)}%"></i></div>` : "";
  const left = stepLeftMs(step, now);
  const line = [step && step.item ? `Now: ${esc(step.item)}` : "",
                left ? `about ${span(left)} left in this step` : ""].filter(Boolean).join(" · ");
  return `<div class="nowhead"><span class="status tone-info"><span aria-hidden="true">▶</span>running</span>` +
    `<b>${esc(a.title)}</b><span class="when">${so_far}</span></div>` +
    `<ol class="steps">${steps}</ol>${bar}` +
    (line ? `<p class="nowline">${line}</p>` : "") +
    (a.stop_requested ? `<p class="nowline"><b>Stop requested:</b> it ends after its current step.</p>` : "");
}

// The line at the top of the page when something is wrong; "" when nothing is. It names
// what failed in the server's own words and says the picture below is the last that
// loaded, so a failed check never reads as "nothing is running". No clock in it: it is an
// alert, read out each time its words change.
export const RESTART = "journey was updated on disk since this dashboard started: restart it (Ctrl-C in its terminal, then journey serve again).";
export function problemText(load) {
  if (!load) return "";
  const restart = load.newer && !(load.error || "").includes(RESTART) ? RESTART : "";
  if (!load.error) return restart;
  const what = load.down ? `The dashboard server could not be reached (${load.error}).`
                         : `The latest picture could not be loaded: ${load.error}`;
  const shown = load.state ? "Showing the last picture that loaded, which may be out of date."
                           : "Nothing has loaded yet.";
  return [what, shown, restart, "Still checking."].filter(Boolean).join(" ");
}

// What a screen reader is told about the page's state: one short sentence, which changes
// only when the state does (the visible note counts seconds and must not be read out).
export function freshnessAnnouncement(f) {
  if (f.kind === "down") return "The dashboard server is not reachable.";
  if (f.kind === "old") return "The latest picture could not be loaded; an older one is shown.";
  if (f.kind === "live") return f.quiet ? "A stage is running, but nothing has changed for a while." : "A stage is running.";
  return f.kind === "idle" ? "Nothing is running." : "";
}

// The note beside the dot: a word while all is well, a few when it is not.
export function freshnessText(f) {
  if (f.kind === "report") return "saved report";
  if (f.kind === "down") return `server not reachable for ${span(f.since)}`;
  if (f.kind === "old") return `showing a picture from ${span(f.since)} ago`;
  if (f.kind === "idle") return "";
  return f.quiet ? `no change for ${span(f.quiet)}` : "live";
}
