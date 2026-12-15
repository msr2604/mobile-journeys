// What the page shows, worked out from the state the server sends. No DOM in here, so every
// function can be tested with plain data.
import { webAddress } from "./format.js";

// Status is always shown as an icon plus words on a tinted pill, never as colour alone.
export const STATUS = {
  walking:      {icon: "▶", label: "walking now",              tone: "info"},
  completed:    {icon: "✓", label: "finished",                 tone: "ok"},
  unverified:   {icon: "?", label: "maybe finished: not checked", tone: "warn"},
  partial:      {icon: "◐", label: "got part way",             tone: "warn"},
  blocked:      {icon: "■", label: "stopped for safety",       tone: "stop"},
  not_found:    {icon: "✕", label: "not in the app",           tone: "idle"},
  proposed:     {icon: "○", label: "not tried yet",            tone: "idle"},
  out_of_scope: {icon: "–", label: "needs an account",         tone: "idle"},
};

// Why a walk stopped short: one of a fixed set (journey.book.Stopped), in words.
export const STOPPED = {
  sign_in: "needs an account", payment: "costs money", publishing: "would publish",
  guard: "the safety check said no", left_app: "another app took over",
  missing_data: "the phone was missing something", precondition: "something it needs was not set up",
  not_offered: "not offered", stuck: "got stuck", out_of_moves: "ran out of moves",
  app_error: "the app showed an error", interrupted: "interrupted", other: "other",
};

// The walks that stopped short, grouped by why: [{reason, label, journeys: [{id, name,
// note}]}], the most common reason first. "other" is a group like any other, so how often
// nothing in the fixed set fitted is counted.
export function stopsByReason(journeys) {
  const groups = new Map();
  for (const j of journeys || []) {
    if (!j.stopped_by || j.status === "removed") continue;
    if (!groups.has(j.stopped_by)) groups.set(j.stopped_by, []);
    groups.get(j.stopped_by).push({id: j.id, name: j.name, note: j.stop_note || j.outcome || ""});
  }
  return [...groups.entries()]
    .map(([reason, items]) => ({reason, label: STOPPED[reason] || reason, journeys: items}))
    .sort((a, b) => b.journeys.length - a.journeys.length || a.label.localeCompare(b.label));
}

// Journeys are grouped by what a reader should do about them, in this order.
export const SECTIONS = [
  {key: "now",    title: "Walking now",       statuses: ["walking"]},
  {key: "look",   title: "Got part way",      statuses: ["unverified", "partial"]},
  {key: "done",   title: "Finished",          statuses: ["completed"]},
  {key: "stopped", title: "Stopped for safety", statuses: ["blocked"]},
  {key: "todo",   title: "Not tried yet",     statuses: ["proposed"]},
  {key: "absent", title: "Not in the app",    statuses: ["not_found"]},
  {key: "locked", title: "Need an account",   statuses: ["out_of_scope"]},
];

const WALKED = ["completed", "unverified", "partial", "blocked", "not_found"];

export function journeysOf(state) {
  return state && state.book ? state.book.journeys.filter(j => j.status !== "removed") : [];
}

// Something is running when the command's own record says so (state.activity).
export function isRunning(state) {
  return !!(state && state.activity && state.activity.state === "running");
}

// The step the command is on (or stopped on), with its place among the steps.
export function stepNow(activity) {
  const steps = (activity && activity.steps) || [];
  const at = steps.findIndex(s => s.status === "now");
  return at < 0 ? null : {...steps[at], number: at + 1, of: steps.length};
}

// Roughly how long the step in hand still needs, from how fast it went so far; 0 when
// that cannot be said (nothing counted yet, or no start time). A walk that goes on from an
// earlier one starts with many done: only what ended in this step (`ended_here`) counts.
export function stepLeftMs(step, now) {
  if (!step || !step.started_at || !step.total || !step.done || step.done >= step.total) return 0;
  const here = typeof step.ended_here === "number" ? step.ended_here : step.done;
  const spent = now - new Date(step.started_at).getTime();
  return spent > 0 && here > 0 ? (spent / here) * (step.total - step.done) : 0;
}

// The card is shown while a command runs, and for an hour after it was last heard from.
const NOW_SHOWN_MS = 3600000;
export function showsNow(activity, now) {
  if (!activity) return false;
  if (activity.state === "running") return true;
  const last = new Date(activity.ended_at || activity.updated_at).getTime();
  return !isNaN(last) && now - last < NOW_SHOWN_MS;
}

// What a walk is, in a sentence: by its folder name ("large-text"), any language walk
// ("language-fr") under "language". "" when nobody said.
export function walkAbout(state, walk) {
  const about = (state && state.walks_about) || {};
  const name = String(walk || "").replace(/^walk:/, "");
  return about[name] || (/^language[-=]/.test(name) ? about.language : "") || "";
}

// The list is narrowed while a search is on: what it finds is then always shown.
export function narrowed(ui) {
  return !!(ui.query || "").trim();
}

// What a run is called: a run of the whole list, or the walk made for modules it is of.
export function walkLabel(walk) {
  const name = String(walk || "");
  if (!name) return "Full run";
  if (name === "capture") return "Second pass";
  const words = name.replace(/^language[-=]/, "language ").replace(/-/g, " ");
  return words[0].toUpperCase() + words.slice(1) + " walk";
}

// The row of the history that is on the page, or null.
export function shownRun(state) {
  return ((state && state.history) || []).find(r => r.id === state.showing) || null;
}

// How a run stands: being made now, finished, or left unfinished.
export function runState(row) {
  if (row.live) return {icon: "▶", label: "running", tone: "info"};
  return row.finished_at ? {icon: "✓", label: "finished", tone: "ok"}
                         : {icon: "■", label: "did not finish", tone: "idle"};
}

// How long a run took, in ms; 0 when it cannot be said.
export function runLength(row, now) {
  const start = new Date(row.started_at).getTime();
  const end = row.finished_at ? new Date(row.finished_at).getTime() : row.live ? now : NaN;
  return isNaN(start) || isNaN(end) ? 0 : Math.max(0, end - start);
}

// What is on the phone now: the journey being walked and its latest screenshot's place
// in that journey's strip (-1: none yet). Null when no journey is being walked.
export function onPhone(state) {
  const journey = journeysOf(state).find(j => j.status === "walking");
  return journey ? {journey, index: (journey.shots || []).length - 1} : null;
}

export function counts(journeys) {
  const of = status => journeys.filter(j => j.status === status).length;
  const locked = of("out_of_scope");
  return {
    total: journeys.length, inScope: journeys.length - locked, locked,
    walked: journeys.filter(j => WALKED.includes(j.status)).length,
    completed: of("completed"), unverified: of("unverified"),
    look: of("unverified") + of("partial"), stopped: of("blocked"),
    absent: of("not_found"), todo: of("proposed"), walking: of("walking"),
    found: journeys.filter(j => j.origin === "explorer").length,
  };
}

export function visible(journeys, query) {
  const words = (query || "").toLowerCase().split(/\s+/).filter(Boolean);
  return journeys.filter(j => words.every(w => `${j.name} ${j.goal}`.toLowerCase().includes(w)));
}

// Sections that have journeys, each sorted most important first. When an earlier run is
// shown, journeys it did not walk go last within their section.
export function grouped(journeys) {
  return SECTIONS.map(section => ({
    ...section,
    items: journeys.filter(j => section.statuses.includes(j.status))
      .sort((a, b) => (a.in_run === false) - (b.in_run === false) || b.importance - a.importance),
  })).filter(section => section.items.length);
}

// What happened to a journey, in a sentence: the second look's words if there are any,
// else the walk's own, with what stopped it in front.
export function summaryLine(journey) {
  const stopped = journey.stopped_by ? (STOPPED[journey.stopped_by] || journey.stopped_by) : "";
  const text = journey.check || journey.stop_note || journey.outcome || "";
  return stopped && text ? `${stopped}: ${text}` : stopped || text;
}

// How well research backed a journey: quotes found on the cited pages, and whether any of
// those pages is the maker's own. Null when nothing was checked.
export function evidence(journey, firstParty) {
  const cited = (journey.evidence || []).filter(e => webAddress(e.source));
  if (!cited.some(e => e.checked)) return null;
  const found = cited.filter(e => e.checked === "found");
  const own = found.some(e => {
    const name = webAddress(e.source).hostname;
    return (firstParty || []).some(site => name === site || name.endsWith("." + site));
  });
  const why = found.length < 2 ? "thin evidence" : own ? "" : "none from the maker";
  return {cited: cited.length, found: found.length, weak: !!why, why};
}

// Where a run's time went and, while it is going, roughly how much is left. A run that
// never finished and is not being made now has no length to give: `elapsedMs` is 0 and
// `going` false (a run that crashed days ago has not been "running for 92 hours").
export function timing(state, now) {
  const run = state.run;
  if (!run || !run.started_at) return null;
  const start = new Date(run.started_at).getTime();
  const finished = !!run.finished_at;
  const row = shownRun(state);
  // with no list of runs to go by (an older saved report), a run in a running state counts
  const going = !finished && (row ? !!row.live : isRunning(state));
  const elapsedMs = finished ? new Date(run.finished_at).getTime() - start : going ? now - start : 0;
  const perMoveMs = run.timing ? run.timing.total_s * 1000 : run.moves ? elapsedMs / run.moves : 0;
  const todo = journeysOf(state).filter(j => j.status === "proposed" && !j.needs_account).length;
  const leftMs = isRunning(state) && run.journeys_ended && perMoveMs && todo
    ? todo * (run.moves / run.journeys_ended) * perMoveMs : 0;
  return {elapsedMs, perMoveMs, leftMs, todo, finished, going, split: run.timing || null};
}

// The ways a screenshot's screen was kept besides its own: ["dark", "large-text"].
export function looksOf(shot) {
  return Object.keys((shot && shot.variants) || {});
}

// `look`: one of the other ways the screen was kept ("dark"); "" for the walk's own.
export function shotUrl(state, journey, shot, small, embedded, look) {
  const run = encodeURIComponent(journey.run_id);
  const other = look && shot.variants ? shot.variants[look] : "";
  if (embedded) return `../${run}/${other || (small && shot.thumb ? shot.thumb : shot.file)}`;
  const number = ((other || shot.file).match(/(\d+(?:\.[a-z][\w-]*)?)\.png$/) || [])[1];
  const kind = small ? "thumbs" : "files";
  const walk = state.following ? `walks/${encodeURIComponent(state.following)}/` : "";
  return `/${kind}/${state.app.id}/${state.app.platform}/${walk}runs/${run}/shots/${number}${small ? ".jpg" : ".png"}`;
}

// What the header's freshness note says, and how urgent it is. `goodAt`: when the last
// picture that loaded came; a check after it that failed makes what is shown "old".
export function freshness(state, now, checkedAt, reachable, embedded, staleMs, goodAt = 0) {
  const changed = Math.max(state.book ? new Date(state.book.updated_at).getTime() : 0,
    state.activity ? new Date(state.activity.updated_at).getTime() || 0 : 0);
  const quiet = changed ? now - changed : 0;
  const running = isRunning(state);
  if (embedded) return {tone: "", dot: "", kind: "report", changed};
  if (!reachable) return {tone: "down", dot: "down", kind: "down", changed, since: now - checkedAt};
  if (goodAt && checkedAt > goodAt) return {tone: "stale", dot: "stale", kind: "old", changed, since: now - goodAt};
  if (!running) return {tone: "", dot: "", kind: "idle", changed};
  const stale = quiet > staleMs;
  return {tone: stale ? "stale" : "", dot: stale ? "stale" : "live", kind: "live", changed,
          since: now - checkedAt, quiet: stale ? quiet : 0};
}

// What the page knows after one check of the server. A check that fails never takes the
// picture away: the last one that loaded stays, and the failure is said beside it.
//   load:    {state, goodAt, checkedAt, error, down, newer}, or null before the first check
//   outcome: {state} a new picture · {unchanged: true} the same as before ·
//            {failed: "the server's words", status} it answered with an error ·
//            {down: "why"} it could not be reached. `newer` (any outcome): journey's code
//            on disk is newer than the server's, so the server should be restarted.
export function afterCheck(load, outcome, now) {
  const was = load || {state: null, goodAt: 0, checkedAt: 0, error: "", down: false, newer: false};
  if (outcome.down !== undefined) return {...was, error: String(outcome.down || "no answer"), down: true};
  const newer = outcome.state ? !!(outcome.state.code && outcome.state.code.newer)
                              : outcome.newer ?? was.newer;
  if (outcome.state) return {state: outcome.state, goodAt: now, checkedAt: now, error: "", down: false, newer};
  if (outcome.unchanged) return {...was, goodAt: now, checkedAt: now, error: "", down: false, newer};
  return {...was, checkedAt: now, down: false, newer,
          error: String(outcome.failed || "").trim() || `The dashboard server answered ${outcome.status || "with an error"}.`};
}
