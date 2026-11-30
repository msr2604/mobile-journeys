// A check of the server that fails never leaves an empty page: the last picture that
// loaded stays, marked old, and a line says what went wrong in the server's own words.
import assert from "node:assert/strict";
import { test } from "node:test";
import { afterCheck, freshness } from "../../src/journey/live/web/model.js";
import { RESTART, freshnessAnnouncement, freshnessText, problemText } from "../../src/journey/live/web/render.js";
import { journey, state } from "./fixtures.mjs";

const good = state([journey("search", "completed")], {code: {newer: false}});
const SAVED_FILE = "A saved file of Demo could not be read (KeyError: 'screens'). Look in /ws/demo";

test("a picture that loads is shown and clears any earlier problem", () => {
  const load = afterCheck(null, {state: good}, 1000);
  assert.equal(load.state, good);
  assert.equal(load.goodAt, 1000);
  assert.equal(problemText(load), "");
  const failed = afterCheck(load, {failed: SAVED_FILE, status: 500}, 3000);
  assert.equal(problemText(afterCheck(failed, {state: good}, 5000)), "");
});

test("a server error keeps the last good picture and says the server's words", () => {
  const before = afterCheck(null, {state: good}, 1000);
  const load = afterCheck(before, {failed: SAVED_FILE, status: 500}, 3000);
  assert.equal(load.state, good);                     // not taken away
  assert.equal(load.goodAt, 1000);
  assert.equal(load.checkedAt, 3000);
  const line = problemText(load);
  assert.match(line, /KeyError: 'screens'/);
  assert.match(line, /Showing the last picture that loaded, which may be out of date/);
  assert.match(line, /Still checking/);
});

test("an error with no words still says something", () => {
  const load = afterCheck(null, {failed: "  ", status: 502}, 1000);
  assert.match(problemText(load), /answered 502/);
  assert.match(problemText(load), /Nothing has loaded yet/);
});

test("a server that cannot be reached keeps the picture and says so", () => {
  const before = afterCheck(null, {state: good}, 1000);
  const load = afterCheck(before, {down: "Failed to fetch"}, 9000);
  assert.equal(load.state, good);
  assert.equal(load.down, true);
  assert.equal(load.checkedAt, 1000);                 // when it was last reached
  assert.match(problemText(load), /could not be reached \(Failed to fetch\)/);
  assert.match(problemText(load), /last picture that loaded/);
  const back = afterCheck(load, {unchanged: true}, 11000);
  assert.equal(back.down, false);
  assert.equal(problemText(back), "");
});

test("before anything loaded, a failure is a visible line, never an empty page", () => {
  const load = afterCheck(null, {down: "Failed to fetch"}, 1000);
  assert.equal(load.state, null);
  assert.match(problemText(load), /could not be reached.*Nothing has loaded yet/);
});

test("newer code on disk asks for a restart, with or without a failure", () => {
  const newer = afterCheck(null, {state: {...good, code: {newer: true}}}, 1000);
  assert.equal(problemText(newer), RESTART);
  const unchanged = afterCheck(afterCheck(null, {state: good}, 1000), {unchanged: true, newer: true}, 3000);
  assert.equal(problemText(unchanged), RESTART);
  const failed = afterCheck(newer, {failed: "The dashboard server could not answer (ModuleNotFoundError: x).", newer: true}, 5000);
  assert.match(problemText(failed), /ModuleNotFoundError/);
  assert.match(problemText(failed), /restart it/);
  // the server already put the restart line in its message: it is not said twice
  const said = afterCheck(newer, {failed: `x. ${RESTART}`, newer: true}, 5000);
  assert.equal(problemText(said).split(RESTART).length, 2);
  assert.equal(problemText(afterCheck(newer, {state: good}, 7000)), "");   // restarted
});

test("the dot and its note mark a kept picture as old, with its age", () => {
  const at = t => new Date(`2026-01-01T00:${t}Z`).getTime();
  const f = freshness(good, at("15:00"), at("14:58"), true, false, 180_000, at("12:00"));
  assert.deepEqual([f.kind, f.dot, f.tone], ["old", "stale", "stale"]);
  assert.equal(freshnessText(f), "showing a picture from 3 min ago");
  assert.match(freshnessAnnouncement(f), /older one is shown/);
  // a check that brought the picture (or "nothing changed") makes it current again
  assert.equal(freshness(good, at("15:00"), at("14:58"), true, false, 180_000, at("14:58")).kind, "idle");
});
