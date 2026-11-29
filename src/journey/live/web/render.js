// HTML for each part of the page, as strings built from the state. Pure: no DOM, no clock
// except the `now` passed in. Everything that came from a model or a web page goes through
// `esc`, so a journey name can never become markup.
import { esc, pct, span, localTime, webAddress, plural } from "./format.js";
import { STATUS, STOPPED, FILTERS, counts, visible, grouped, summaryLine, evidence, timing, shotUrl, journeysOf, narrowed } from "./model.js";

const FEED_SHOWN = 8;        // changes shown at once; the earlier ones are one click away
const CHECK_MARK = {found: "quote found", not_found: "quote not on the page",
                    unreachable: "page could not be read"};

export function statusPill(status) {
  const s = STATUS[status] || {icon: "·", label: status, tone: "idle"};
  return `<span class="status tone-${s.tone}"><span aria-hidden="true">${s.icon}</span>${esc(s.label)}</span>`;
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
    `<div class="legend">${BAR.filter(([k]) => c[k]).map(([k, words]) => `<span><i class="key ${k}" aria-hidden="true"></i><b>${c[k]}</b> ${words}</span>`).join("")}</div>` +
    aside([[c.locked, "need sign-in, not counted"], [c.found, "found in the app"]]);
}

// The counts under the bar that say what is left out of it; a zero is not worth a line.
function aside(pairs) {
  const shown = pairs.filter(([n]) => n).map(([n, words]) => `<span><b>${n}</b> ${words}</span>`);
  return shown.length ? `<div class="legend aside">${shown.join("")}</div>` : "";
}

// What the run's model calls cost: the total and the cost of one move. Older runs
// recorded only tokens. The tokens and the price basis are in "more numbers".
export function costRow(run) {
  const sp = run && run.spent;
  if (!sp) return "";
  if (sp.cost_usd === null || sp.cost_usd === undefined) return `<small>not recorded for this run</small>`;
  const per = sp.costed_moves ? `$${(sp.cost_usd / sp.costed_moves).toFixed(3)} per move` : "";
  const part = sp.costed_moves < run.moves ? ` · from ${sp.costed_moves} of ${run.moves} moves` : "";
  return `<b>$${sp.cost_usd.toFixed(2)}</b> <small>${per}${part}</small>`;
}

// The numbers most people do not need at a glance: where a move's time goes, the tokens.
export function moreNumbers(state, now) {
  const out = [], run = state.run, t = run ? timing(state, now) : null, sp = run && run.spent;
  if (t && t.split) out.push(`Each move: look ${t.split.look_s} s · model ${t.split.model_s} s · act ${t.split.act_s} s`);
  if (sp) out.push(`Model: ${millions(sp.tokens_in)} tokens in · ${millions(sp.tokens_out)} out` +
    (sp.cost_usd === null || sp.cost_usd === undefined ? "" : " · cost at API list prices"));
  const est = state.estimate;
  if (est) out.push(`Research: ${est.once} journeys were found by one search only`);
  return out;
}

function millions(n) {
  return n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n);
}

// The supporting numbers, as a quiet list beside the headline: one short line each. What
// only some readers want sits behind "more numbers". `open`: the folds that are open.
export function metrics(state, now, open) {
  const rows = [];
  const src = state.source, cov = state.coverage, run = state.run, est = state.estimate;
  if (src) {
    const see = cov ? ` <button type="button" class="link" data-open="coverage">see which</button>` : "";
    rows.push(["Screens covered", cov ? `<b>${pct(cov.screen_share)}</b> <small>${cov.screens_reached} of ${src.screens_in_scope} in scope</small>${see}` : `<small>not walked yet · ${src.screens_in_scope} in scope</small>`]);
    rows.push(["Paths covered", cov ? `<b>${pct(cov.path_share)}</b> <small>${cov.paths_covered} of ${src.paths_in_scope} in scope</small>` : `<small>not walked yet · ${src.paths_in_scope} in scope</small>`]);
  } else {
    rows.push(["Coverage", `<small>source not analysed: run <code>journey analyze</code></small>`]);
  }
  if (est) rows.push(["Journeys found", `<b>${est.found} of about ${Math.round(est.estimated)}</b> <small>estimated</small>`]);
  if (run) {
    rows.push(["Moves", `<b>${esc(run.moves)}</b> <small>${esc(run.refused)} refused by the guard` +
      (run.missed ? ` · ${esc(run.missed)} did not work` : "") + `</small>`]);
    const t = timing(state, now);
    if (t) {
      const bits = [];
      if (t.perMoveMs) bits.push(`${Math.round(t.perMoveMs / 1000)} s per move`);
      if (t.leftMs) bits.push(`about ${span(t.leftMs)} left`);
      rows.push([t.finished ? "Run time" : "Running for", `<b id="elapsed">${span(t.elapsedMs)}</b> <small>${bits.join(" · ")}</small>`]);
    }
    const cost = costRow(run);
    if (cost) rows.push(["Model cost", cost]);
  }
  const results = state.results, card = results && results.scorecard;
  if (card) {
    const judged = Object.keys(results.journeys).length;
    rows.push(["Modules", `<b>${esc(judged)}</b> <small>${plural(judged, "journey").replace(/^\d+ /, "")} judged · ` +
      `${esc(card.counts.fails)} accessibility rules with findings</small> ` +
      `<a class="link" href="#build">modules</a> <a class="link" href="#scorecard">scorecard</a>`]);
  } else if (state.book && (state.modules || []).length) {
    rows.push(["Modules", `<small>none run yet</small> <a class="link" href="#build">pick modules</a>`]);
  }
  const lessons = state.lessons;
  if (state.book && lessons && lessons.to_review) {
    rows.push(["Lessons", `<b>${esc(lessons.to_review)}</b> <small>suggested changes to journey itself</small>` +
      `<details data-key="lessons"${open && open.has("lessons") ? " open" : ""}><summary>show them</summary><ul>${lessonItems(lessons).join("")}</ul></details>`]);
  }
  const more = moreNumbers(state, now);
  if (more.length) {
    rows.push(["", `<details data-key="more"${open && open.has("more") ? " open" : ""}><summary>more numbers</summary>` +
      `<ul>${more.map(line => `<li>${esc(line)}</li>`).join("")}</ul></details>`]);
  }
  return rows.map(([name, value]) => `<dt>${esc(name)}</dt><dd>${value}</dd>`).join("");
}

// The filters that would show something (and the one in use). With no journeys, none.
export function filterBar(journeys, active) {
  if (!journeys.length) return "";
  return FILTERS.map(f => {
    const n = journeys.filter(f.keep).length;
    if (!n && f.key !== "all" && f.key !== active) return "";
    return `<button type="button" class="filter" data-filter="${f.key}" aria-pressed="${f.key === active}">${esc(f.label)} ${n}</button>`;
  }).join("");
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
    `<button type="button" class="shot" data-journey="${esc(j.id)}" data-index="${i}" aria-label="Screenshot ${s.seq}: ${esc(s.screen)}">` +
    `<img loading="lazy" src="${esc(shotUrl(state, j, s, true, embedded))}" alt="">` +
    `<div class="cap"><b>${s.seq}. ${esc(s.screen)}</b><br>${esc(s.action)}</div></button>`).join("");
}

// Each lesson waiting for a decision: how sure, how many apps raised it, and why it should
// hold beyond the app that showed it. A lesson from one app only is marked as such.
function lessonItems(lessons) {
  if (!lessons.items) return (lessons.titles || []).map(t => `<li>${esc(t)}</li>`);
  return lessons.items.map(x =>
    `<li>${esc(x.title)} <small>(${esc(x.confidence)} confidence · ${esc(x.reach)})` +
    (x.beyond ? `<br>Beyond this app: ${esc(x.beyond)}` : "") + `</small></li>`);
}

// One journey. Closed, it is a single line; open, it shows the outcome and the screenshots.
// Everything else (steps, sources, what the modules found) is on the journey's own page.
export function journeyRow(state, j, open, embedded) {
  const shots = (j.shots || []).length;
  const absent = state.run && !state.run.is_latest && j.in_run === false;
  const head = `<button type="button" data-toggle="${esc(j.id)}" aria-expanded="${open}">` +
    statusPill(j.status) +
    `<span class="name">${esc(j.name)}</span>` +
    `<span class="side">${absent ? "not walked in this run" : shots ? plural(shots, "screen") : ""}` +
    `<span class="weight" title="importance ${Number(j.importance).toFixed(2)}"><i style="width:${pct(j.importance)}"></i></span>` +
    `<span class="caret" aria-hidden="true">›</span></span>` +
    `<span class="line">${esc(summaryLine(j))}</span></button>`;
  if (!open) return `<article class="journey ${esc(j.status)}${absent ? " absent" : ""}" data-id="${esc(j.id)}">${head}</article>`;
  const pictures = shotStrip(state, j, embedded);
  const checked = state.results && state.results.journeys[j.id];
  const body = `<div class="body"><p class="goal">${esc(j.goal)}</p>` +
    `<div class="chips"><span class="chip">${j.origin === "explorer" ? "found in the app" : "from research"}</span>` +
    (j.corrected ? `<span class="chip tone-info">changed by the walk</span>` : "") +
    (j.stopped_by ? `<span class="chip">stopped: ${esc(STOPPED[j.stopped_by] || j.stopped_by)}</span>` : "") +
    evidenceChips(state, j) + `</div>` +
    (j.outcome ? `<p>${esc(j.outcome)}</p>` : "") +
    (j.check ? `<p><b>Second look:</b> ${esc(j.check)}</p>` : "") +
    (pictures ? `<div class="strip">${pictures}</div>` : "") +
    `<p class="more"><a href="#journey/${encodeURIComponent(j.id)}">Full details` +
    (checked ? ` and what the modules found` : `, steps and modules`) + ` →</a></p></div>`;
  return `<article class="journey open ${esc(j.status)}${absent ? " absent" : ""}" data-id="${esc(j.id)}">${head}${body}</article>`;
}

// The whole list: grouped by what to do about each journey, after filter and search.
// ui = {filter, query, open: Set of journey ids, closed: Set of section keys}
export function journeyList(state, ui, embedded) {
  const all = journeysOf(state);
  if (!all.length) return `<div class="empty">No journeys yet.</div>`;
  const shown = visible(all, ui.filter, ui.query);
  if (!shown.length) return `<div class="empty">No journey matches.</div>`;
  // a filter or a search shows what it found: nothing stays folded away under a section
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
    `(${pct(c.screen_share)}) · ${esc(c.paths_covered)} of ${esc(c.paths_in_scope)} paths taken (${pct(c.path_share)})</p>` +
    `<div class="cols">` +
    list("Screens reached", c.reached, "none yet") +
    list("Screens not reached", c.missed, "every in-scope screen was reached") +
    list("Paths taken", c.covered_paths, "none yet") +
    list("Reached, but out of scope", c.out_of_scope_reached, "none") +
    list("Reached, not in the source map", c.unknown_reached, "none") + `</div>`;
}

export function runOptions(state) {
  const runs = state.runs || [], picked = state.run ? state.run.run_id : "";
  // the walks made for modules: the one going on is "now" (followed unless something else
  // is picked); the finished ones can be picked by name. The real runs come after them.
  const walks = (state.walks || []).map(w => {
    const name = esc(w.walk.replace(/-/g, " "));
    const when = w.updated_at ? new Date(w.updated_at).toLocaleString([], {month: "short",
      day: "numeric", hour: "2-digit", minute: "2-digit"}) : "";
    return w.live
      ? `<option value=""${state.following === w.walk ? " selected" : ""}>Now: the ${name} walk for modules</option>`
      : `<option value="walk:${esc(w.walk)}"${state.following === w.walk ? " selected" : ""}>Walk for modules: ${name}${when ? ` · ${esc(when)}` : ""}</option>`;
  }).join("");
  const live = (state.walks || []).some(w => w.live);
  return walks + runs.map((r, i) => {
    const when = r.started_at ? new Date(r.started_at).toLocaleString([], {month: "short",
      day: "numeric", hour: "2-digit", minute: "2-digit"}) : r.run_id;
    // the newest run is picked as "the latest", not by name: the page then moves on to
    // a newer run by itself when one starts
    return `<option value="${i === 0 && !live ? "" : esc(r.run_id)}"${r.run_id === picked && !state.following ? " selected" : ""}>` +
      `${i === 0 ? "Latest run" : "Run"} · ${esc(when)} · ${esc(r.moves)} moves</option>`;
  }).join("") || `<option value="">no runs yet</option>`;
}

// The stage the app is in, in plain words. While something runs, what it is doing right
// now is shown; once it is done, why it stopped is kept as a tooltip and not spelled out.
const PHASE = {"": "Idle", "idle": "Idle", "research": "Researching", "research done": "Research finished",
               "explore": "Walking the app", "explore done": "Walk finished"};
export function phaseWords(book, walk) {
  if (walk) {        // a walk made for modules is going on: that is what the app is doing
    const name = walk.walk.replace(/-/g, " ");
    return {label: `Walking for modules (${name})`,
            detail: `${walk.ended} of ${walk.total} done` + (walk.journey ? ` · now: ${walk.journey}` : ""),
            why: ""};
  }
  if (!book) return {label: "No journeys yet", detail: "", why: ""};
  const phase = book.phase || "", done = phase.endsWith("done"), detail = book.phase_detail || "";
  return {label: PHASE[phase] || phase, detail: done ? "" : detail, why: done ? detail : ""};
}

// What a screen reader is told about the page's state: one short sentence, which changes
// only when the state does (the visible note counts seconds and must not be read out).
export function freshnessAnnouncement(f) {
  if (f.kind === "down") return "The dashboard server is not reachable.";
  if (f.kind === "live") return f.quiet ? "A stage is running, but nothing has changed for a while." : "A stage is running.";
  return f.kind === "idle" ? "Nothing is running." : "";
}

export function freshnessText(f) {
  const at = f.changed ? ` · last change ${localTime(new Date(f.changed).toISOString())}` : "";
  if (f.kind === "report") return "report" + at;
  if (f.kind === "down") return `dashboard server not reachable (last answer ${span(f.since)} ago)`;
  if (f.kind === "idle") return "nothing running" + at;
  return `live · checked ${span(f.since)} ago` + at + (f.quiet ? ` · no change for ${span(f.quiet)}` : "");
}
