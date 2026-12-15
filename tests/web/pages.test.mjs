import assert from "node:assert/strict";
import { test } from "node:test";
import { buildCommand, buildPage, builderPanel, byKind, choices, issues, issuesByPeople, issuesPage, journeyPage, judgedOn, resultBlock, scorecardPage } from "../../src/journey/live/web/pages.js";
import { journeyRow, tiles } from "../../src/journey/live/web/render.js";
import { journey, state } from "./fixtures.mjs";

// The modules as the server describes them: the page knows none of them by name.
const MODULES = [
  {key: "reader", label: "Screen reader, replayed", about: "Each step, judged by ear.", who: "blind people",
   walk: "light", walks: ["light"], uses_model: true, journeys: true, screenshots: true, rules: ["4.1.2"]},
  {key: "colours", label: "Colour and contrast", about: "Contrast, and other colour vision.", who: "people with low vision",
   walk: "light", walks: ["light", "dark"], uses_model: true, journeys: true, screenshots: true, rules: ["1.4.3"]},
  {key: "keys", label: "Keyboard", about: "Can every control take focus?", who: "people who cannot touch",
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
                     verdict: "no problem found", summary: "all good", cost_usd: 0, facts: {}, findings: []},
    keys: {module: "keys", label: "Keyboard", walk: "light", run: "", at: "", verdict: "not checked",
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
  for (const text of [`<a href="#">← Back to the list</a>`, "Save an article", "What happened", "Who could do this?",
                      "Blind people", "blocked at step 2 (Home): no name",
                      "People who need big text · dark", "Something new", "all good",
                      "tone-stop", "tone-warn", "tone-ok", "Run more modules on this journey",
                      "Checked by Screen reader, replayed"])
    assert.ok(html.includes(text), `missing: ${text}`);
  // one line per group of people, the ones that need attention first
  const glance = html.slice(html.indexOf('class="glance"'), html.indexOf("</ul>", html.indexOf('class="glance"')));
  assert.ok(glance.indexOf("Blind people") < glance.indexOf("People who need big text · dark"));
  assert.ok(glance.indexOf("· dark") < glance.indexOf("Something new"));
  assert.ok(glance.indexOf("Something new") < glance.indexOf("Keyboard users"));
  assert.ok(glance.includes("has problems") && glance.includes("not tested"));
  // what each check found is folded as a whole
  assert.match(html, /<details data-key="results:a"><summary>What each check found<\/summary>/);
  // findings are counted in the line that opens them, and closed until asked for
  assert.match(html, /<details data-key="result:a:reader"><summary>The screen reader loses its place \(1\) · A button is too small to tap easily \(1\)<\/summary>/);
  assert.match(html, /<h4>lost <small>blocks<\/small><\/h4>.*<b>step 2 · Home<\/b>: nothing mentions &lt;b&gt;tabs&lt;\/b&gt;/s);
  assert.match(html, /<h4>may look <small>a place to look<\/small><\/h4>/);
  assert.ok(html.includes("a button with no &lt;name&gt;"));
  assert.ok(html.includes("steps: 2") && html.includes("model cost $0.12") && html.includes("Judged on the light walk"));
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
  // an iOS app's command says so: without it the command would run on the Android one
  const ios = {...s, app: {...s.app, platform: "ios"}};
  assert.equal(buildCommand(ios, new Set(["keys"]), "", ""), "journey build demo --platform ios --with keys");
  assert.equal(buildCommand({...s, app: {...s.app, platform: "android"}}, new Set(["keys"]), "", ""),
               "journey build demo --with keys");
  const panel = builderPanel(s, {picks: new Set(["keys"]), value: "de"}, "a");
  assert.match(panel, /data-pick="keys" checked/);
  assert.match(panel, /data-pick="reader">/);
  assert.match(panel, /data-pickvalue size="6" value="de"/);
  assert.ok(panel.includes("journey build demo --with keys --journey a"));
  assert.ok(panel.includes("it starts nothing"));
  // three short groups by what running them takes; one line about each module
  const order = ["Quick: judged from the walk you already have", "Needs a second pass on the emulator", "Only when you ask for it"];
  assert.deepEqual(order.map(t => panel.indexOf(t)).map((at, i, all) => at > (all[i - 1] ?? -1)), [true, true, true]);
  assert.ok(panel.indexOf(`data-pick="colours:dark"`) > panel.indexOf(order[1]));
  assert.ok(panel.indexOf(`data-pick="localization"`) > panel.indexOf(order[2]));
  assert.match(panel, /title="For blind people"/);          // who it helps: there for whoever hovers
  assert.doesNotMatch(panel, /Walk: light|judged in code/);
  assert.ok(!/<form|method=|fetch\(/.test(panel), "nothing in the panel can send anything");
  assert.match(builderPanel(s, {picks: new Set(), value: ""}, ""), /tick at least one module.*disabled/);
  // opened from one run of the list of runs, the way back is to that run
  assert.ok(journeyPage(s, "a", false, {...OPEN, back: "#run/walk%3Alight%2Fr2"}).includes(`<a href="#run/walk%3Alight%2Fr2">← Back to the list</a>`));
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
  const html = resultBlock("x", {verdict: "no problem found", summary: "all good", findings: [], facts: {steps: 3}});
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
  // one tile says how many rules have issues, and leads to them
  assert.match(tiles(s, 0), /<small>Rules with issues<\/small><b>2<\/b><span><a class="link" href="#issues">see them<\/a>/);
  assert.doesNotMatch(tiles(state([journey("a", "completed")], {results: null}), 0), /issues/);
});

test("issues, not findings: one row per kind of problem, with the journeys it was found in", () => {
  const same = {kind: "unlabeled", severity: "minor", where: "Home", detail: "a button with no <name>"};
  const results = {journeys: {
    a: {name: "Save an article", results: {reader: {label: "Screen reader", verdict: "fails", findings: [
      same, {...same, where: "Saved"}, {kind: "lost", severity: "blocks", where: "Home", detail: "nothing says tabs"}]}}},
    b: {name: "Search", results: {reader: {label: "Screen reader", verdict: "fails", findings: [
      same, {kind: "unlabeled", severity: "serious", where: "Search", detail: "an icon with no name"}]},
      "colours:dark": {label: "Colours (dark)", verdict: "check", findings: [
        {kind: "unlabeled", severity: "hint", where: "Search", detail: "not the reader's"}]}}}}};
  const rows = issues(results);
  assert.deepEqual(rows.map(r => [r.pick, r.kind, r.severity, r.journeys.length, r.findings]), [
    ["reader", "lost", "blocks", 1, 1],            // the worst first
    ["reader", "unlabeled", "minor", 2, 4],        // as bad as its findings mostly are; 4 findings, 1 issue
    ["colours:dark", "unlabeled", "hint", 1, 1]]); // another module's is another issue
  assert.deepEqual(rows.map(r => r.worse), [null, ["serious", 1], null]);    // one worse finding is not hidden
  assert.deepEqual(rows[1].examples[0], ["a button with no <name>", 2]);     // the most repeated first
  assert.deepEqual(issues(null), []);
  const s = state([journey("a", "completed")], {results});
  const html = issuesPage(s, OPEN);
  for (const text of ["<h2>Issues</h2>", "<b>3</b> kinds of problem in <b>2</b> journeys judged", `href="#scorecard"`,
                      "stops people", "A button has no name", "Found by Screen reader (unlabeled) · 1 of 4 ⚠️ serious",
                      "<b>2</b><small>journeys</small>", "a button with no &lt;name&gt;",
                      `<a href="#journey/b">Search</a>`, `<details data-key="issue:reader:unlabeled">`])
    assert.ok(html.includes(text), `missing: ${text}`);
  // grouped by who it affects; only-worth-a-look problems folded under their group
  assert.equal(issuesByPeople(s).length, 2);
  assert.ok(html.includes(`<details data-key="hints:Colours (dark)"><summary>1 thing worth a look</summary>`), html);
  assert.match(issuesPage(s, {...OPEN, open: new Set(["issue:reader:lost"])}), /data-key="issue:reader:lost" open/);
  assert.match(issuesPage(state([], {results: null}), OPEN), /No module has been run yet.*journey build demo/);
});

test("a rule held back by a module that ran in part says how far it got", () => {
  const partly = {...RESULTS, scorecard: {...RESULTS.scorecard, rows: [
    {id: "2.2.2", name: "Pause, Stop, Hide", level: "A", means: "motion can be paused", status: "not checked", findings: 0, journeys: 0,
     examples: [], covered_by: ["motion"], why: "motion: 41 of 42 <journeys>"},
    {id: "2.1.1", name: "Keyboard", level: "A", means: "keys work", status: "not checked", findings: 0, journeys: 0, examples: [], covered_by: ["keys"], why: ""}]}};
  const html = scorecardPage(state([journey("a", "completed")], {results: partly, modules: MODULES}), OPEN);
  assert.ok(html.includes("motion: 41 of 42 &lt;journeys&gt;"));     // the reason, escaped
  assert.ok(!html.includes("run: motion"));                           // it did run
  assert.ok(html.includes("run: keys"));                              // this one never did
});

test("the issues page groups the walks that stopped short by why", () => {
  const s = state([journey("a", "partial", {name: "Plan a trip", stopped_by: "precondition",
                                             stop_note: "only offered in some regions"}),
                   journey("b", "partial", {name: "Pin a stop", stopped_by: "other",
                                            stop_note: "a dialog would not <close>"}),
                   journey("c", "completed")], {results: null});
  const html = issuesPage(s, {...OPEN, open: new Set(["stops:other"])});
  for (const text of ["<h2>Walks that stopped short</h2>", "<b>2</b> walks did not reach", "something it needs was not set up",
                      "<td>other</td>", "a dialog would not &lt;close&gt;", `<a href="#journey/a">Plan a trip</a>`])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.ok(!issuesPage(state([journey("c", "completed")], {results: null}), OPEN).includes("stopped short"));
  const page = journeyPage(s, "a", false, OPEN);
  assert.ok(page.includes("<b>What stopped it:</b> only offered in some regions"));
});

test("a rule with only something to look at is shown apart from the rules a finding breaks", () => {
  const look = {id: "1.4.11", name: "Non-text Contrast", level: "AA", means: "icons stand out", status: "to look at",
                findings: 3, journeys: 2, examples: [], covered_by: ["colours"]};
  const card = {...RESULTS.scorecard, rows: [...RESULTS.scorecard.rows, look],
                counts: {fails: 1, "to look at": 1, "no problem found": 0, "not checked": 1}};
  const s = state([journey("a", "completed")], {results: {...RESULTS, scorecard: card}});
  const html = scorecardPage(s, OPEN);
  for (const text of ["<b>1</b> to look at", "<h2>To look at</h2>", "does not by itself show the rule is broken",
                      `<span class="chip tone-warn">to look at</span> 3 in 2 journeys`])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.ok(html.indexOf("<h2>To look at</h2>") > html.indexOf("Rules with findings"));
  assert.match(tiles(s, 0), /<b>1<\/b><span><a class="link" href="#issues">see them<\/a> · 1 more to look at/);
});

test("each result says which walk it was judged on, and when that walk is out of date", () => {
  const when = new Date("2026-11-29T10:26:29Z").toLocaleString([], {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  const fresh = {verdict: "no problem found", summary: "ok", findings: [], walk: "dark", run: "20261129T102629Z",
                 judged_on: "the second pass", out_of_date: false, out_of_date_why: ""};
  // said even when nothing was found, so there is no fold to open
  // with nothing found there is nothing to open, so the walk is not named
  assert.ok(!resultBlock("colours:dark", fresh).includes("Judged on"));
  assert.ok(judgedOn(fresh).includes(`Judged on the second pass of ${when}`));
  assert.ok(!judgedOn(fresh).includes("out of date"));
  const stale = judgedOn({...fresh, out_of_date: true, out_of_date_why: "the journey was walked <again> since"});
  assert.ok(stale.includes(`<span class="stale" title="the journey was walked &lt;again&gt; since">out of date: build again</span>`), stale);
  // the server's words and anything else are escaped; a run that is no timestamp has no date
  assert.equal(judgedOn({walk: "light", run: "odd", judged_on: "the <b>light</b> walk"}),
               `<p class="fine">Judged on the &lt;b&gt;light&lt;/b&gt; walk</p>`);
  assert.equal(judgedOn({walk: "by-ear", run: "r1"}), `<p class="fine">Judged on the by-ear walk</p>`);   // an older server
  assert.equal(judgedOn({verdict: "not checked", walk: "by-ear", run: ""}), "");     // judged on no walk
});

test("issues say quietly how many of their journeys were judged on an older walk", () => {
  const f = {kind: "unlabeled", severity: "minor", where: "Home", detail: "no name"};
  const results = {out_of_date: 1, journeys: {
    a: {name: "A", results: {reader: {label: "Reader", verdict: "fails", findings: [f], out_of_date: true}}},
    b: {name: "B", results: {reader: {label: "Reader", verdict: "fails", findings: [f], out_of_date: false}}}}};
  assert.equal(issues(results)[0].stale, 1);
  const html = issuesPage(state([journey("a", "completed")], {results}), OPEN);
  assert.ok(html.includes(`<p class="fine stale">1 result is from an older walk: build again to update it.</p>`), html);
  const current = issuesPage(state([journey("a", "completed")], {results: {...results, out_of_date: 0,
    journeys: {b: results.journeys.b}}}), OPEN);
  assert.ok(!current.includes("older walk"));
});

test("numbers from a saved file are escaped too: a file journey did not write adds no markup", () => {
  const evil = `"><img src=x onerror=alert(1)>`;
  const rows = RESULTS.scorecard.rows.map((r, i) => i ? r : {...r, journeys: evil});
  const s = state([journey("a", "completed")], {results: {...RESULTS, scorecard: {...RESULTS.scorecard, rows}}, modules: MODULES});
  assert.ok(!scorecardPage(s, OPEN).includes("<img src=x"));
});
