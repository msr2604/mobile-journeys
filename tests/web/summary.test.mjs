// The top of the page answers first: who has trouble, the biggest problems, in plain words.
import assert from "node:assert/strict";
import { test } from "node:test";
import { buildsLine, groupLight, heroLine, peopleGroups, summaryTop, topProblems } from "../../src/journey/live/web/summary.js";
import { peopleIcon, peopleName, plainKind } from "../../src/journey/live/web/plain.js";
import { journey, state } from "./fixtures.mjs";

const MODULES = [
  {key: "reader", label: "Screen reader", who: "blind people"},
  {key: "by-ear", label: "Walked by ear", who: "blind people"},
  {key: "colours", label: "Colour", who: "people with low vision or who see colour differently"},
];
const bad = (kind, severity, detail) => ({kind, severity, where: "Home", detail});
const RESULTS = {journeys: {
  a: {name: "Save <it>", results: {
    reader: {label: "Screen reader", verdict: "fails", findings: [bad("unlabeled", "blocks", "a <button>")]},
    "by-ear": {label: "Walked by ear", verdict: "no problem found", findings: []},
    colours: {label: "Colour", verdict: "fails", findings: [bad("contrast", "serious", "pale")]},
    "colours:dark": {label: "Colour (dark)", verdict: "fails", findings: [bad("low_contrast_text", "serious", "pale too")]}}},
  b: {name: "Search", results: {
    reader: {label: "Screen reader", verdict: "check", findings: [bad("order_jump", "hint", "maybe")]},
    colours: {label: "Colour", verdict: "no problem found", findings: []}}}}};
const S = state([journey("a", "completed"), journey("b", "partial")], {results: RESULTS, modules: MODULES});

test("each group of people counts a journey once, by the worst of its checks", () => {
  const groups = peopleGroups(S);
  assert.deepEqual(groups.map(g => [g.name, g.fails, g.check, g.fine]),
    [["Blind people", 1, 1, 0], ["Colour-blind and low-vision people", 1, 0, 1]]);
  assert.equal(groupLight(groups[0]).words, "hard to use");
  assert.equal(groupLight({judged: 10, fails: 5, check: 0, problems: 9, blocked: 0}).words, "hard to use");
  assert.equal(groupLight({judged: 10, fails: 0, check: 1}).words, "works well");
  assert.equal(groupLight({judged: 0}).words, "not tested yet");
});

test("the biggest problems: one plain problem however many checks found it, hints left out", () => {
  const top = topProblems(S);
  assert.deepEqual(top.map(p => [p.text, p.severity, p.journeys]), [
    ["A button has no name, so a screen reader can't say what it does", "blocks", 1],
    ["Text is too pale to read easily", "serious", 1]]);            // contrast + low_contrast_text, light + dark
  assert.ok(!top.some(p => p.text.includes("jumbled")));
});

test("the summary says it in a sentence and escapes what came from outside", () => {
  assert.match(heroLine(S, peopleGroups(S)), /We tried <b>2<\/b> things people do in Demo\. <b>1<\/b> worked all the way through\. Hardest for <b>blind people/);
  const html = summaryTop(S);
  for (const text of ["Who has trouble?", "The 2 biggest problems", "a &lt;button&gt;", "Save &lt;it&gt;", `href="#issues"`])
    assert.ok(html.includes(text), `missing: ${text}`);
  assert.ok(!html.includes("<it>"));
  assert.equal(summaryTop(null), "");
});

test("plain words: a kind or group not listed keeps the module's own words", () => {
  assert.equal(plainKind("brand_new"), "brand new");
  assert.equal(peopleName("people who fly"), "People who fly");
  assert.equal(peopleIcon("people who fly"), "👤");
});

test("one problem met in every journey is one problem, not an app that is hard to use", () => {
  const banner = {label: "Motion", verdict: "fails", findings: [bad("moves", "serious", "the banner keeps moving")]};
  const journeys = Object.fromEntries([...Array(20).keys()].map(n => [`j${n}`, {name: `J${n}`, results: {reader: banner}}]));
  const [group] = peopleGroups(state([], {results: {journeys}, modules: MODULES}));
  assert.deepEqual([group.fails, group.problems], [20, 1]);
  assert.equal(groupLight(group).words, "1 problem, met in 20 journeys");
  assert.notEqual(groupLight(group).tone, "stop");
});

test("the page says which version of the app was tested, and warns when results mix two", () => {
  const on = (...builds) => state([], {modules: MODULES, results: {journeys: Object.fromEntries(
    builds.map((build, n) => [`j${n}`, {name: "J", results: {reader: {verdict: "check", findings: [], build}}}]))}});
  assert.match(buildsLine(on("1.2", "1.2")), /Tested on version 1\.2\./);
  assert.match(buildsLine(on("1.2", "1.3", "1.3")), /mix 2 versions of the app: 2 from 1\.3, 1 from 1\.2/);
  assert.match(buildsLine(on("<b>")), /&lt;b&gt;/);
  assert.equal(buildsLine(on("")), "");
});
