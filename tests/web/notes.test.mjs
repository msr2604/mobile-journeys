// Your notes are shown as pages: a small, safe markdown, with nothing a note can run.
import assert from "node:assert/strict";
import { test } from "node:test";
import { markdown, notePage } from "../../src/journey/live/web/notes.js";
import { tabs } from "../../src/journey/live/web/render.js";

test("headings, lists with boxes, tables and links are drawn", () => {
  const html = markdown("# Roadmap\n\n- [x] done it\n- [ ] next\n\n| Who | Link |\n|---|---|\n| W3C | [site](https://www.w3.org/WAI/) |\n\nSome **bold** `code`.");
  assert.match(html, /<h2>Roadmap<\/h2>/);
  assert.match(html, /<li class="done">.*done it<\/li>/);
  assert.match(html, /<li class="todo">.*next<\/li>/);
  assert.match(html, /<th>Who<\/th>/);
  assert.match(html, /<a href="https:\/\/www.w3.org\/WAI\/">site<\/a>/);
  assert.match(html, /<b>bold<\/b> <code>code<\/code>/);
  assert.match(markdown("See https://a.b/c."), /<a href="https:\/\/a.b\/c">https:\/\/a.b\/c<\/a>\./);
});

test("a note cannot put markup or a script link in the page", () => {
  const html = markdown("<script>alert(1)</script>\n\n[x](javascript:alert(1)) [y](https://a.b/\"onmouseover=1)");
  assert.doesNotMatch(html, /<script/);
  assert.doesNotMatch(html, /href="javascript/);
  assert.doesNotMatch(html, /"onmouseover/);
});

test("each note is a tab, and an unknown one says where notes come from", () => {
  const bar = tabs("note:roadmap", {notes: [{name: "roadmap", title: "Roadmap"}]});
  assert.match(bar, /<a href="#note\/roadmap" aria-current="page">Roadmap<\/a>/);
  assert.match(notePage([], "nope"), /pages\//);
});
