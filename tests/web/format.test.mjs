import assert from "node:assert/strict";
import { test } from "node:test";
import { esc, pct, plural, runStarted, span, webAddress } from "../../src/journey/live/web/format.js";

test("text from a model can never become markup", () => {
  assert.equal(esc(`<img src=x onerror="alert('x')">`),
    "&lt;img src=x onerror=&quot;alert(&#39;x&#39;)&quot;&gt;");
  assert.equal(esc(null), "");
  assert.equal(esc(7), "7");
});

test("lengths of time read in the largest sensible unit", () => {
  assert.equal(span(45_000), "45 s");
  assert.equal(span(12 * 60_000), "12 min");
  assert.equal(span(125 * 60_000), "2 h 5 min");
  assert.equal(span(-5), "0 s");
});

test("shares and counts", () => {
  assert.equal(pct(0.236), "24%");
  assert.equal(pct(undefined), "0%");
  assert.equal(plural(1, "search", "searches"), "1 search");
  assert.equal(plural(3, "search", "searches"), "3 searches");
  assert.equal(plural(2, "source"), "2 sources");
});

test("only http and https addresses count as links", () => {
  assert.equal(webAddress("https://help.demo.org/a").hostname, "help.demo.org");
  assert.equal(webAddress("javascript:alert(1)"), null);
  assert.equal(webAddress("https://support.example.com (Help Center)"), null);
  assert.equal(webAddress("not a link"), null);
});

test("a run's id is when it began, in UTC", () => {
  assert.equal(runStarted("20261129T102629Z"), "2026-11-29T10:26:29Z");
  for (const odd of ["", null, "run-1", "20261129T102629Z/x", "<b>"]) assert.equal(runStarted(odd), "");
});
