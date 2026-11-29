import assert from "node:assert/strict";
import { test } from "node:test";
import { buildCommand, buildPage, builderPanel, byKind, choices, journeyPage, resultBlock, scorecardPage } from "../../src/journey/live/web/pages.js";
import { journeyRow, metrics } from "../../src/journey/live/web/render.js";
import { journey, state } from "./fixtures.mjs";

// The modules as the server describes them: the page knows none of them by name.
const MODULES = [
  {key: "reader", label: "Screen reader, replayed", about: "Each step, judged by ear.", who: "blind people",
   walk: "light", walks: ["light"], uses_model: true, journeys: true, screenshots: true, rules: ["4.1.2"]},
  {key: "colours", label: "Colour and contrast", about: "Contrast, and other colour vision.", who: "people with low vision",
   walk: "light", walks: ["light", "dark"], uses_model: true, journeys: true, screenshots: true, rules: ["1.4.3"]},
  {key: "keys", label: "Keyboard and switch", about: "Can every control take focus?", who: "people who cannot touch",
   walk: "light", walks: ["light"], uses_model: false, journeys: true, screenshots: true, rules: ["2.1.1"]},
  {key: "localization", label: "Localization", about: "Is it translated?", who: "people in another language",
   walk: "language=", walks: ["language="], uses_model: true, opt_in: true, journeys: true, screenshots: true, rules: []},
];

const RESULTS = {
  at: "2026-01-01T00:00:00Z",
  journeys: {a: {name: "Save an article", results: {
    reader: {module: "reader", label: "Screen reader, replayed", walk: "light", run: "run-1", at: "2026-01-01T00:00:00Z",
             verdict: "fails", summary: "blocked at step 2 (Home): no name", cost_usd: 0.12, facts: {steps: 2, found: 1, stops: ["a", "b"]},
             findings: [{kind: "lost", severity: "blocks", where: "step 2 · Home", detail: "nothing mentions <b>tabs</b>"},
                        {kind: "small_target", severity: "minor", where: "Home", detail: "a button with no <name>"}]},
    "colours:dark": {module: "colours", label: "Colour and contrast (dark)", walk: "dark", run: "run-2", at: "",
                     verdict: "check", summary: "2 screens reviewed, none fail", cost_usd: 0, facts: {},
                     findings: [{kind: "may_look", severity: "hint", where: "Home", detail: "a place to look"}]},
    "a_new_module": {module: "a_new_module", label: "Something new", walk: "light", run: "run-1", at: "",
                     verdict: "passes", summary: "all good", cost_usd: 0, facts: {}, findings: []},
    keys: {module: "keys", label: "Keyboard and switch", walk: "light", run: "", at: "", verdict: "not checked",
           summary: "the walk did not save its screens", cost_usd: 0, facts: {}, findings: []},
  }}},
  scorecard: {
    counts: {fails: 2, "no problem found": 3, "not checked": 13}, checks_run: ["reader", "colours"], note: "Evidence, not a claim.",
    rows: [{id: "4.1.2", name: "Name, Role, Value", level: "A", means: "controls have names", status: "fails", findings: 2, journeys: 1,
            examples: ["Save an article · Home: no <name>"], covered_by: ["reader"]},
           {id: "2.1.1", name: "Keyboard", level: "A", means: "keys work", status: "not checked", findings: 0, journeys: 0, examples: [], covered_by: ["keys"]}],
  },
};

const OPEN = {picks: new Set(), value: "", open: new Set()};

test("a journey's page gives the short answer first and folds the rest", () => {
  const s = state([journey("a", "completed", {name: "Save an article", steps: ["open", "save"], done_when: "it is saved"})],
                  {results: RESULTS, modules: MODULES});
  const html = journeyPage(s, "a", true, OPEN);
  for (const text of ["← All journeys", "Save an article", "The walk", "What the modules found",
                      "Screen reader, replayed", "blocked at step 2 (Home): no name",
                      "Colour and contrast (dark)", "Something new", "all good",
                      "tone-stop", "tone-warn", "tone-ok", "Run more modules on this journey"])
    assert.ok(html.includes(text), `missing: ${text}`);
  // every verdict at a glance, the ones that need attention first
  const glance = html.slice(html.indexOf('class="chips glance"'), html.indexOf("</div>", html.indexOf('class="chips glance"')));
  assert.ok(glance.indexOf("Screen reader, replayed: fails") < glance.indexOf("Colour and contrast (dark): check"));
  assert.ok(glance.indexOf("Colour and contrast (dark): check") < glance.indexOf("Something new: passes"));
  assert.ok(glance.indexOf("Something new: passes") < glance.indexOf("Keyboard and switch: not checked"));
  // findings are counted in the line that opens them, and closed until asked for
  assert.match(html, /<details data-key="result:a:reader"><summary>lost \(1\) · small target \(1\)<\/summary>/);
  assert.match(html, /<h4>lost <small>blocks<\/small><\/h4>.*<b>step 2 · Home<\/b>: nothing mentions &lt;b&gt;tabs&lt;\/b&gt;/s);
  assert.match(html, /<h4>may look <small>a place to look<\/small><\/h4>/);
  assert.ok(html.includes("a button with no &lt;name&gt;"));
  assert.ok(html.includes("steps: 2") && html.includes("model cost $0.12") && html.includes("walk: light"));
  assert.ok(!html.includes("stops:"), "facts that are lists are not shown");
  // the plan and the builder are folded too
  assert.match(html, /<details data-key="plan:a"><summary>Expected steps and sources<\/summary>/);
  assert.match(html, /<details class="section" data-key="builder:a">/);
  // a fold a person opened stays open
  const opened = journeyPage(s, "a", true, {...OPEN, open: new Set(["result:a:reader", "builder:a"])});
  assert.match(opened, /data-key="result:a:reader" open/);
  assert.match(opened, /data-key="builder:a" open/);
  assert.match(journeyPage(s, "gone", true, OPEN), /not on the list/);
});

test("findings of one kind are shown together, the kinds that matter most first", () => {
  const groups = byKind([{kind: "small_target", severity: "minor", where: "a", detail: "1"},
                         {kind: "lost", severity: "blocks", where: "b", detail: "2"},
                         {kind: "small_target", severity: "minor", where: "c", detail: "3"},
                         {kind: "tip", severity: "hint", where: "d", detail: "4"}]);
  assert.deepEqual(groups.map(g => [g.kind, g.severity, g.items.length]),
                   [["lost", "blocks", 1], ["small_target", "minor", 2], ["tip", "hint", 1]]);
  assert.deepEqual(byKind(undefined), []);
});

test("a journey no module has judged says so and offers the builder", () => {
  const s = state([journey("a", "completed")], {results: null, modules: MODULES});
  const html = journeyPage(s, "a", true);
  assert.ok(html.includes("No module has been run on this journey yet"));
  assert.ok(html.includes(`data-pick="reader"`));
  assert.ok(!journeyPage(state([journey("a", "completed")], {results: null}), "a", true).includes("Run more modules"));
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
  assert.ok(panel.includes("it starts nothing"));
  // three short groups by what running them takes; one line about each module
  const order = ["Quick: judged from the walk you already have", "Needs one more walk on the emulator", "Only when you ask for it"];
  assert.deepEqual(order.map(t => panel.indexOf(t)).map((at, i, all) => at > (all[i - 1] ?? -1)), [true, true, true]);
  assert.ok(panel.indexOf(`data-pick="colours:dark"`) > panel.indexOf(order[1]));
  assert.ok(panel.indexOf(`data-pick="localization"`) > panel.indexOf(order[2]));
  assert.match(panel, /title="For blind people"/);          // who it helps: there for whoever hovers
  assert.doesNotMatch(panel, /Walk: light|judged in code/);
  assert.ok(!/<form|method=|fetch\(/.test(panel), "nothing in the panel can send anything");
  assert.match(builderPanel(s, {picks: new Set(), value: ""}, ""), /tick at least one module.*disabled/);
});

test("the build page lists the picks and every journey against what was run", () => {
  const s = state([journey("a", "completed")], {results: RESULTS, modules: MODULES});
  const html = buildPage(s, {picks: new Set(), value: ""});
  for (const text of ["Modules: Demo", "Pick modules", "Journey by journey",
                      `href="#journey/a"`, "<th>Colour and contrast (dark)</th>", "<th>Something new</th>"])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.match(buildPage(state([], {results: null}), null), /journey modules/);
});

test("one result is a verdict and a sentence; with nothing found there is nothing to open", () => {
  const html = resultBlock("x", {verdict: "passes", summary: "all good", findings: [], facts: {steps: 3}});
  assert.ok(html.includes("<h3>x "));
  assert.ok(html.includes("all good"));
  assert.ok(!html.includes("<details") && !html.includes("<ul"));
});

test("the scorecard shows the rules with findings and folds the rest", () => {
  const s = state([journey("a", "completed")], {results: RESULTS, modules: MODULES});
  const html = scorecardPage(s, OPEN);
  for (const text of ["Accessibility scorecard: Demo", "<b>1</b> rules with findings", "Rules with findings",
                      "controls have names", "4.1.2 Name, Role, Value · level A", "2 in 1 journey",
                      "no &lt;name&gt;", "Journey by journey", `href="#journey/a"`, "Evidence, not a claim."])
    assert.ok(html.includes(text), `missing: ${text}`);
  // what the rule asks, in plain words, comes before its number
  assert.ok(html.indexOf("controls have names") < html.indexOf("4.1.2 Name, Role, Value"));
  assert.match(html, /<details data-key="card:unchecked"><summary>1 rule not checked yet<\/summary>/);
  assert.ok(html.indexOf("keys work") > html.indexOf("card:unchecked"));     // folded, not in the main table
  assert.ok(html.includes("run: keys"));
  assert.match(scorecardPage(s, {...OPEN, open: new Set(["card:unchecked"])}), /data-key="card:unchecked" open/);
  // a rule's examples are a fold with a name, so it stays open when the page is drawn again
  assert.match(html, /<details data-key="card:examples:4\.1\.2"><summary>examples<\/summary>/);
  assert.match(scorecardPage(s, {...OPEN, open: new Set(["card:examples:4.1.2"])}), /data-key="card:examples:4\.1\.2" open/);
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
  assert.match(metrics(s, 0), /<b>1<\/b> <small>journey judged · 2 accessibility rules with findings/);
  const fresh = metrics(state([journey("a", "completed")], {results: null, modules: MODULES}), 0);
  assert.match(fresh, /none run yet.*href="#build"/);
});
