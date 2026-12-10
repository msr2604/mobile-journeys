import assert from "node:assert/strict";
import { test } from "node:test";
import { coverageSheet, feed, freshnessAnnouncement, freshnessText, headline, journeyList, journeyRow, moreNumbers, moveLog, nowCard, numbersFold, phonePanel, runHead, runsPage, statusBadge, statusPill, tabs, tiles } from "../../src/journey/live/web/render.js";
import { journeyPage } from "../../src/journey/live/web/pages.js";
import { journey, state } from "./fixtures.mjs";

const HOSTILE = `</script><img src=x onerror=alert(1)>`;
const ui = (more = {}) => ({query: "", open: new Set(), closed: new Set(), ...more});

test("status is an icon and words, never colour alone", () => {
  const pill = statusPill("unverified");
  assert.match(pill, /said done, not confirmed/);
  assert.match(pill, /aria-hidden="true">\?</);
  assert.match(pill, /tone-warn/);
  assert.match(statusPill("something-new"), /something-new/);
  // where a heading already says it, the icon alone: the words stay for a screen reader
  const badge = statusBadge({icon: "✓", label: "completed", tone: "ok"});
  assert.match(badge, /title="completed"><span aria-hidden="true">✓<\/span><span class="sr">completed<\/span>/);
});

test("three views: now, the runs, the issues; a saved report has no list of runs", () => {
  const live = tabs("runs", {runs: 12, issues: 30, embedded: false});
  assert.match(live, /<a href="#">Now<\/a>/);
  assert.match(live, /<a href="#runs" aria-current="page">Runs <span class="count">12<\/span><\/a>/);
  assert.match(live, /<a href="#issues">Issues <span class="count">30<\/span><\/a>/);
  const report = tabs("now", {runs: 12, issues: 0, embedded: true});
  assert.match(report, /<a href="#" aria-current="page">Report<\/a>/);
  assert.doesNotMatch(report, /Runs|count/);           // and a count of zero is not shown
});

test("the headline leads with one number and splits it underneath", () => {
  const s = state([journey("a", "completed"), journey("b", "partial"), journey("c", "proposed"),
                   journey("d", "out_of_scope")]);
  const html = headline(s);
  assert.match(html, /<div class="n">2 <small>of 3 journeys walked<\/small>/);
  assert.match(html, /<b>1<\/b> completed/);
  assert.doesNotMatch(html, /need sign-in/);           // what is left out is in "More numbers"
  assert.match(headline(state([], {book: null})), /No journeys yet/);
});

test("a closed journey is a mark, a name and a count; an open one shows what happened", () => {
  const j = journey("save", "blocked", {
    name: "Save an article", stopped_by: "sign_in", outcome: "a sign-in screen", corrected: true,
    done_when: "the article is in Saved", seen_by: ["r1:purpose", "r2:gaps"],
    needs_first: "an article is open", app_note: "the app calls it <Saved>",
    conditions: [{kind: "paid_tier", detail: "only on <Pro>"}],
    shots: [{seq: 1, file: "shots/0001.png", thumb: "", screen: "Home", action: "tap Save", note: ""}],
    evidence: [{source: "https://help.demo.org/x", checked: "found", quote: "Tap the bookmark",
                page_date: "2026-05-01", platform: "android"}]});
  const s = state([j]);
  const closed = journeyRow(s, j, false, false);
  assert.match(closed, /<span class="sr">stopped at a safety limit<\/span>/);
  assert.match(closed, /<span class="name">Save an article<\/span><span class="side">1 screen</);
  for (const text of ["a sign-in screen", "goal of save", `class="body"`, "<img"])
    assert.ok(!closed.includes(text), `a closed row is short; it should not have: ${text}`);
  const open = journeyRow(s, j, true, false);
  for (const text of ["goal of save", "stopped: needs sign-in", "a sign-in screen", `href="#journey/save"`,
                      "/thumbs/demo/android/runs/run-1/shots/0001.jpg"])
    assert.ok(open.includes(text), `missing: ${text}`);
  // the rest is on the journey's own page, not in the row
  for (const text of ["Expected steps", "Needed first", "Tap the bookmark", "changed by the walk", "found by 2 searches"])
    assert.ok(!open.includes(text), `should be on the page, not the row: ${text}`);
  const page = journeyPage(s, "save", false);
  assert.match(page, /<b>Needed first:<\/b> an article is open/);
  assert.match(page, /<b>Only available under:<\/b> paid tier: only on &lt;Pro&gt;/);
  assert.match(page, /<b>What the app showed:<\/b> the app calls it &lt;Saved&gt;/);
  for (const text of ["Expected steps", "the article is in Saved", "quote found", "Tap the bookmark",
                      "changed by the walk", "found by 2 searches", "1 of 1 source confirmed", "thin evidence"])
    assert.ok(page.includes(text), `missing on the page: ${text}`);
  // a journey worth a look says why, in two words
  assert.match(journeyRow(s, journey("x", "unverified"), false, false), /<span class="side">not confirmed</);
});

test("the list groups, searches, and opens only what was asked for", () => {
  const s = state([journey("search", "completed", {name: "Search and read"}),
                   journey("tabs", "proposed", {name: "Open tabs"}),
                   journey("hide", "walking", {name: "Hide a card"})]);
  const all = journeyList(s, ui());
  assert.ok(all.indexOf("Walking now") < all.indexOf("Completed"));
  assert.ok(all.indexOf("Completed") < all.indexOf("To walk"));
  assert.equal((all.match(/class="body"/g) || []).length, 1);          // only the one walking
  const opened = journeyList(s, ui({open: new Set(["tabs"])}));
  assert.equal((opened.match(/class="body"/g) || []).length, 2);
  assert.doesNotMatch(journeyList(s, ui({closed: new Set(["done"])})), /Search and read/);
  assert.match(journeyList(s, ui({query: "tabs"})), /Open tabs/);
  assert.doesNotMatch(journeyList(s, ui({query: "tabs"})), /Search and read/);
  assert.match(journeyList(s, ui({query: "zzz"})), /No journey matches/);
  assert.match(journeyList(state([]), ui()), /No journeys yet/);
  assert.doesNotMatch(all, /data-filter/);                             // no filters: sections and a search
});

test("nothing a model or a web page wrote can break out of the page", () => {
  const j = journey("x", "walking", {
    name: HOSTILE, goal: HOSTILE, outcome: HOSTILE, check: HOSTILE, done_when: HOSTILE,
    steps: [HOSTILE], shots: [{seq: HOSTILE, file: "shots/0001.png", thumb: "", screen: HOSTILE,
                               action: HOSTILE, note: HOSTILE}],
    evidence: [{source: "https://demo.org/a", checked: "found", quote: HOSTILE,
                page_date: HOSTILE, platform: HOSTILE},
               {source: "javascript:alert(1)", checked: "found", quote: "q"}]});
  const s = state([j], {
    activity: {...ACTIVITY, title: HOSTILE},
    walks_about: {capture: HOSTILE},
    history: [{id: "r1", walk: "capture", run_id: HOSTILE, started_at: "", finished_at: "", moves: 1, journeys: 1,
               cost_usd: 1, live: false}],
    showing: "r1",
    moves: {of: "this run", count: 1, items: [{seq: 1, at: "", journey: HOSTILE, screen: HOSTILE, action: HOSTILE,
                                               outcome: HOSTILE, thinking: HOSTILE, replayed: false}]},
    lessons: {to_review: 1, titles: [HOSTILE]},
    feed: [{at: "2026-01-01T00:00:00Z", title: HOSTILE, detail: HOSTILE, items: [HOSTILE], tone: "x"}],
    events: [{at: "2026-01-01T00:00:00Z", kind: HOSTILE, summary: HOSTILE, actor: HOSTILE}]});
  const pages = [journeyList(s, ui({open: new Set(["x"])})), feed(s, false, new Set()),
                 feed(s, true, new Set()), headline(s), tiles(s, 0), numbersFold(s, 0, new Set()),
                 runHead(s, true), runsPage(s, 0), nowCard(s, HALF_PAST), moveLog(s, new Set()),
                 coverageSheet({screens_reached: 1, screens_in_scope: 1, screen_share: 1,
                                paths_covered: 0, paths_in_scope: 0, path_share: 0,
                                reached: [HOSTILE], missed: [], covered_paths: [],
                                out_of_scope_reached: [], unknown_reached: [],
                                reached_by_text: [HOSTILE]})];
  for (const html of pages) {
    assert.doesNotMatch(html, /<img src=x/);
    assert.doesNotMatch(html, /<\/script>/);
    assert.doesNotMatch(html, /href="javascript:/);
  }
  const phone = phonePanel(s, false);                  // its one <img> is the screenshot
  assert.equal((phone.match(/<img/g) || []).length, 1);
  assert.doesNotMatch(phone, /<img src=x|<\/script>/);
});

test("a few numbers are tiles; the rest is one click away", () => {
  const s = state([journey("a", "completed"), journey("b", "out_of_scope"),
                   journey("c", "completed", {origin: "explorer"})], {
    source: {screens: 151, paths: 329, screens_in_scope: 116, paths_in_scope: 246, screens_sign_in: 31,
             screens_safety: 4},
    coverage: {screen_share: 0.24, screens_reached: 28, path_share: 0.1, paths_covered: 24},
    estimate: {found: 48, estimated: 55.4, once: 9, twice: 6, share: 0.87}});
  const html = tiles(s, 0);
  assert.match(html, /<small>Screens covered<\/small><b>24%<\/b><span><button type="button" class="link" data-open="coverage">28 of 116<\/button>/);
  assert.match(html, /<small>Time<\/small><b><span id="elapsed">10 min<\/span><\/b>/);
  assert.equal((html.match(/class="tile"/g) || []).length, 2);         // no cost recorded, no modules run: no tile
  const more = moreNumbers(s, 0).join(" | ");
  for (const text of ["Paths covered: 10% (24 of 246 in scope)", "Moves: 20 · 1 refused by the guard",
                      "Each move: 30 s", "Journeys found: 48 of about 55 (estimated) · 9 found by one search only",
                      "Not counted: 1 need sign-in", "Found in the app, not by research: 1",
                      "Source: 151 screens and 329 paths in the code. Out of scope: 31 need sign-in, 4 open only past a safety limit"])
    assert.ok(more.includes(text), `missing: ${text}`);
  assert.match(numbersFold(s, 0, new Set()), /^<details data-key="more"><summary>More numbers<\/summary><ul><li>/);
  assert.match(numbersFold(s, 0, new Set(["more"])), /^<details data-key="more" open>/);   // stays open when drawn again
  assert.match(moreNumbers(state([]), 0).join(" | "), /the source is not analysed/);
  // an app with no source at all: coverage is said to be unavailable, on a tile too
  const closed = {...state([]), app: {id: "x", has_source: false}};
  assert.match(moreNumbers(closed, 0).join(" | "), /Coverage: unavailable \(no source code/);
  assert.match(tiles(closed, 0), /<small>Screens covered<\/small><b>unavailable<\/b>/);
  assert.equal(tiles({...state([]), book: null, run: null}, 0), "");
  // coverage of several walks of the app, all together, says so
  const walks = {...s, coverage: {...s.coverage, walks: 2}};
  assert.match(tiles(walks, 0), /28 of 116<\/button> · across 2 walks<\/span>/);
  assert.ok(moreNumbers(walks, 0).includes("Paths covered: 10% (24 of 246 in scope) · across 2 walks"));
  assert.equal(numbersFold({...state([]), book: null, run: null}, 0, new Set()), "");
});

test("the run's model cost is a tile; tokens and the price basis are in the fold", () => {
  const base = state([]);
  const run = {...base.run, moves: 260, refused: 0, missed: 0,
               spent: {tokens_in: 4_100_000, tokens_out: 120_000, cost_usd: 31.2, costed_moves: 260},
               timing: {look_s: 3.4, model_s: 7.4, act_s: 1.2, total_s: 12}};
  assert.match(tiles({...base, run}, 0), /<small>Model cost<\/small><b>\$31\.20<\/b>/);
  const more = moreNumbers({...base, run}, 0).join(" | ");
  assert.match(more, /Each move: 12 s \(look 3\.4 s · model 7\.4 s · act 1\.2 s\) · \$0\.120/);
  assert.match(more, /Model: 4\.1M tokens in · 120k out · cost at API list prices/);
  assert.doesNotMatch(more, /from \d+ of/);
  assert.match(moreNumbers({...base, run: {...run, moves: 300}}, 0).join(" | "), /from 260 of 300 moves/);
  const old = {...run, spent: {tokens_in: 900, tokens_out: 10, cost_usd: null, costed_moves: 0}};
  assert.doesNotMatch(tiles({...base, run: old}, 0), /Model cost/);
  assert.match(moreNumbers({...base, run: old}, 0).join(" | "), /cost not recorded for this run/);
});

test("lessons waiting for a decision are in the fold, with how widely each was seen", () => {
  const waiting = numbersFold(state([], {lessons: {to_review: 2, titles: ["Wait for the screen <b>", "x"]}}), 0, new Set());
  assert.match(waiting, /<p>2 suggested changes to journey itself:<\/p><ul><li>Wait for the screen &lt;b&gt;<\/li>/);
  const general = numbersFold(state([], {lessons: {to_review: 1, titles: ["x"], items: [
    {title: "Dismiss tips <first>", confidence: "medium", reach: "seen in 1 app only so far (demo)", apps: 1,
     beyond: "any app can show a one-time tip"}]}}), 0, new Set());
  assert.match(general, /Dismiss tips &lt;first&gt; <small>\(medium confidence · seen in 1 app only so far \(demo\)\)/);
  assert.match(general, /Beyond this app: any app can show a one-time tip/);
  const none = {...state([]), book: null, run: null, lessons: {to_review: 2, titles: ["x"]}};
  assert.equal(numbersFold(none, 0, new Set()), "");   // an app with no journeys: nothing to distract
});

test("the note beside the dot is a word while all is well, a few when it is not", () => {
  assert.equal(freshnessText({kind: "idle", changed: 0}), "");
  assert.equal(freshnessText({kind: "live", changed: 0, since: 2000, quiet: 0}), "live");
  assert.equal(freshnessText({kind: "live", changed: 0, since: 2000, quiet: 240_000}), "no change for 4 min");
  assert.equal(freshnessText({kind: "down", since: 30_000}), "server not reachable for 30 s");
  assert.equal(freshnessText({kind: "report"}), "saved report");
});

test("each count in the headline has a key in its bar colour", () => {
  const html = headline(state([journey("a", "completed"), journey("b", "unverified"),
                               journey("c", "blocked"), journey("d", "proposed")]));
  for (const k of ["completed", "look", "stopped", "todo"])
    assert.match(html, new RegExp(`<i class="key ${k}"`));
  assert.doesNotMatch(html, /<i class="key absent"/);    // a count of zero is not worth a line
  assert.doesNotMatch(html, /need sign-in|found in the app/);
  assert.match(html, /aria-label="1 completed, 1 worth a look, 1 stopped at a safety limit, 0 not in the app/);
  const fresh = headline({...state([]), book: null});
  assert.match(fresh, /<code>journey research demo<\/code>/);   // the next step, as a command
  assert.match(html, /<b>1<\/b> worth a look/);
  assert.match(html, /<b>1<\/b> stopped at a safety limit/);
  assert.match(html, /<i class="stopped" style="width:25.0%">/);
});
test("the feed shows the latest changes and folds the earlier ones", () => {
  const rows = Array.from({length: 11}, (_, i) => ({at: `2026-01-01T00:${String(i).padStart(2, "0")}:00Z`, title: `change ${i}`}));
  const html = feed(state([], {feed: rows}), false, new Set());
  assert.match(html, /<details class="earlier" data-key="earlier"><summary>3 earlier changes<\/summary>/);
  assert.ok(html.indexOf("change 10") < html.indexOf("earlier changes"));     // newest first, in view
  assert.ok(html.indexOf("change 0<") > html.indexOf("earlier changes"));      // oldest, folded
  assert.match(feed(state([], {feed: rows}), false, new Set(["earlier"])), /data-key="earlier" open/);
  assert.doesNotMatch(feed(state([], {feed: rows.slice(0, 5)}), false, new Set()), /earlier changes/);
});
test("a search shows what it found, even under a folded section", () => {
  const s = state([journey("search", "completed", {name: "Search and read"}),
                   journey("game", "blocked", {name: "Play the game"})]);
  const folded = new Set(["stopped", "done"]);
  assert.doesNotMatch(journeyList(s, ui({closed: folded})), /Play the game/);
  assert.match(journeyList(s, ui({closed: folded, query: "game"})), /Play the game/);
  // while narrowed there is nothing to fold: the section's name is a plain heading
  assert.doesNotMatch(journeyList(s, ui({closed: folded, query: "game"})), /data-section/);
});

test("a section's heading holds its button, not the other way round", () => {
  const html = journeyList(state([journey("a", "completed")]), ui());
  assert.match(html, /<h2 class="group"><button type="button" data-section="done" aria-expanded="true">Completed <span class="count">1<\/span><\/button><\/h2>/);
  assert.doesNotMatch(html, /<button[^>]*>\s*<h2/);
});

test("a journey an earlier run did not walk says so in words", () => {
  const j = journey("tabs", "proposed", {in_run: false});
  const s = state([j], {run: {run_id: "run-0", is_latest: false, moves: 1}});
  assert.match(journeyRow(s, j, false, false), /not walked in this run/);
  assert.doesNotMatch(journeyRow(state([j]), j, false, false), /not walked in this run/);
});
test("a row of the feed keeps its fold open while it grows", () => {
  const row = {since: "2026-01-01T00:00:00Z", at: "2026-01-01T00:00:05Z", title: "Research: 2 added", items: ["a", "b"]};
  const grown = {...row, at: "2026-01-01T00:00:09Z", title: "Research: 3 added", items: ["a", "b", "c"]};
  const key = "feed:2026-01-01T00:00:00Z";
  assert.ok(feed(state([], {feed: [row]}), false, new Set([key])).includes(`data-key="${key}" open`));
  assert.ok(feed(state([], {feed: [grown]}), false, new Set([key])).includes(`data-key="${key}" open`));
});

test("a screen reader hears the state when it changes, not the seconds", () => {
  assert.equal(freshnessAnnouncement({kind: "live", since: 1000}), freshnessAnnouncement({kind: "live", since: 9000}));
  assert.match(freshnessAnnouncement({kind: "live", quiet: 200000}), /nothing has changed/);
  assert.match(freshnessAnnouncement({kind: "down"}), /not reachable/);
  assert.equal(freshnessAnnouncement({kind: "idle"}), "Nothing is running.");
  assert.equal(freshnessAnnouncement({kind: "report"}), "");
});
const ACTIVITY = {command: "build", title: "Modules run", state: "running", outcome: "", inferred: false,
  started_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:30:00Z", ended_at: "", stop_requested: false,
  walk: "capture", steps: [
    {key: "walk:light", label: "Light walk", status: "done", started_at: "2026-01-01T00:00:00Z", ended_at: "2026-01-01T00:20:00Z", done: 30, total: 30, item: ""},
    {key: "walk:capture", label: "Second pass (pictures)", status: "now", started_at: "2026-01-01T00:20:00Z", ended_at: "", done: 10, total: 30, item: `Save ${HOSTILE}`},
    {key: "judge", label: "Modules", status: "todo", started_at: "", ended_at: "", done: 0, total: 0, item: ""}]};
const HALF_PAST = new Date("2026-01-01T00:30:00Z").getTime();
test("the card shows every step, how far the one in hand is, and what it is on", () => {
  const html = nowCard(state([], {activity: ACTIVITY}), HALF_PAST);
  assert.match(html, /running<\/span><b>Modules run<\/b><span class="when">30 min so far<\/span>/);
  assert.match(html, /<li class="s-done">.*done: <\/span>Light walk <small>30 of 30<\/small><\/li>/);
  assert.match(html, /<li class="s-now" aria-current="step">.*now: <\/span>Second pass \(pictures\) <small>10 of 30<\/small><\/li>/);
  assert.match(html, /<li class="s-todo">.*to come: <\/span>Modules<\/li>/);
  assert.match(html, /role="progressbar" aria-label="Second pass \(pictures\)" aria-valuemin="0" aria-valuemax="30" aria-valuenow="10"/);
  assert.match(html, /<i style="width:33\.3%">/);
  assert.match(html, /Now: Save .* · about 20 min left in this step/);
  assert.ok(!html.includes("<script>") && !html.includes("<img"));   // a journey's name is text
  assert.doesNotMatch(html, /Stop requested/);
  assert.equal((html.match(/<p class="nowline">/g) || []).length, 1);     // one line under the bar, no more
  // a step that counts without an end (research) says how many so far, and draws no bar
  const research = {...ACTIVITY, steps: [{key: "research", label: "Research", status: "now", started_at: "2026-01-01T00:00:00Z", done: 38, total: 0, item: "round 3: gaps"}]};
  const found = nowCard(state([], {activity: research}), HALF_PAST);
  assert.match(found, /Research <small>38 so far<\/small>/);
  assert.doesNotMatch(found, /progressbar|left in this step/);
  assert.match(nowCard(state([], {activity: {...ACTIVITY, stop_requested: true}}), HALF_PAST),
               /<b>Stop requested:<\/b> it ends after its current step/);
  // what a walk is, is a hint on its step; "Modules" is not a walk
  const card = nowCard(state([], {activity: ACTIVITY, walks_about: {light: "The ordinary walk.", capture: "The light route again, for pictures."}}), HALF_PAST);
  assert.match(card, /<li class="s-done" title="The ordinary walk\.">/);
  assert.doesNotMatch(card, /<li class="s-todo" title=/);
});

test("a command that is over says how it ended, where it stopped and what to do", () => {
  const ended = (state_, more = {}) => nowCard(state([], {activity: {...ACTIVITY, state: state_,
    ended_at: "2026-01-01T00:30:00Z", ...more}}), HALF_PAST + 60_000);
  const done = ended("done", {steps: ACTIVITY.steps.map(s => ({...s, status: "done"}))});
  assert.match(done, /finished<\/span><b>Modules run<\/b>.*took 30 min/);
  assert.doesNotMatch(done, /again|during|<ol/);                    // one line is enough
  const paused = ended("paused", {outcome: "paused: the plan's limit was reached"});
  assert.match(paused, /paused at the plan&#39;s limit|paused at the plan's limit/);
  assert.match(paused, /during Second pass \(pictures\) \(10 of 30\)/);
  assert.match(paused, /the plan&#39;s limit was reached/);
  assert.match(paused, /Run the same command again later to go on/);
  const died = nowCard(state([], {activity: {...ACTIVITY, state: "died"}}), HALF_PAST + 60_000);
  assert.match(died, /stopped unexpectedly<\/span>.*during Second pass \(pictures\) \(10 of 30\)/);
  assert.match(died, /Run the same command again to go on/);
  assert.match(ended("stopped"), /stopped by a person/);
  // an hour on, and when nothing has run, the card says so in three words
  const idle = nowCard(state([], {activity: {...ACTIVITY, state: "done", ended_at: "2026-01-01T00:30:00Z"}}),
                       HALF_PAST + 3_700_000);
  assert.match(idle, /idle<\/span><span class="when">Nothing is running\.<\/span>/);
  assert.equal(nowCard(state([], {activity: null}), HALF_PAST), idle);
});

test("while a journey is walked, the phone's latest screen and the last moves are shown", () => {
  const walking = journey("hide", "walking", {name: "Hide a card", shots: [
    {seq: 1, file: "shots/0001.png", thumb: "", screen: "Home", action: "tap", note: ""},
    {seq: 2, file: "shots/0002.png", thumb: "", screen: "Card menu", action: "tap Hide", note: ""}]});
  const move = (seq, journey_, action, more = {}) => ({seq, at: "", journey: journey_, screen: "", action,
    outcome: "", thinking: "", replayed: false, ...more});
  const moves = {of: "this run", count: 7, items: [
    move(1, "Search", "another journey's move"), move(2, "Hide a card", "one"), move(3, "Hide a card", "two"),
    move(4, "Hide a card", "three"), move(5, "Hide a card", "four", {replayed: true}),
    move(6, "Hide a card", "five", {outcome: "the menu opened"})]};
  const s = state([journey("a", "completed"), walking], {activity: ACTIVITY, moves});
  const html = phonePanel(s, false);
  assert.match(html, /^<button type="button" class="shot" data-journey="hide" data-index="1" aria-label="Latest screenshot: Card menu">/);
  assert.match(html, /src="\/files\/demo\/android\/runs\/run-1\/shots\/0002\.png"/);        // full size
  assert.match(html, /<h2>On the phone<\/h2><b>Hide a card<\/b><small>Card menu<\/small>/);
  assert.equal((html.match(/<li>/g) || []).length, 4);                 // the last four, newest first
  assert.ok(html.indexOf("five") < html.indexOf("four") && html.indexOf("four") < html.indexOf("two"));
  assert.ok(!html.includes(">one") && !html.includes("another journey"));
  assert.match(html, /five <small>→ the menu opened<\/small>/);
  assert.match(html, /<span class="tag">replayed<\/span> four/);
  // nothing running, or no journey being walked: no panel
  assert.equal(phonePanel(state([walking], {activity: {...ACTIVITY, state: "done"}, moves}), false), "");
  assert.equal(phonePanel(state([journey("a", "completed")], {activity: ACTIVITY, moves}), false), "");
  assert.equal(phonePanel(state([walking], {activity: null}), false), "");
});

const HISTORY = [
  {id: "walk:capture/r3", walk: "capture", run_id: "r3", started_at: "2026-01-01T02:00:00Z", finished_at: "",
   stopped: "", moves: 20, journeys: 1, cost_usd: 0.56, live: true},
  {id: "walk:by-ear/r2", walk: "by-ear", run_id: "r2", started_at: "2026-01-01T01:00:00Z",
   finished_at: "2026-01-01T01:05:00Z", stopped: "", moves: 31, journeys: 3, cost_usd: null, live: false},
  {id: "r1", walk: "", run_id: "r1", started_at: "2026-01-01T00:00:00Z", finished_at: "2026-01-01T00:34:00Z",
   stopped: "", moves: 279, journeys: 42, cost_usd: 14.39, live: false},
  {id: "r0", walk: "", run_id: "r0", started_at: "", finished_at: "", stopped: "", moves: 1, journeys: 0,
   cost_usd: null, live: false}];
const ABOUT = {capture: "The saved route again, keeping each screen.", "by-ear": "Walked with no picture."};

test("every run so far is one row: what it was, how much it did, how it stands", () => {
  const html = runsPage(state([], {history: HISTORY, walks_about: ABOUT}), new Date("2026-01-01T02:10:00Z").getTime());
  const rows = html.split(`<a class="runrow"`).slice(1);
  assert.equal(rows.length, 4);
  assert.match(rows[0], /^ href="#run\/walk%3Acapture%2Fr3" title="The saved route again, keeping each screen\.">/);
  assert.match(rows[0], /<span class="sr">running<\/span><\/span><b>Second pass<\/b>/);
  assert.match(rows[0], /1 journey · 20 moves · 10 min · \$0\.56/);          // still going: its time so far
  assert.match(rows[1], /<span class="sr">finished<\/span><\/span><b>By ear walk<\/b>/);
  assert.match(rows[1], /3 journeys · 31 moves · 5 min</);                  // no cost recorded: none shown
  assert.match(rows[2], /^ href="#run\/r1">.*<b>Full run<\/b>.*42 journeys · 279 moves · 34 min · \$14\.39/);
  assert.match(rows[3], /<span class="sr">did not finish<\/span>.*<span class="when">r0<\/span>.*0 journeys · 1 move</);
  assert.match(runsPage(state([], {history: []}), 0), /No runs yet/);
});

test("above the numbers it says which run they are of, and how it stands", () => {
  const s = more => state([], {history: HISTORY, walks_about: ABOUT, ...more});
  const latest = runHead(s({showing: "r1"}), false);
  assert.match(latest, /^<b>Latest full run<\/b><span>.+<\/span><span class="status tone-ok">.*finished<\/span>$/);
  // opened from the list of runs: named for what it is, with the way back
  const picked = runHead(s({showing: "r1"}), true);
  assert.match(picked, /^<a class="link" href="#runs">← All runs<\/a><b>Full run<\/b>/);
  // a walk made for modules says what it is, in one sentence
  const live = runHead(s({showing: "walk:capture/r3"}), false);
  assert.match(live, /^<b>Second pass<\/b>.*running<\/span><small class="about">The saved route again, keeping each screen\.<\/small>$/);
  assert.doesNotMatch(runHead(s({showing: "walk:by-ear/r2", walks_about: {}}), true), /about|undefined/);
  assert.equal(runHead(s({showing: "gone"}), false), "");
  assert.equal(runHead(state([]), false), "");
});

test("the log's moves view says what the agent did, newest first, and why on request", () => {
  const moves = {of: "the light walk", count: 120, items: [
    {seq: 7, at: "2026-01-01T00:00:01Z", journey: "Search", screen: "Home", action: 'tap "Search"', outcome: "opened search", thinking: "the search icon", replayed: false},
    {seq: 8, at: "2026-01-01T00:00:09Z", journey: "Search", screen: "Search", action: `type "${HOSTILE}"`, outcome: "", thinking: "", replayed: true}]};
  const html = moveLog(state([], {moves}), new Set());
  assert.match(html, /120 moves in the light walk; the latest 2, newest first/);
  assert.ok(html.indexOf("#8") < html.indexOf("#7"));                   // newest first
  assert.equal((html.match(/class="movehead"/g) || []).length, 1);     // the journey named once
  assert.match(html, /tap &quot;Search&quot; → opened search/);
  assert.match(html, /<span class="tag">replayed<\/span>/);
  assert.match(html, /<details data-key="move:the light walk:7"><summary>why<\/summary>/);
  assert.ok(!html.includes("<script>") && !html.includes("<img"));
  assert.match(moveLog(state([], {moves: null}), new Set()), /No moves yet/);
});

test("a run that did not finish does not say it has been running ever since", () => {
  const run = {run_id: "r0", started_at: "2026-01-01T00:00:00Z", finished_at: "", moves: 4};
  const history = [{id: "r0", walk: "", run_id: "r0", started_at: run.started_at, finished_at: "", live: false}];
  const html = tiles(state([], {run, history, showing: "r0"}), new Date("2026-01-05T00:00:00Z").getTime());
  assert.match(html, /<small>Time<\/small><b>not known<\/b><span>it did not finish/);
  assert.doesNotMatch(html, /Running for/);
});

test("how long a read of the phone's screen takes is one line, with a word when it is slow", () => {
  const base = state([]);
  const line = run => moreNumbers({...base, run: {...base.run, moves: 3, refused: 0, missed: 0, ...run}}, 0)
    .find(l => l.startsWith("Reading the screen")) || "";
  assert.equal(line({screen_reads: {median_s: 0.8, p90_s: 1.4, reads: 120}}),
    "Reading the screen: 0.8 s a read (slowest 1 in 10: 1.4 s, 120 reads)");
  assert.match(line({screen_reads: {median_s: 5.6, p90_s: 7.1, reads: 300}}), /5\.6 s a read .* · slow: something else may be keeping this computer busy/);
  assert.equal(line({screen_reads: null}), "");                 // a run from before reads were timed
});

test("putting the app back before each journey is one line, and so is having no way to", () => {
  const base = state([]);
  const lines = run => moreNumbers({...base, run: {...base.run, moves: 3, refused: 0, missed: 0, ...run}}, 0);
  assert.ok(lines({extra: {restores: {count: 4, seconds: 50}}})            // a run from before
    .includes("Each journey starts from the snapshot: loaded 4 times again, 12.5 s each"));
  assert.ok(lines({extra: {restores: {kind: "snapshot", count: 4, seconds: 50}}})
    .includes("Each journey starts from the snapshot: loaded 4 times again, 12.5 s each"));
  assert.ok(lines({extra: {restores: {kind: "clear", count: 2, seconds: 3}}})
    .includes("Each journey starts from the app's data cleared: 2 times, 1.5 s each · settings outside onboarding are not restored"));
  assert.ok(lines({extra: {not_fresh: "no reset: settings may carry between journeys"}})
    .includes("No reset: settings may carry between journeys"));
  assert.ok(!lines({extra: {restores: {count: 0, seconds: 0}}}).some(l => l.includes("snapshot")));
  assert.ok(!lines({}).some(l => l.includes("snapshot")));        // a run from before
});
