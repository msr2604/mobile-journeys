import assert from "node:assert/strict";
import { test } from "node:test";
import { CHECKS, journeyPage, scorecardPage } from "../../src/journey/live/web/pages.js";
import { journeyRow, metrics } from "../../src/journey/live/web/render.js";
import { journey, state } from "./fixtures.mjs";

const ACCESS = {
  at: "2026-01-01T00:00:00Z",
  journeys: {a: {
    name: "Save an article",
    reader: {verdict: "blocked", summary: "blocked at step 2 (Home): no name", run: "run-1",
             steps: [{number: 1, screen: "Home", outcome: "found", wanted: "Search, button", picked: "Search, button", why: "",
                      findings: [{kind: "unlabeled", severity: "blocks", index: 3, detail: "a button with no <name>"}]},
                     {number: 2, screen: "Home", outcome: "lost", wanted: "7, button", picked: "", why: "nothing mentions <b>tabs</b>",
                      findings: [{kind: "unlabeled", severity: "blocks", index: 3, detail: "a button with no <name>"}]}]},
    colours: {verdict: "fails", summary: "1 of 2 screens fail",
              screens: [{screen: "Settings", verdict: "fails", summary: "", contrast_failures: [{ratio: 2.1, needed: 4.5, text: "Hint"}],
                         seen: [{severity: "serious", where: "status dot", what: "red or green only"}]},
                        {screen: "Home", verdict: "passes", summary: "", contrast_failures: [], seen: []}]},
    blind: {verdict: "can be done", summary: "the article is saved", walk: "can be done", moves: 9, stopped_by: ""},
    large_text: {verdict: "fails", summary: "1 of 1 screens fail", walk: "can be done", moves: 7,
                 screens: [{screen: "Article", verdict: "fails", summary: "", problems: [{kind: "overlap", detail: "“Save” and “Share” run into each other"}], seen: []}]},
    keys: {verdict: "hard", summary: "1 of 3 steps need a gesture", steps: [{number: 2, screen: "List", outcome: "gesture", control: "Moon", why: "it was done with a long press"}]},
    words: {verdict: "check", summary: "mostly plain", reading: {grade: 7.2, words_per_sentence: 11},
            seen: [{severity: "minor", screen: "Settings", kind: "jargon", words: "Sync", why: "insider word", plainer: "Keep in step"}]},
    motion: {verdict: "fails", summary: "1 findings", findings: [{kind: "moves", screen: "Home", detail: "kept changing for 8 seconds"}]},
  }},
  scorecard: {
    counts: {fails: 2, "no problem found": 3, "not checked": 13}, checks_run: ["reader", "colours"], note: "Evidence, not a claim.",
    rows: [{id: "4.1.2", name: "Name, Role, Value", level: "A", means: "controls have names", status: "fails", findings: 2, journeys: 1,
            examples: ["Save an article · Home: no <name>"], covered_by: ["reader"]},
           {id: "1.4.3", name: "Contrast (Minimum)", level: "AA", means: "text stands out", status: "no problem found", findings: 0, journeys: 0, examples: [], covered_by: ["colours"]}],
  },
};

test("a journey's page shows the walk and every accessibility check", () => {
  const s = state([journey("a", "completed", {name: "Save an article", steps: ["open", "save"], done_when: "it is saved"})], {access: ACCESS});
  const html = journeyPage(s, "a", true);
  for (const text of ["← All journeys", "Save an article", "The walk", "Expected steps", "Done when:",
                      "Screen reader, replayed", "step 2, lost", "needed “7, button”", "nothing mentions &lt;b&gt;tabs&lt;/b&gt;",
                      "1 problems on the screens along the way", "a button with no &lt;name&gt;",
                      "contrast 2.1 to 1 (needs 4.5)", "serious: status dot: red or green only",
                      "Walked by ear", "9 moves", "Largest text", "run into each other",
                      "step 2, gesture", "school grade 7.2", "plainer: “Keep in step”", "moves by itself", "tone-stop", "tone-ok"])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.ok(!html.includes("Home: passes"), "screens that pass are not listed");
});

test("a check that was not run says how to run it", () => {
  const s = state([journey("a", "completed")], {access: null});
  const html = journeyPage(s, "a", true);
  assert.equal((html.match(/Not run yet/g) || []).length, CHECKS.length);
  assert.ok(html.includes("journey access-walk demo blind --journey a"));
  assert.ok(html.includes("journey access demo --only reader --journey a"));
  assert.match(journeyPage(s, "gone", true), /not on the list/);
});

test("the scorecard page lists the rules and every journey against every check", () => {
  const s = state([journey("a", "completed")], {access: ACCESS});
  const html = scorecardPage(s);
  for (const text of ["Accessibility scorecard: Demo", "<b>2</b> rules with evidence against them", "<b>4.1.2</b> Name, Role, Value",
                      "2 in 1 journeys", "no &lt;name&gt;", "Journey by journey", `href="#journey/a"`, "Evidence, not a claim."])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.match(scorecardPage(state([], {access: null})), /No accessibility check has been run yet/);
});

test("the list stays short: a row links to the page, the top links to the scorecard", () => {
  const s = state([journey("a", "completed", {steps: ["a long step that belongs on the page"]})], {access: ACCESS});
  const row = journeyRow(s, s.book.journeys[0], true, true);
  assert.ok(row.includes(`href="#journey/a"`));
  assert.ok(row.includes("Full details and accessibility"));
  assert.ok(!row.includes("a long step that belongs on the page"));
  assert.match(metrics(s, 0), /href="#scorecard"/);
});
