// What the page shows, worked out from the state the server sends. No DOM in here, so every
// function can be tested with plain data.
import { webAddress } from "./format.js";

// Status is always shown as an icon plus words on a tinted pill, never as colour alone.
export const STATUS = {
  walking:      {icon: "▶", label: "walking now",              tone: "info"},
  completed:    {icon: "✓", label: "completed",                tone: "ok"},
  unverified:   {icon: "?", label: "said done, not confirmed", tone: "warn"},
  partial:      {icon: "◐", label: "not finished",             tone: "warn"},
  blocked:      {icon: "■", label: "stopped at a safety limit", tone: "stop"},
  not_found:    {icon: "✕", label: "not in the app",           tone: "idle"},
  proposed:     {icon: "○", label: "to walk",                  tone: "idle"},
  out_of_scope: {icon: "–", label: "needs sign-in",            tone: "idle"},
};

export const STOPPED = {
  sign_in: "needs sign-in", payment: "costs money", publishing: "would publish",
  guard: "the guard refused", missing_data: "the phone lacks something",
  not_offered: "not offered", out_of_moves: "ran out of moves", interrupted: "interrupted",
  other: "other",
};

// Journeys are grouped by what a reader should do about them, in this order.
export const SECTIONS = [
  {key: "now",    title: "Walking now",       statuses: ["walking"]},
  {key: "look",   title: "Worth a look",      statuses: ["unverified", "partial"]},
  {key: "done",   title: "Completed",         statuses: ["completed"]},
  {key: "stopped", title: "Stopped at a safety limit", statuses: ["blocked"]},
  {key: "todo",   title: "To walk",           statuses: ["proposed"]},
  {key: "absent", title: "Not in the app",    statuses: ["not_found"]},
  {key: "locked", title: "Needs sign-in",     statuses: ["out_of_scope"]},
];

const WALKED = ["completed", "unverified", "partial", "blocked", "not_found"];

export const FILTERS = [
  {key: "all",       label: "All",                 keep: () => true},
  {key: "walked",    label: "Walked",              keep: j => WALKED.includes(j.status)},
  {key: "todo",      label: "To walk",             keep: j => j.status === "proposed"},
  {key: "found",     label: "Found in the app",    keep: j => j.origin === "explorer"},
  {key: "corrected", label: "Changed by the walk", keep: j => !!j.corrected},
  {key: "locked",    label: "Needs sign-in",       keep: j => j.status === "out_of_scope"},
];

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
// that cannot be said (nothing counted yet, or no start time).
export function stepLeftMs(step, now) {
  if (!step || !step.started_at || !step.total || !step.done || step.done >= step.total) return 0;
  const spent = now - new Date(step.started_at).getTime();
  return spent > 0 ? (spent / step.done) * (step.total - step.done) : 0;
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

// The list is narrowed when a filter or a search is on: what it finds is then always shown.
export function narrowed(ui) {
  return ui.filter !== "all" || !!(ui.query || "").trim();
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

export function visible(journeys, filterKey, query) {
  const filter = FILTERS.find(f => f.key === filterKey) || FILTERS[0];
  const words = (query || "").toLowerCase().split(/\s+/).filter(Boolean);
  return journeys.filter(j => filter.keep(j)
    && words.every(w => `${j.name} ${j.goal}`.toLowerCase().includes(w)));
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

// The one line a closed journey shows: what happened if it was walked, else what it is for.
export function summaryLine(journey) {
  const stopped = journey.stopped_by ? (STOPPED[journey.stopped_by] || journey.stopped_by) : "";
  const text = journey.check || journey.outcome || journey.goal || "";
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

// Where a run's time went and, while it is going, roughly how much is left.
export function timing(state, now) {
  const run = state.run;
  if (!run || !run.started_at) return null;
  const start = new Date(run.started_at).getTime();
  const finished = !!run.finished_at;
  const elapsedMs = (finished ? new Date(run.finished_at).getTime() : now) - start;
  const perMoveMs = run.timing ? run.timing.total_s * 1000 : run.moves ? elapsedMs / run.moves : 0;
  const todo = journeysOf(state).filter(j => j.status === "proposed" && !j.needs_account).length;
  const leftMs = isRunning(state) && run.journeys_ended && perMoveMs && todo
    ? todo * (run.moves / run.journeys_ended) * perMoveMs : 0;
  return {elapsedMs, perMoveMs, leftMs, todo, finished, split: run.timing || null};
}

export function shotUrl(state, journey, shot, small, embedded) {
  const run = encodeURIComponent(journey.run_id);
  if (embedded) return `../${run}/${small && shot.thumb ? shot.thumb : shot.file}`;
  const number = (shot.file.match(/(\d+)\.png$/) || [])[1];
  const kind = small ? "thumbs" : "files";
  const walk = state.following ? `walks/${encodeURIComponent(state.following)}/` : "";
  return `/${kind}/${state.app.id}/${state.app.platform}/${walk}runs/${run}/shots/${number}${small ? ".jpg" : ".png"}`;
}

// What the header's freshness note says, and how urgent it is.
export function freshness(state, now, checkedAt, reachable, embedded, staleMs) {
  const changed = Math.max(state.book ? new Date(state.book.updated_at).getTime() : 0,
    state.activity ? new Date(state.activity.updated_at).getTime() || 0 : 0);
  const quiet = changed ? now - changed : 0;
  const running = isRunning(state);
  if (embedded) return {tone: "", dot: "", kind: "report", changed};
  if (!reachable) return {tone: "down", dot: "down", kind: "down", changed, since: now - checkedAt};
  if (!running) return {tone: "", dot: "", kind: "idle", changed};
  const stale = quiet > staleMs;
  return {tone: stale ? "stale" : "", dot: stale ? "stale" : "live", kind: "live", changed,
          since: now - checkedAt, quiet: stale ? quiet : 0};
}
