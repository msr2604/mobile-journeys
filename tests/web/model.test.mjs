import assert from "node:assert/strict";
import { test } from "node:test";
import { STOPPED, counts, evidence, freshness, grouped, isRunning, journeysOf, looksOf, onPhone, runLength, runState, showsNow, shotUrl, shownRun, stepLeftMs, stepNow, stopsByReason, summaryLine, timing, visible, walkLabel } from "../../src/journey/live/web/model.js";
import { journey, state } from "./fixtures.mjs";

const list = [
  journey("search", "completed", {importance: 0.9}),
  journey("save", "unverified", {importance: 0.8, check: "a dialog is still open"}),
  journey("edit", "blocked", {stopped_by: "publishing", outcome: "the Publish button"}),
  journey("game", "not_found"),
  journey("tabs", "proposed", {importance: 0.4}),
  journey("theme", "proposed", {importance: 0.6, corrected: true}),
  journey("sync", "out_of_scope"),
  journey("hide-card", "walking", {origin: "explorer"}),
  journey("gone", "removed"),
];

test("removed journeys are never shown", () => {
  assert.equal(journeysOf(state(list)).length, 8);
  assert.deepEqual(journeysOf({book: null}), []);
});

test("the headline counts leave sign-in journeys out of what there is to walk", () => {
  const c = counts(journeysOf(state(list)));
  assert.deepEqual({total: c.total, inScope: c.inScope, walked: c.walked, completed: c.completed,
                    look: c.look, stopped: c.stopped, todo: c.todo, locked: c.locked, found: c.found},
                   {total: 8, inScope: 7, walked: 4, completed: 1, look: 1, stopped: 1, todo: 2,
                    locked: 1, found: 1});
});

test("journeys are grouped by what to do about them, most important first", () => {
  const groups = grouped(journeysOf(state(list)));
  // a claim the second look could not confirm needs a person; a safety stop is the guard
  // doing its job, so it has a group of its own further down
  assert.deepEqual(groups.map(g => g.key), ["now", "look", "done", "stopped", "todo", "absent", "locked"]);
  assert.deepEqual(groups[1].items.map(j => j.id), ["save"]);
  assert.deepEqual(groups[3].items.map(j => j.id), ["edit"]);
  assert.deepEqual(groups[4].items.map(j => j.id), ["theme", "tabs"]);
});

test("a search narrows the list by name and goal", () => {
  const js = journeysOf(state(list));
  assert.deepEqual(visible(js, "GOAL of ta").map(j => j.id), ["tabs"]);
  assert.equal(visible(js, "").length, 8);
  assert.equal(visible(js, "no such words").length, 0);
});

test("what happened to a journey is one sentence, with what stopped it in front", () => {
  assert.equal(summaryLine(list[1]), "a dialog is still open");
  assert.equal(summaryLine(list[2]), "would publish: the Publish button");
  assert.equal(summaryLine(list[4]), "");                    // not walked: nothing happened
});

test("a run is named for what it is: the whole list, or the walk made for modules", () => {
  assert.equal(walkLabel(""), "Full run");
  assert.equal(walkLabel("light"), "Light walk");
  assert.equal(walkLabel("capture"), "Second pass");
  assert.equal(walkLabel("by-ear"), "By ear walk");
  assert.equal(walkLabel("language-fr"), "Language fr walk");
});

test("the run on the page is found in the history; a run is running, finished, or left unfinished", () => {
  const history = [{id: "walk:light/r2", walk: "light", run_id: "r2", started_at: "2026-01-01T00:00:00Z",
                    finished_at: "", live: true},
                   {id: "r1", walk: "", run_id: "r1", started_at: "2026-01-01T00:00:00Z",
                    finished_at: "2026-01-01T00:10:00Z", live: false},
                   {id: "r0", walk: "", run_id: "r0", started_at: "2026-01-01T00:00:00Z", finished_at: "", live: false}];
  assert.equal(shownRun(state([], {history, showing: "r1"})).run_id, "r1");
  assert.equal(shownRun(state([], {history, showing: "gone"})), null);
  assert.equal(shownRun(state([])), null);
  assert.deepEqual(history.map(r => runState(r).label), ["running", "finished", "did not finish"]);
  const start = new Date("2026-01-01T00:00:00Z").getTime();
  assert.equal(runLength(history[1], 0), 600_000);
  assert.equal(runLength(history[0], start + 30_000), 30_000);      // still going: up to now
  assert.equal(runLength(history[2], start + 30_000), 0);           // never ended: not known
});

test("what the phone shows now is the journey being walked and its latest screenshot", () => {
  const walking = journey("hide", "walking", {shots: [{seq: 1, file: "shots/0001.png"}, {seq: 2, file: "shots/0002.png"}]});
  const at = onPhone(state([journey("a", "completed"), walking]));
  assert.equal(at.journey.id, "hide");
  assert.equal(at.index, 1);
  assert.equal(onPhone(state([journey("b", "walking")])).index, -1);     // no screenshot yet
  assert.equal(onPhone(state([journey("a", "completed")])), null);
});

test("evidence is weak with one confirmed source or none from the maker", () => {
  const cite = (url, checked) => ({source: url, checked, quote: "q"});
  const own = ["demo.org", "play.google.com"];
  assert.equal(evidence(journey("a", "proposed"), own), null);              // nothing checked
  const thin = journey("a", "proposed", {evidence: [cite("https://help.demo.org/x", "found"),
                                                    cite("https://blog.other/y", "not_found")]});
  assert.deepEqual(evidence(thin, own), {cited: 2, found: 1, weak: true, why: "thin evidence"});
  const outside = journey("a", "proposed", {evidence: [cite("https://a.other/x", "found"),
                                                       cite("https://b.other/y", "found")]});
  assert.equal(evidence(outside, own).why, "none from the maker");
  const solid = journey("a", "proposed", {evidence: [cite("https://help.demo.org/x", "found"),
                                                     cite("https://b.other/y", "found"),
                                                     cite("not a link", "found")]});
  assert.deepEqual(evidence(solid, own), {cited: 2, found: 2, weak: false, why: ""});
  // a look-alike domain is not the maker's site
  const fake = journey("a", "proposed", {evidence: [cite("https://notdemo.org/x", "found"),
                                                    cite("https://evil-demo.org/y", "found")]});
  assert.equal(evidence(fake, own).why, "none from the maker");
});

test("a finished run reports its length; a running one estimates what is left", () => {
  const done = timing(state(list), 0);
  assert.equal(done.elapsedMs, 600_000);
  assert.equal(done.perMoveMs, 30_000);
  assert.equal(done.leftMs, 0);
  const going = state(list, {book: {phase: "explore", updated_at: "2026-01-01T00:10:00Z", journeys: list},
                             activity: {state: "running", updated_at: "2026-01-01T00:10:00Z", steps: []},
                             run: {run_id: "r", is_latest: true, moves: 20, journeys_ended: 4,
                                   started_at: "2026-01-01T00:00:00Z", finished_at: "",
                                   timing: {look_s: 0.3, model_s: 7, act_s: 2, total_s: 10}}});
  const t = timing(going, new Date("2026-01-01T00:10:00Z").getTime());
  assert.equal(t.perMoveMs, 10_000);                 // measured per-step timing wins
  assert.equal(t.todo, 2);
  assert.equal(t.leftMs, 2 * (20 / 4) * 10_000);     // 2 journeys x 5 moves each x 10 s
  assert.equal(timing(state(list, {run: null}), 0), null);
});

test("something is running when the command's own record says so, and only then", () => {
  assert.equal(isRunning({activity: {state: "running"}}), true);
  assert.equal(isRunning({book: {phase: "research"}, run: null, activity: {state: "running"}}), true);
  for (const state of ["done", "paused", "failed", "stopped", "died"])
    assert.equal(isRunning({activity: {state}}), false);
  assert.equal(isRunning({book: {phase: "explore"}, run: {is_latest: true}, activity: null}), false);
  assert.equal(isRunning(null), false);
});

test("the step in hand, and roughly how long it still needs", () => {
  const steps = [{key: "a", label: "Light walk", status: "done"},
                 {key: "b", label: "Second pass (pictures)", status: "now", done: 10, total: 30, started_at: "2026-01-01T00:00:00Z"},
                 {key: "c", label: "Modules", status: "todo"}];
  const step = stepNow({steps});
  assert.deepEqual([step.label, step.number, step.of], ["Second pass (pictures)", 2, 3]);
  assert.equal(stepNow({steps: [steps[0]]}), null);
  assert.equal(stepNow(null), null);
  const now = new Date("2026-01-01T00:10:00Z").getTime();
  assert.equal(stepLeftMs(step, now), 20 * 60_000);           // 10 took 10 min: 20 more take 20
  assert.equal(stepLeftMs({...step, done: 0}, now), 0);       // nothing counted yet: no guess
  assert.equal(stepLeftMs({...step, started_at: ""}, now), 0);
  assert.equal(stepLeftMs({...step, total: 0}, now), 0);
  // a walk that went on from an earlier one: 40 of 58 were done before this step began
  const resumed = {...step, done: 40, total: 58};
  assert.equal(stepLeftMs({...resumed, ended_here: 0}, now), 0);          // none yet: no guess
  assert.equal(stepLeftMs({...resumed, ended_here: 2}, now), 90 * 60_000); // 2 in 10 min: 18 take 90
});

test("the card is shown while a command runs and for an hour after it was last heard from", () => {
  const at = t => new Date(`2026-01-01T${t}Z`).getTime();
  assert.equal(showsNow({state: "running", updated_at: "2025-01-01T00:00:00Z"}, at("05:00:00")), true);
  assert.equal(showsNow({state: "done", ended_at: "2026-01-01T00:00:00Z"}, at("00:59:00")), true);
  assert.equal(showsNow({state: "done", ended_at: "2026-01-01T00:00:00Z"}, at("01:01:00")), false);
  assert.equal(showsNow({state: "died", ended_at: "", updated_at: "2026-01-01T00:00:00Z"}, at("00:30:00")), true);
  assert.equal(showsNow(null, at("00:00:00")), false);
});

test("screenshots come small in strips and full size in the viewer", () => {
  const s = state(list), j = list[0], shot = {file: "shots/0007.png", thumb: "thumbs/0007.jpg"};
  assert.equal(shotUrl(s, j, shot, true, false), "/thumbs/demo/android/runs/run-1/shots/0007.jpg");
  assert.equal(shotUrl(s, j, shot, false, false), "/files/demo/android/runs/run-1/shots/0007.png");
  assert.equal(shotUrl(s, j, shot, true, true), "../run-1/thumbs/0007.jpg");       // in a report
  assert.equal(shotUrl(s, j, {file: "shots/0007.png", thumb: ""}, true, true), "../run-1/shots/0007.png");
});

test("freshness: idle, live, stale and unreachable are told apart", () => {
  const at = t => new Date(`2026-01-01T00:${t}Z`).getTime();
  const idle = state(list);
  assert.equal(freshness(idle, at("20:00"), at("19:58"), true, false, 180_000).kind, "idle");
  const going = state(list, {book: {phase: "explore", updated_at: "2026-01-01T00:10:00Z", journeys: list},
                             activity: {state: "running", updated_at: "2026-01-01T00:10:00Z", steps: []}});
  const live = freshness(going, at("11:00"), at("10:59"), true, false, 180_000);
  assert.deepEqual([live.kind, live.dot, live.quiet], ["live", "live", 0]);
  const stale = freshness(going, at("14:00"), at("13:59"), true, false, 180_000);
  assert.deepEqual([stale.tone, stale.dot, stale.quiet], ["stale", "stale", 240_000]);
  assert.equal(freshness(going, at("14:00"), at("13:00"), false, false, 180_000).kind, "down");
  assert.equal(freshness(going, at("14:00"), 0, true, true, 180_000).kind, "report");
});


test("while a walk made for modules is followed, its screenshots come from its own folder", () => {
  const s = {app: {id: "demo", platform: "android"}, following: "large-text"};
  const j = {run_id: "run-9"}, shot = {file: "shots/0003.png"};
  assert.equal(shotUrl(s, j, shot, true, false), "/thumbs/demo/android/walks/large-text/runs/run-9/shots/0003.jpg");
  assert.equal(shotUrl({...s, following: ""}, j, shot, false, false), "/files/demo/android/runs/run-9/shots/0003.png");
});

test("a screenshot's screen can be shown every way the walk kept it", () => {
  const s = {app: {id: "demo", platform: "android"}, following: ""};
  const j = {run_id: "run-9"};
  const shot = {file: "shots/0003.png", thumb: "thumbs/0003.jpg",
                variants: {dark: "shots/0003.dark.png", "language=fr": "shots/0003.language-fr.png"}};
  assert.deepEqual(looksOf(shot), ["dark", "language=fr"]);
  assert.deepEqual(looksOf({file: "shots/0001.png"}), []);
  assert.equal(shotUrl(s, j, shot, false, false, "dark"), "/files/demo/android/runs/run-9/shots/0003.dark.png");
  assert.equal(shotUrl(s, j, shot, false, false, "language=fr"), "/files/demo/android/runs/run-9/shots/0003.language-fr.png");
  assert.equal(shotUrl(s, j, shot, false, false, ""), "/files/demo/android/runs/run-9/shots/0003.png");
  assert.equal(shotUrl(s, j, shot, false, false, "sepia"), "/files/demo/android/runs/run-9/shots/0003.png");   // not kept: its own
  assert.equal(shotUrl(s, j, shot, false, true, "dark"), "../run-9/shots/0003.dark.png");                    // in a report
  assert.equal(shotUrl({...s, following: "light"}, j, shot, false, false, "dark"),
               "/files/demo/android/walks/light/runs/run-9/shots/0003.dark.png");
});

test("a run that never finished and is not being made has no length, and no clock", () => {
  const run = {run_id: "r0", started_at: "2026-01-01T00:00:00Z", finished_at: "", moves: 4};
  const now = new Date("2026-01-05T00:00:00Z").getTime();
  const row = live => [{id: "r0", walk: "", run_id: "r0", started_at: run.started_at, finished_at: "", live}];
  const idle = timing(state([], {run, history: row(false), showing: "r0"}), now);
  assert.deepEqual([idle.finished, idle.going, idle.elapsedMs], [false, false, 0]);
  const made = timing(state([], {run, history: row(true), showing: "r0"}), now);
  assert.deepEqual([made.going, made.elapsedMs], [true, 4 * 24 * 3600 * 1000]);
});

test("walks that stopped short are grouped by why, the most common first, other counted too", () => {
  const stops = stopsByReason([
    journey("a", "partial", {stopped_by: "stuck", stop_note: "every tab led back home"}),
    journey("b", "blocked", {stopped_by: "guard", outcome: "Donate refused"}),
    journey("c", "partial", {stopped_by: "stuck"}),
    journey("d", "partial", {stopped_by: "other", stop_note: "a dialog would not close"}),
    journey("e", "completed"),
    journey("f", "removed", {stopped_by: "guard"}),
  ]);
  assert.deepEqual(stops.map(g => [g.reason, g.journeys.length]), [["stuck", 2], ["other", 1], ["guard", 1]]);
  assert.equal(stops[0].label, "no progress");
  assert.deepEqual(stops[0].journeys[0], {id: "a", name: "a", note: "every tab led back home"});
  assert.equal(stops[2].journeys[0].note, "Donate refused");          // the outcome when there is no note
  for (const reason of ["guard", "left_app", "missing_data", "precondition", "not_offered", "stuck",
                        "out_of_moves", "app_error", "other"])
    assert.ok(STOPPED[reason], `no words for ${reason}`);
});
