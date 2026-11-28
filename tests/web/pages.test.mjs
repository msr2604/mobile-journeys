import assert from "node:assert/strict";
import { test } from "node:test";
import { buildCommand, buildPage, builderPanel, choices, journeyPage, resultBlock, scorecardPage } from "../../src/journey/live/web/pages.js";
import { journeyRow, metrics } from "../../src/journey/live/web/render.js";
import { journey, state } from "./fixtures.mjs";

// The modules as the server describes them: the page knows none of them by name.
const MODULES = [
  {key: "reader", label: "Screen reader, replayed", about: "Each step, judged by ear.", who: "blind people",
   walk: "plain", walks: ["plain"], uses_model: true, journeys: true, screenshots: true, rules: ["4.1.2"]},
  {key: "colours", label: "Colour and contrast", about: "Contrast, and other colour vision.", who: "people with low vision",
   walk: "plain", walks: ["plain", "dark"], uses_model: true, journeys: true, screenshots: true, rules: ["1.4.3"]},
  {key: "keys", label: "Keyboard and switch", about: "Can every control take focus?", who: "people who cannot touch",
   walk: "plain", walks: ["plain"], uses_model: false, journeys: true, screenshots: true, rules: ["2.1.1"]},
  {key: "localization", label: "Localization", about: "Is it translated?", who: "people in another language",
   walk: "language=", walks: ["language="], uses_model: true, opt_in: true, journeys: true, screenshots: true, rules: []},
];

const RESULTS = {
  at: "2026-01-01T00:00:00Z",
  journeys: {a: {name: "Save an article", results: {
    reader: {module: "reader", label: "Screen reader, replayed", walk: "plain", run: "run-1", at: "2026-01-01T00:00:00Z",
             verdict: "fails", summary: "blocked at step 2 (Home): no name", cost_usd: 0.12, facts: {steps: 2, found: 1, stops: ["a", "b"]},
             findings: [{kind: "lost", severity: "blocks", where: "step 2 · Home", detail: "nothing mentions <b>tabs</b>"},
                        {kind: "small_target", severity: "minor", where: "Home", detail: "a button with no <name>"}]},
    "colours:dark": {module: "colours", label: "Colour and contrast (dark)", walk: "dark", run: "run-2", at: "",
                     verdict: "check", summary: "2 screens reviewed, none fail", cost_usd: 0, facts: {},
                     findings: [{kind: "may_look", severity: "hint", where: "Home", detail: "a place to look"}]},
    "a_new_module": {module: "a_new_module", label: "Something new", walk: "plain", run: "run-1", at: "",
                     verdict: "passes", summary: "all good", cost_usd: 0, facts: {}, findings: []},
    keys: {module: "keys", label: "Keyboard and switch", walk: "plain", run: "", at: "", verdict: "not checked",
           summary: "the walk did not save its screens", cost_usd: 0, facts: {}, findings: []},
  }}},
  scorecard: {
    counts: {fails: 2, "no problem found": 3, "not checked": 13}, checks_run: ["reader", "colours"], note: "Evidence, not a claim.",
    rows: [{id: "4.1.2", name: "Name, Role, Value", level: "A", means: "controls have names", status: "fails", findings: 2, journeys: 1,
            examples: ["Save an article · Home: no <name>"], covered_by: ["reader"]},
           {id: "2.1.1", name: "Keyboard", level: "A", means: "keys work", status: "not checked", findings: 0, journeys: 0, examples: [], covered_by: ["keys"]}],
  },
};

test("a journey's page shows the walk and whatever the modules said, known or new", () => {
  const s = state([journey("a", "completed", {name: "Save an article", steps: ["open", "save"], done_when: "it is saved"})],
                  {results: RESULTS, modules: MODULES});
  const html = journeyPage(s, "a", true);
  for (const text of ["← All journeys", "Save an article", "The walk", "Expected steps", "Done when:",
                      "What the modules found", "Screen reader, replayed", "blocked at step 2 (Home): no name",
                      "<b>lost</b> · step 2 · Home: nothing mentions &lt;b&gt;tabs&lt;/b&gt;", "<b>small target</b>",
                      "a button with no &lt;name&gt;", "steps: 2", "model cost $0.12", "walk: plain",
                      "Colour and contrast (dark)", "1 places to look", "Something new", "all good",
                      "tone-stop", "tone-warn", "tone-ok", "Run modules on this journey"])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.ok(!html.includes("stops:"), "facts that are lists are not shown");
  assert.match(journeyPage(s, "gone", true), /not on the list/);
});

test("a journey no module has judged says so and offers the builder", () => {
  const s = state([journey("a", "completed")], {results: null, modules: MODULES});
  const html = journeyPage(s, "a", true);
  assert.ok(html.includes("No module has been run on this journey yet"));
  assert.ok(html.includes(`data-pick="reader"`));
  assert.ok(!journeyPage(state([journey("a", "completed")], {results: null}), "a", true).includes("Run modules"));
});

test("every module can be picked, on each walk it can judge", () => {
  assert.deepEqual(choices(MODULES).map(c => c.pick),
                   ["reader", "colours", "colours:dark", "keys", "localization"]);
  assert.deepEqual(choices(undefined), []);
});

test("the builder writes the command and starts nothing", () => {
  const s = state([journey("a", "completed")], {results: null, modules: MODULES});
  assert.equal(buildCommand(s, new Set(), "", "a"), "");
  assert.equal(buildCommand(s, new Set(["keys", "colours:dark"]), "", ""), "journey build demo --with colours:dark,keys");
  assert.equal(buildCommand(s, new Set(["localization", "reader"]), " ar ", "a"),
               "journey build demo --with reader,localization:ar --journey a");
  assert.equal(buildCommand(s, new Set(["localization"]), "", ""), "journey build demo --with localization:fr");
  const panel = builderPanel(s, {picks: new Set(["keys"]), value: "de"}, "a");
  assert.match(panel, /data-pick="keys" checked/);
  assert.match(panel, /data-pick="reader">/);
  assert.match(panel, /data-pickvalue size="6" value="de"/);
  assert.ok(panel.includes("journey build demo --with keys --journey a"));
  assert.ok(panel.includes("judged in code"));
  assert.ok(panel.includes("it starts nothing"));
  assert.ok(panel.includes("opt-in: runs only when named"));
  assert.ok(!/<form|method=|fetch\(/.test(panel), "nothing in the panel can send anything");
  assert.match(builderPanel(s, {picks: new Set(), value: ""}, ""), /tick at least one module.*disabled/);
});

test("the build page lists the picks and every journey against what was run", () => {
  const s = state([journey("a", "completed")], {results: RESULTS, modules: MODULES});
  const html = buildPage(s, {picks: new Set(), value: ""});
  for (const text of ["Modules: Demo", "Pick modules", "journey use MODULE --png FILE", "Journey by journey",
                      `href="#journey/a"`, "<th>Colour and contrast (dark)</th>", "<th>Something new</th>"])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.match(buildPage(state([], {results: null}), null), /journey modules/);
});

test("one result is a verdict, a summary and its findings", () => {
  const html = resultBlock("x", {verdict: "passes", summary: "", findings: [], facts: {}});
  assert.ok(html.includes("<h3>x "));
  assert.ok(!html.includes("<ul"));
});

test("the scorecard page lists the rules and says which module covers an unchecked one", () => {
  const s = state([journey("a", "completed")], {results: RESULTS, modules: MODULES});
  const html = scorecardPage(s);
  for (const text of ["Accessibility scorecard: Demo", "<b>2</b> rules with evidence against them", "<b>4.1.2</b> Name, Role, Value",
                      "2 in 1 journeys", "no &lt;name&gt;", "Journey by journey", `href="#journey/a"`, "Evidence, not a claim.",
                      "covered by: keys"])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.match(scorecardPage(state([], {results: null})), /No module has been run yet/);
});

test("the list stays short: a row links to the page, the top links to the builder and the scorecard", () => {
  const s = state([journey("a", "completed", {steps: ["a long step that belongs on the page"]})], {results: RESULTS, modules: MODULES});
  const row = journeyRow(s, s.book.journeys[0], true, true);
  assert.ok(row.includes(`href="#journey/a"`));
  assert.ok(row.includes("Full details and what the modules found"));
  assert.ok(!row.includes("a long step that belongs on the page"));
  assert.match(metrics(s, 0), /href="#scorecard"/);
  assert.match(metrics(s, 0), /href="#build"/);
  const fresh = metrics(state([journey("a", "completed")], {results: null, modules: MODULES}), 0);
  assert.match(fresh, /none run yet.*href="#build"/);
});
