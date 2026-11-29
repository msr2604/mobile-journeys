import assert from "node:assert/strict";
import { test } from "node:test";
import { costRow, coverageSheet, feed, filterBar, moveLog, nowCard, viewingLine, freshnessAnnouncement, freshnessText, headline, journeyList, journeyRow, metrics, moreNumbers, phaseWords, runOptions, statusPill } from "../../src/journey/live/web/render.js";
import { journeyPage } from "../../src/journey/live/web/pages.js";
import { journey, state } from "./fixtures.mjs";

const HOSTILE = `</script><img src=x onerror=alert(1)>`;
const ui = (more = {}) => ({filter: "all", query: "", open: new Set(), closed: new Set(), ...more});

test("status is an icon and words, never colour alone", () => {
  const pill = statusPill("unverified");
  assert.match(pill, /said done, not confirmed/);
  assert.match(pill, /aria-hidden="true">\?</);
  assert.match(pill, /tone-warn/);
  assert.match(statusPill("something-new"), /something-new/);
});

test("the headline leads with one number and splits it underneath", () => {
  const s = state([journey("a", "completed"), journey("b", "partial"), journey("c", "proposed"),
                   journey("d", "out_of_scope")]);
  const html = headline(s);
  assert.match(html, /<div class="n">2 <small>of 3 journeys walked<\/small>/);
  assert.match(html, /<b>1<\/b> completed/);
  assert.match(html, /<b>1<\/b> need sign-in/);
  assert.match(headline(state([], {book: null})), /No journeys yet/);
});

test("a closed journey is one line; an open one shows the outcome and the screenshots", () => {
  const j = journey("save", "blocked", {
    name: "Save an article", stopped_by: "sign_in", outcome: "a sign-in screen", corrected: true,
    done_when: "the article is in Saved", seen_by: ["r1:purpose", "r2:gaps"],
    needs_first: "an article is open", app_note: "the app calls it <Saved>",
    shots: [{seq: 1, file: "shots/0001.png", thumb: "", screen: "Home", action: "tap Save", note: ""}],
    evidence: [{source: "https://help.demo.org/x", checked: "found", quote: "Tap the bookmark",
                page_date: "2026-05-01", platform: "android"}]});
  const s = state([j]);
  const closed = journeyRow(s, j, false, false);
  assert.match(closed, /needs sign-in: a sign-in screen/);
  assert.match(closed, /1 screen</);
  assert.doesNotMatch(closed, /class="body"/);
  assert.doesNotMatch(closed, /<img/);                      // no pictures loaded until opened
  const open = journeyRow(s, j, true, false);
  for (const text of ["a sign-in screen", "changed by the walk", "found by 2 searches",
                      "1 of 1 source confirmed", "thin evidence", `href="#journey/save"`,
                      "/thumbs/demo/android/runs/run-1/shots/0001.jpg"])
    assert.ok(open.includes(text), `missing: ${text}`);
  // the rest is on the journey's own page, not in the row
  for (const text of ["Expected steps", "Needed first", "Tap the bookmark"])
    assert.ok(!open.includes(text), `should be on the page, not the row: ${text}`);
  const page = journeyPage(s, "save", false);
  assert.match(page, /<b>Needed first:<\/b> an article is open/);
  assert.match(page, /<b>What the app showed:<\/b> the app calls it &lt;Saved&gt;/);
  for (const text of ["Expected steps", "the article is in Saved", "quote found", "Tap the bookmark"])
    assert.ok(page.includes(text), `missing on the page: ${text}`);
});

test("the list groups, filters, searches, and opens only what was asked for", () => {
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
});

test("filter chips carry their counts and which one is selected", () => {
  const js = [journey("a", "completed"), journey("b", "proposed"), journey("c", "proposed")];
  const html = filterBar(js, "todo");
  assert.match(html, /data-filter="todo" aria-pressed="true">To walk 2</);
  assert.match(html, /data-filter="all" aria-pressed="false">All 3</);
  assert.doesNotMatch(html, /role="tab"/);            // buttons that are pressed, not tabs
});

test("nothing a model or a web page wrote can break out of the page", () => {
  const j = journey("x", "completed", {
    name: HOSTILE, goal: HOSTILE, outcome: HOSTILE, check: HOSTILE, done_when: HOSTILE,
    steps: [HOSTILE], shots: [{seq: 1, file: "shots/0001.png", thumb: "", screen: HOSTILE,
                               action: HOSTILE, note: HOSTILE}],
    evidence: [{source: "https://demo.org/a", checked: "found", quote: HOSTILE,
                page_date: HOSTILE, platform: HOSTILE},
               {source: "javascript:alert(1)", checked: "found", quote: "q"}]});
  const s = state([j], {
    feed: [{at: "2026-01-01T00:00:00Z", title: HOSTILE, detail: HOSTILE, items: [HOSTILE], tone: "x"}],
    events: [{at: "2026-01-01T00:00:00Z", kind: HOSTILE, summary: HOSTILE, actor: HOSTILE}]});
  const pages = [journeyList(s, ui({open: new Set(["x"])})), feed(s, false, new Set()),
                 feed(s, true, new Set()), headline(s), metrics(s, 0),
                 coverageSheet({screens_reached: 1, screens_in_scope: 1, screen_share: 1,
                                paths_covered: 0, paths_in_scope: 0, path_share: 0,
                                reached: [HOSTILE], missed: [], covered_paths: [],
                                out_of_scope_reached: [], unknown_reached: []})];
  for (const html of pages) {
    assert.doesNotMatch(html, /<img src=x/);
    assert.doesNotMatch(html, /<\/script>/);
    assert.doesNotMatch(html, /href="javascript:/);
  }
});

test("the supporting numbers show coverage, the estimate, moves and time", () => {
  const s = state([journey("a", "completed")], {
    source: {screens: 151, paths: 329, screens_in_scope: 116, paths_in_scope: 246, screens_sign_in: 31},
    coverage: {screen_share: 0.24, screens_reached: 28, path_share: 0.1, paths_covered: 24},
    estimate: {found: 48, estimated: 55.4, once: 9, twice: 6, share: 0.87}});
  const html = metrics(s, 0);
  for (const text of ["<b>24%</b>", "28 of 116 in scope", "data-open=\"coverage\"",
                      "<b>48 of about 55</b>", "1 refused by the guard",
                      "Run time", "10 min", "30 s per move"])
    assert.ok(html.includes(text), `missing: ${text}`);
  // what few readers need is one click away, not in the row
  assert.match(html, /<details data-key="more"><summary>more numbers<\/summary>.*9 journeys were found by one search only/);
  assert.match(metrics(state([]), 0), /source not analysed/);
  assert.doesNotMatch(html, /Lessons/);
  const waiting = metrics(state([], {lessons: {to_review: 2, titles: ["Wait for the screen <b>", "x"]}}), 0);
  assert.match(waiting, /<b>2<\/b> <small>suggested changes to journey itself/);
  assert.match(metrics(state([], {lessons: {to_review: 2, titles: ["x"]}}), 0, new Set(["lessons"])),
    /<details data-key="lessons" open>/);            // a fold stays open when the page is drawn again
  const none = {...state([]), book: null, lessons: {to_review: 2, titles: ["x"]}, modules: [{key: "a"}]};
  assert.doesNotMatch(metrics(none, 0), /Lessons|Modules/);   // an app with no journeys: nothing to distract
  assert.match(waiting, /Wait for the screen &lt;b&gt;/);
  const general = metrics(state([], {lessons: {to_review: 1, titles: ["x"], items: [
    {title: "Dismiss tips <first>", confidence: "medium", reach: "seen in 1 app only so far (demo)", apps: 1,
     beyond: "any app can show a one-time tip"}]}}), 0);
  assert.match(general, /Dismiss tips &lt;first&gt; <small>\(medium confidence · seen in 1 app only so far \(demo\)\)/);
  assert.match(general, /Beyond this app: any app can show a one-time tip/);
});

test("the freshness note says what is going on in plain words", () => {
  assert.equal(freshnessText({kind: "idle", changed: 0}), "nothing running");
  assert.match(freshnessText({kind: "live", changed: 0, since: 2000, quiet: 240_000}),
    /^live · checked 2 s ago · no change for 4 min$/);
  assert.match(freshnessText({kind: "down", since: 30_000}), /not reachable \(last answer 30 s ago\)/);
});

test("the run's model cost is shown, or says it was not recorded", () => {
  const run = {moves: 260, spent: {tokens_in: 4_100_000, tokens_out: 120_000, cost_usd: 31.2, costed_moves: 260}};
  const html = costRow(run);
  for (const text of ["<b>$31.20</b>", "$0.120 per move"])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.doesNotMatch(html, /tokens|list prices/);       // the row is the total and one move
  assert.doesNotMatch(html, /from \d+ of/);
  assert.match(costRow({...run, moves: 300}), /from 260 of 300 moves/);
  assert.match(costRow({moves: 3, spent: {tokens_in: 900, tokens_out: 10, cost_usd: null, costed_moves: 0}}),
               /not recorded for this run/);
  const more = moreNumbers(state([], {run: {...run, refused: 0, missed: 0}}), 0).join(" | ");
  assert.match(more, /4\.1M tokens in · 120k out · cost at API list prices/);
  assert.equal(costRow({moves: 0, spent: null}), "");
  assert.match(metrics(state([], {run: {...run, refused: 0, missed: 0}}), 0), /Model cost/);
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

test("the run time names the time per move, and the split is one click away", () => {
  const base = state([]);
  const s = {...base, run: {...base.run, stopped: "no new journey",
                            timing: {look_s: 3.4, model_s: 7.4, act_s: 1.2, total_s: 12}}};
  const html = metrics(s, 0);
  assert.match(html, /Run time/);
  assert.match(html, /more numbers.*Each move: look 3.4 s · model 7.4 s · act 1.2 s/);
  assert.doesNotMatch(html, /no new journey/);           // already said in the header
});

test("only the filters that would show something are offered", () => {
  const js = [journey("a", "completed"), journey("b", "completed")];
  const bar = filterBar(js, "all");
  assert.match(bar, /data-filter="all"[^>]*>All 2</);
  assert.doesNotMatch(bar, /To walk 0|Needs sign-in 0/);
  assert.match(filterBar(js, "todo"), /data-filter="todo"/);   // the one in use stays, even at zero
  assert.equal(filterBar([], "all"), "");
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

test("the stage is said in plain words, and why it stopped is kept out of the way", () => {
  assert.deepEqual(phaseWords(null), {label: "No journeys yet", detail: "", why: ""});
  assert.deepEqual(phaseWords({phase: "explore", phase_detail: "walking: Save an article"}),
    {label: "Walking the app", detail: "walking: Save an article", why: ""});
  assert.deepEqual(phaseWords({phase: "explore done", phase_detail: "no new journey or screen for 123 s (rule: 120 s)"}),
    {label: "Walk finished", detail: "", why: "no new journey or screen for 123 s (rule: 120 s)"});
  assert.equal(phaseWords({phase: "something new"}).label, "something new");
});

test("a filter or a search shows what it found, even under a folded section", () => {
  const s = state([journey("search", "completed", {name: "Search and read"}),
                   journey("game", "blocked", {name: "Play the game"})]);
  const folded = new Set(["stopped", "done"]);
  assert.doesNotMatch(journeyList(s, ui({closed: folded})), /Play the game/);
  assert.match(journeyList(s, ui({closed: folded, query: "game"})), /Play the game/);
  assert.match(journeyList(s, ui({closed: folded, filter: "walked"})), /Search and read/);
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

test("the newest run is picked as the latest, so the page moves on when a newer one starts", () => {
  const runs = [{run_id: "run-2", started_at: "", moves: 3}, {run_id: "run-1", started_at: "", moves: 9}];
  const latest = runOptions(state([], {runs, run: {run_id: "run-2", is_latest: true}}));
  assert.match(latest, /<option value="" selected>Latest run/);
  assert.match(latest, /<option value="run-1">Run/);
  const earlier = runOptions(state([], {runs, run: {run_id: "run-1", is_latest: false}}));
  assert.match(earlier, /<option value="run-1" selected>/);
  assert.match(earlier, /<option value="">Latest run/);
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

test("while a command runs, the header names it and its step; the card says the rest", () => {
  const book = {phase: "explore done", phase_detail: "quiet"};
  const words = phaseWords(book, ACTIVITY);
  assert.equal(words.label, "Modules run");
  assert.equal(words.detail, "step 2 of 3: Dark walk");
  assert.equal(phaseWords(book, {...ACTIVITY, steps: [ACTIVITY.steps[1]]}).detail, "Dark walk");
  assert.equal(phaseWords(book, null).label, "Walk finished");
  assert.equal(phaseWords(book, {...ACTIVITY, state: "done"}).label, "Walk finished");   // over: the list speaks
});

const ACTIVITY = {command: "build", title: "Modules run", state: "running", outcome: "", inferred: false,
  started_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:30:00Z", ended_at: "", stop_requested: false,
  walk: "dark", steps: [
    {key: "walk:light", label: "Light walk", status: "done", started_at: "2026-01-01T00:00:00Z", ended_at: "2026-01-01T00:20:00Z", done: 30, total: 30, item: ""},
    {key: "walk:dark", label: "Dark walk", status: "now", started_at: "2026-01-01T00:20:00Z", ended_at: "", done: 10, total: 30, item: `Save ${HOSTILE}`},
    {key: "judge", label: "Modules", status: "todo", started_at: "", ended_at: "", done: 0, total: 0, item: ""}]};
const HALF_PAST = new Date("2026-01-01T00:30:00Z").getTime();

test("the card shows every step, how far the one in hand is, and what it is on", () => {
  const html = nowCard(state([], {activity: ACTIVITY}), HALF_PAST);
  assert.match(html, /<b>Modules run<\/b><span class="when">step 2 of 3 · started .* · 30 min so far<\/span>/);
  assert.match(html, /<li class="s-done">.*done: <\/span>Light walk <small>30 of 30<\/small><\/li>/);
  assert.match(html, /<li class="s-now" aria-current="step">.*now: <\/span>Dark walk <small>10 of 30<\/small><\/li>/);
  assert.match(html, /<li class="s-todo">.*to come: <\/span>Modules<\/li>/);
  assert.match(html, /role="progressbar" aria-label="Dark walk" aria-valuemin="0" aria-valuemax="30" aria-valuenow="10"/);
  assert.match(html, /<i style="width:33\.3%">/);
  assert.match(html, /Now: Save .* · about 20 min left in this step/);
  assert.ok(!html.includes("<script>") && !html.includes("<img"));   // a journey's name is text
  assert.doesNotMatch(html, /Stop requested|older version/);
  // a step that counts without an end (research) says how many so far, and draws no bar
  const research = {...ACTIVITY, steps: [{key: "research", label: "Research", status: "now", started_at: "2026-01-01T00:00:00Z", done: 38, total: 0, item: "round 3: gaps"}]};
  const found = nowCard(state([], {activity: research}), HALF_PAST);
  assert.match(found, /Research <small>38 so far<\/small>/);
  assert.doesNotMatch(found, /progressbar|step 1 of 1|left in this step/);
});

test("the card says when a stop was asked for, and when only the step in hand is known", () => {
  assert.match(nowCard(state([], {activity: {...ACTIVITY, stop_requested: true}}), HALF_PAST),
               /<b>Stop requested:<\/b> it ends after its current step/);
  const old = {...ACTIVITY, inferred: true, started_at: "", steps: [ACTIVITY.steps[1]]};
  const html = nowCard(state([], {activity: old}), HALF_PAST);
  assert.match(html, /older version of journey/);
  assert.doesNotMatch(html, /started|so far/);                     // not known: not said
});

test("a command that is over says how it ended, where it stopped and what to do", () => {
  const ended = (state_, more = {}) => nowCard(state([], {activity: {...ACTIVITY, state: state_,
    ended_at: "2026-01-01T00:30:00Z", ...more}}), HALF_PAST + 60_000);
  const done = ended("done", {steps: ACTIVITY.steps.map(s => ({...s, status: "done"}))});
  assert.match(done, /finished<\/span><b>Modules run<\/b>.*took 30 min/);
  assert.doesNotMatch(done, /again|during|<ol/);                    // one line is enough
  const paused = ended("paused", {outcome: "paused: the plan's limit was reached"});
  assert.match(paused, /paused at the plan&#39;s limit|paused at the plan's limit/);
  assert.match(paused, /during Dark walk \(10 of 30\)/);
  assert.match(paused, /the plan&#39;s limit was reached/);
  assert.match(paused, /Run the same command again later to go on/);
  const died = nowCard(state([], {activity: {...ACTIVITY, state: "died"}}), HALF_PAST + 60_000);
  assert.match(died, /stopped unexpectedly<\/span>.*during Dark walk \(10 of 30\)/);
  assert.match(died, /Run the same command again to go on/);
  assert.match(ended("stopped"), /stopped by a person/);
  // an hour on, and when nothing has run, there is no card
  assert.equal(nowCard(state([], {activity: {...ACTIVITY, state: "done", ended_at: "2026-01-01T00:30:00Z"}}),
                       HALF_PAST + 3_700_000), "");
  assert.equal(nowCard(state([], {activity: null}), HALF_PAST), "");
});

test("above the list it says which walk is shown, and offers the way back", () => {
  const runs = [{run_id: "run-2", started_at: "", moves: 3}];
  assert.equal(viewingLine(state([], {following: ""})), "");
  const live = viewingLine(state([], {runs, following: "large-text", following_live: true,
    walks: [{walk: "large-text", live: true}]}));
  assert.match(live, /Showing the <b>large text walk<\/b> for modules, live/);
  assert.match(live, /data-view="run-2">Show the whole list/);
  const past = viewingLine(state([], {runs, following: "light", following_live: false, walks: [{walk: "light", live: false}]}));
  assert.doesNotMatch(past, /, live/);
  assert.match(past, /data-view="">Show the whole list/);          // nothing live: the latest is the default
  assert.doesNotMatch(viewingLine(state([], {runs: [], following: "dark", following_live: true,
    walks: [{walk: "dark", live: true}]})), /data-view/);          // no whole list to go back to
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

test("while a walk made for modules is followed, the run picker says so first", () => {
  const runs = [{run_id: "run-2", started_at: "", moves: 3}];
  const html = runOptions(state([], {runs, following: "large-text", following_live: true,
    walks: [{walk: "large-text", live: true, updated_at: ""}], run: {run_id: "walk-run", is_latest: true}}));
  assert.match(html, /^<optgroup label="Now"><option value="" selected>large text walk, live<\/option><\/optgroup>/);
  assert.match(html, /<optgroup label="Whole list"><option value="run-2">Latest run/);   // can still be picked
});

test("every walk made for modules can be picked; the one going on is now", () => {
  const runs = [{run_id: "run-2", started_at: "", moves: 3}];
  const walks = [{walk: "dark", live: true, updated_at: ""}, {walk: "light", live: false, updated_at: ""}];
  const following = runOptions(state([], {runs, walks, following: "dark", following_live: true, run: {run_id: "w", is_latest: true}}));
  assert.match(following, /<option value="" selected>dark walk, live/);
  assert.match(following, /<optgroup label="Walks for modules"><option value="walk:light">light/);
  const picked = runOptions(state([], {runs, walks, following: "light", following_live: false, run: {run_id: "w", is_latest: true}}));
  assert.match(picked, /<option value="walk:light" selected>/);
  assert.match(picked, /<option value="">dark walk, live/);
  assert.equal(runOptions(state([], {runs: [], walks: []})), `<option value="">no runs yet</option>`);
});

test("a walk's name comes with what the walk is, wherever it is shown", () => {
  const walks_about = {"light": "The ordinary walk.", "by-ear": "Walked with no picture.",
                       "language": "The app in another language.", "dark": "In dark mode."};
  const runs = [{run_id: "run-2", started_at: "", moves: 3}];
  const shown = viewingLine(state([], {runs, walks_about, following: "by-ear", following_live: false,
    walks: [{walk: "by-ear", live: false}]}));
  assert.match(shown, /its own copy of the list\. Walked with no picture\. <button/);
  const french = viewingLine(state([], {runs, walks_about, following: "language-fr", following_live: false,
    walks: [{walk: "language-fr", live: false}]}));
  assert.match(french, /The app in another language\./);
  // in the card: under the steps, for the walk in hand; and as a hint on each walk step
  const card = nowCard(state([], {activity: ACTIVITY, walks_about}), HALF_PAST);
  assert.match(card, /<p class="nowline">Dark walk: In dark mode\.<\/p>/);
  assert.match(card, /<li class="s-done" title="The ordinary walk\.">/);
  assert.doesNotMatch(card, /<li class="s-todo" title=/);             // "Modules" is not a walk
  // in the picker: a hint on each walk
  const picker = runOptions(state([], {runs, walks_about, walks: [{walk: "light", live: false, updated_at: ""}]}));
  assert.match(picker, /<option value="walk:light" title="The ordinary walk\.">light/);
  // nobody said what it is: nothing is made up
  assert.doesNotMatch(viewingLine(state([], {runs, following: "motion", walks: [{walk: "motion", live: false}]})), /undefined/);
});
