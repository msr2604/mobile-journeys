// The page itself: fetch the state, hand it to the renderers, react to clicks and keys.
// All the thinking is in model.js and render.js; this file only touches the DOM.
import { esc, span } from "./format.js";
import { isRunning, journeysOf, shotUrl, looksOf, freshness, showsNow, timing, afterCheck } from "./model.js";
import { headline, tiles, numbersFold, runHead, tabs, journeyList, phonePanel, runsPage, feed, moveLog, nowCard, coverageSheet, freshnessText, freshnessAnnouncement, problemText } from "./render.js";
import { buildCommand, buildPage, issues, issuesPage, journeyPage, scorecardPage } from "./pages.js";
import { notePage } from "./notes.js";
import { summaryTop } from "./summary.js";

// While a stage is running the page checks every 2 s. With nothing running it only needs
// to notice a run starting, so it checks every 15 s, and not at all while the tab is hidden.
const POLL_MS = 2000, IDLE_POLL_MS = 15000;
const STALE_MS = 180000;                     // no change for 3 minutes while running = stale
const $ = id => document.getElementById(id);

let state = null;            // the picture being shown
let load = null;             // what the last check of the server brought (model.js, afterCheck)
let etag = "";               // its fingerprint, sent back so unchanged answers are empty
let checkedAt = 0, reachable = true, timer = 0;
let notes = [];            // your own notes (workspace/pages/*.md), as extra tabs
let picked = "";             // the run opened from the list of runs; "" for what is going on now
const LOG_VIEWS = ["moves", "changes", "events"];
let logView = LOG_VIEWS.includes(remember("journey.log", "moves")) ? remember("journey.log", "moves") : "moves";
const ui = {query: "", open: new Set(), closed: new Set(["stopped", "locked"])};
const openGroups = new Set();
// the builder's ticks, which folds are open, and the way back from a journey's page
const build = {picks: new Set(), value: "", open: openGroups, back: "#"};
const view = {journey: "", index: 0, look: ""};   // look: "" the walk's own, or "dark"...

function remember(key, fallback) {
  try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
}
function keep(key, value) {
  try { localStorage.setItem(key, value); } catch { /* private mode: nothing to keep */ }
}

// How to find an element again after its region was drawn anew: by id, by the fold it
// opens, by its data-* attributes, or by where it links to. "" when it has none of those.
function selectorFor(el) {
  if (!el || el === document.body || !el.tagName) return "";
  if (el.id) return "#" + CSS.escape(el.id);
  const fold = el.tagName === "SUMMARY" && el.parentElement && el.parentElement.dataset.key;
  if (fold) return `details[data-key="${CSS.escape(fold)}"] > summary`;
  const data = Object.entries(el.dataset).filter(([name]) => name !== "html").map(([name, value]) =>
    `[data-${name.replace(/[A-Z]/g, c => "-" + c.toLowerCase())}="${CSS.escape(value)}"]`);
  if (data.length) return el.tagName.toLowerCase() + data.join("");
  const href = el.tagName === "A" && el.getAttribute("href");
  return href ? `a[href="${CSS.escape(href)}"]` : "";
}

// Replace a region's HTML only when it changed, so the page does not flicker. When it does
// change, whoever was using the keyboard inside it stays where they were: the same control
// in the new HTML gets the focus (and a text field its caret).
function put(id, html) {
  const el = $(id);
  if (el.dataset.html === html) return false;
  const active = document.activeElement;
  const again = active && el.contains(active) ? selectorFor(active) : "";
  const caret = again && typeof active.selectionStart === "number" ? [active.selectionStart, active.selectionEnd] : null;
  el.innerHTML = html;
  el.dataset.html = html;
  const same = again && el.querySelector(again);
  if (same) {
    same.focus({preventScroll: true});
    if (caret && same.setSelectionRange) { try { same.setSelectionRange(...caret); } catch { /* not a text field */ } }
  }
  return true;
}

// Something went wrong that the person should know about; "" clears it. The same words
// are not set again: the note is an alert, and a screen reader would read it out each time.
function problem(text) {
  if ($("problem").textContent === text) return;
  $("problem").textContent = text;
  $("problem").hidden = !text;
}

function renderList() {
  const box = $("journeys");
  const scroll = new Map([...box.querySelectorAll(".journey.open")].map(
    el => [el.dataset.id, el.querySelector(".strip")?.scrollLeft || 0]));
  if (!put("journeys", journeyList(state, ui, !!EMBEDDED))) return;
  for (const el of box.querySelectorAll(".journey.open")) {
    const strip = el.querySelector(".strip");
    if (!strip) continue;
    strip.scrollLeft = el.classList.contains("walking") ? strip.scrollWidth
                                                        : scroll.get(el.dataset.id) || 0;
  }
}

// What the address asks for. No hash: what is going on now. #run/ID: one run from the list
// of runs. Else a full page: the runs, the issues, one journey, the builder, the scorecard.
// A full page says nothing about the run, so the run that was showing stays.
const PAGES = ["runs", "issues", "build", "scorecard"];
function route() {
  const hash = location.hash.replace(/^#/, "");
  if (PAGES.includes(hash)) return {page: hash};
  if (hash.startsWith("note/") && !EMBEDDED) {
    try { return {page: "note", id: decodeURIComponent(hash.slice(5))}; }
    catch { return {page: "note", id: ""}; }
  }
  if (hash.startsWith("journey/")) {
    try { return {page: "journey", id: decodeURIComponent(hash.slice(8))}; }
    catch { return {page: "journey", id: ""}; }          // a mangled address: "not on the list"
  }
  if (hash.startsWith("run/") && !EMBEDDED) {
    try { return {page: "", run: decodeURIComponent(hash.slice(4))}; }
    catch { return {page: "", run: ""}; }
  }
  return {page: "", run: ""};
}

// Take the run the address names. True when that is another run than the one showing.
function takeRun() {
  const where = route();
  if (!("run" in where) || where.run === picked) return false;
  picked = where.run;
  $("rundetails").open = !!picked;
  build.back = picked ? `#run/${encodeURIComponent(picked)}` : "#";
  return true;
}

function tabAt(where) {
  if (where.page === "runs" || (!where.page && picked)) return "runs";
  if (where.page === "journey") return "";
  if (where.page === "note") return "note:" + where.id;
  return where.page ? "issues" : "now";
}

// The view in words, for the window's title: a screen reader says it when the view changes.
function viewName(where) {
  if (where.page === "journey") {
    const j = journeysOf(state).find(x => x.id === where.id);
    return j ? j.name : "Journey";
  }
  if (where.page === "note") {
    const n = notes.find(x => x.name === where.id);
    return n ? n.title : "Note";
  }
  return {runs: "Runs", issues: "Issues", build: "Modules", scorecard: "Scorecard"}[where.page]
    || (picked ? "A run" : "Now");
}

function renderPage() {
  const where = route(), main = document.querySelector("main");
  main.classList.toggle("onpage", !!where.page);
  $("page").hidden = !where.page;
  document.title = `${viewName(where)} · ${state.app ? state.app.name : ""} · journey`;
  put("tabs", tabs(tabAt(where), {runs: (state.history || []).length,
                                  issues: issues(state.results).length, embedded: !!EMBEDDED,
                                  notes: EMBEDDED ? [] : notes}));
  if (!where.page) return false;
  put("page", where.page === "runs" ? runsPage(state, Date.now())
            : where.page === "issues" ? issuesPage(state, build)
            : where.page === "scorecard" ? scorecardPage(state, build)
            : where.page === "build" ? buildPage(state, build)
            : where.page === "note" ? notePage(notes, where.id)
            : journeyPage(state, where.id, !!EMBEDDED, build));
  return true;
}

function tick() {            // every second: freshness and the running clock, nothing else
  if (!state) return;
  const f = freshness(state, Date.now(), checkedAt, reachable, !!EMBEDDED, STALE_MS, load ? load.goodAt : 0);
  $("dot").className = "dot" + (f.dot ? " " + f.dot : "");
  $("fresh").textContent = freshnessText(f);
  $("fresh").className = f.tone;
  showNow();                                   // its "so far" and "left" move with the clock
  const say = freshnessAnnouncement(f);        // read out only when the state changes
  if ($("announce").textContent !== say) $("announce").textContent = say;
  const t = timing(state, Date.now()), clock = $("elapsed");
  if (clock && t && t.going) clock.textContent = span(t.elapsedMs);   // only a run being made
}

// What is running, and what the phone shows: only in the view of what is going on now.
function showNow() {
  const live = !EMBEDDED && !picked;
  const html = live ? nowCard(state, Date.now()) : "";
  put("now", html);
  $("now").hidden = !html;
  const a = showsNow(state.activity, Date.now()) ? state.activity : null;     // else: idle
  $("now").className = "now" + (!a ? "" : a.state === "running" ? " running" : a.state === "done" ? "" : " bad");
  const phone = live ? phonePanel(state, false) : "";
  put("phone", phone);
  $("phone").hidden = !phone;
}

function render() {
  // the answer first; the run's own numbers are folded under it (open for a run picked
  // from the list: there they are the answer)
  put("summary", picked ? "" : summaryTop(state));
  $("listhead").hidden = !journeysOf(state).length;
  put("runhead", runHead(state, !!picked));
  put("headline", headline(state));
  put("tiles", tiles(state, Date.now()));
  put("numbers", numbersFold(state, Date.now(), openGroups));
  $("search").hidden = journeysOf(state).length < 8;
  renderPage();
  renderList();
  put("events", logView === "moves" ? moveLog(state, openGroups) : feed(state, logView === "events", openGroups));
  for (const b of document.querySelectorAll("[data-log]")) b.setAttribute("aria-pressed", String(b.dataset.log === logView));
  tick();
  if ($("viewer").classList.contains("open")) showShot();
}

// ---- screenshot viewer: arrows step through one journey's strip --------------------------
function showShot() {
  const j = journeysOf(state).find(x => x.id === view.journey);
  if (!j || !(j.shots || []).length) return closeOverlays();
  view.index = Math.min(Math.max(view.index, 0), j.shots.length - 1);
  const s = j.shots[view.index], img = $("viewer").querySelector("img");
  const looks = looksOf(s);
  if (!looks.includes(view.look)) view.look = "";    // this screen was not kept that way
  const url = shotUrl(state, j, s, false, !!EMBEDDED, view.look);
  if (img.dataset.src !== url) { img.src = url; img.dataset.src = url; img.alt = s.screen; }
  put("looks", looks.length ? ["", ...looks].map(name =>
    `<button type="button" data-look="${esc(name)}" aria-pressed="${name === view.look}">` +
    `${name ? esc(name.replace(/[-=]/g, " ")) : "light"}</button>`).join("") : "");
  $("vtitle").textContent = `${j.name} · ${view.index + 1} of ${j.shots.length}`;
  $("vsub").textContent = `${s.screen} → ${s.action}` + (s.note ? ` · ${s.note}` : "");
  const at = document.activeElement;           // a button that is switched off loses the focus
  $("prev").disabled = view.index === 0;
  $("next").disabled = view.index === j.shots.length - 1;
  if (at && at.disabled) (at === $("prev") && !$("next").disabled ? $("next")
    : at === $("next") && !$("prev").disabled ? $("prev") : $("viewer").querySelector("[data-close]")).focus();
  const ahead = j.shots[view.index + 1];
  if (ahead) new Image().src = shotUrl(state, j, ahead, false, !!EMBEDDED);   // ready in advance
  openOverlay($("viewer"));
}

// An overlay takes the focus when it opens, keeps it while it is open (Tab goes round
// inside it), and gives it back to whatever opened it when it closes.
let opener = "";
function openOverlay(box) {
  if (box.classList.contains("open")) return;
  opener = selectorFor(document.activeElement);
  box.classList.add("open");
  (box.querySelector(".sheet") || box.querySelector("[data-close]")).focus();   // a sheet scrolls by keys
}
function closeOverlays() {
  const wasOpen = document.querySelector(".overlay.open");
  document.querySelectorAll(".overlay").forEach(o => o.classList.remove("open"));
  const back = wasOpen && opener && document.querySelector(opener);
  if (back) back.focus();
  opener = "";
}
function keepFocusIn(box, e) {
  const stops = [...box.querySelectorAll("button:not([disabled]), a[href], [tabindex=\"0\"]")];
  if (!stops.length) return;
  const first = stops[0], last = stops[stops.length - 1], at = document.activeElement;
  if (!box.contains(at) || (!e.shiftKey && at === last)) { e.preventDefault(); first.focus(); }
  else if (e.shiftKey && at === first) { e.preventDefault(); last.focus(); }
}

// ---- events ---------------------------------------------------------------------------
document.addEventListener("toggle", e => {
  const key = e.target.dataset && e.target.dataset.key;
  if (key) e.target.open ? openGroups.add(key) : openGroups.delete(key);
}, true);

document.addEventListener("click", e => {
  const hit = selector => e.target.closest(selector);
  const flip = (set, key) => (set.has(key) ? set.delete(key) : set.add(key));
  let el;
  if ((el = hit("[data-log]"))) { logView = el.dataset.log; keep("journey.log", logView); if (state) render(); }
  else if (e.target.id === "prev") { view.index -= 1; showShot(); }
  else if (e.target.id === "next") { view.index += 1; showShot(); }
  else if ((el = hit(".shot"))) { view.journey = el.dataset.journey; view.index = +el.dataset.index; showShot(); }
  else if ((el = hit("[data-look]"))) { view.look = el.dataset.look; showShot(); }
  else if ((el = hit("[data-copy]"))) copyText($(el.dataset.copy), el);
  else if ((el = hit("[data-toggle]"))) { flip(ui.open, el.dataset.toggle); renderList(); }
  else if ((el = hit("[data-section]"))) { flip(ui.closed, el.dataset.section); renderList(); }
  else if (hit("[data-open=coverage]") && state.coverage) {
    $("covsheet").innerHTML = coverageSheet(state.coverage);
    openOverlay($("coverage"));
  } else if (hit("[data-close]") || e.target.classList.contains("overlay")) closeOverlays();
});

// The builder only writes a command to copy: ticking a module starts nothing.
function copyText(source, button) {
  if (!source || !navigator.clipboard) return;
  navigator.clipboard.writeText(source.textContent).then(() => {
    button.textContent = "Copied";
    setTimeout(() => { button.textContent = "Copy"; }, 1500);
  }, () => {});
}
function pickChanged(target) {
  const box = target.closest(".builder");
  if (!box) return;
  if (target.dataset.pick) target.checked ? build.picks.add(target.dataset.pick) : build.picks.delete(target.dataset.pick);
  if ("pickvalue" in target.dataset) build.value = target.value;
  const command = buildCommand(state, build.picks, build.value, box.dataset.journey);
  const out = box.querySelector("#buildcmd"), copy = box.querySelector("[data-copy]");
  out.textContent = command || "tick at least one module";
  copy.disabled = !command;
  $("page").dataset.html = "";       // the page's HTML no longer matches what was rendered
}
document.addEventListener("change", e => pickChanged(e.target));
document.addEventListener("input", e => { if ("pickvalue" in e.target.dataset) pickChanged(e.target); });

document.addEventListener("keydown", e => {
  if (e.key === "Escape") closeOverlays();
  const box = document.querySelector(".overlay.open");
  if (box && e.key === "Tab") keepFocusIn(box, e);
  if (!$("viewer").classList.contains("open")) return;
  if (e.key === "ArrowLeft") { view.index -= 1; showShot(); }
  if (e.key === "ArrowRight") { view.index += 1; showShot(); }
});

// Where each view was scrolled to when it was left, so that coming back to a list (from a
// journey's page, with Back) lands where one was, not at its top.
const scrolledTo = new Map();
let viewNow = location.hash;
window.addEventListener("scroll", () => scrolledTo.set(viewNow, window.scrollY), {passive: true});

// The view changed: put the page where it was (a list) or at its top (a full page), and
// move the focus to the new view, so a keyboard or a screen reader goes on from there and
// not from a link that is no longer shown.
function arrive() {
  viewNow = location.hash;
  const where = route();
  window.scrollTo(0, where.page ? 0 : scrolledTo.get(viewNow) || 0);
  const view = where.page ? $("page") : $("overview");
  view.focus({preventScroll: true});
}

window.addEventListener("hashchange", () => {
  closeOverlays();
  if (takeRun()) { reset(); return arrive(); } // another run: fetch it
  if (state) { renderPage(); showNow(); }
  if (route().page === "note") loadNotes();    // an edited note shows on opening it
  arrive();
});

$("search").addEventListener("input", e => { ui.query = e.target.value; if (state) renderList(); });

// ---- loading --------------------------------------------------------------------------
// What is asked of the server: this app, this platform, this run.
function asking() {
  return `app=${encodeURIComponent($("app").value)}&platform=${$("platform").value}` +
    `&run=${encodeURIComponent(picked)}`;
}

// One check of the server, as one of the outcomes `afterCheck` knows.
async function check(q) {
  let r;
  try {
    r = await fetch(`/api/state?${q}`, {headers: etag ? {"If-None-Match": etag} : {}});
  } catch (err) { return {down: err.message}; }
  const newer = r.headers.get("X-Journey-Code") === "newer";
  if (r.status === 304) return {unchanged: true, newer};          // nothing changed
  if (!r.ok) {
    let words = "";
    try { words = (await r.text()).slice(0, 400); } catch { /* cut off: the status says enough */ }
    return {failed: words, status: r.status, newer};
  }
  try {
    const fresh = await r.json();
    return {state: fresh, tag: r.headers.get("ETag") || ""};
  } catch (err) { return {failed: `its answer could not be read (${err.message})`, newer}; }
}

async function poll() {
  const q = asking();
  const outcome = await check(q);
  if (q !== asking()) return;    // another app or run was picked meanwhile: a late answer
  //                                must not replace its picture
  load = afterCheck(load, outcome, Date.now());
  reachable = !load.down; checkedAt = load.checkedAt;
  // a failed check keeps the picture that is shown, marked as old, and says why
  document.querySelector("main").classList.toggle("old", !!load.error);
  if (!outcome.state) { problem(problemText(load)); return tick(); }
  etag = outcome.tag;
  state = outcome.state;
  try {
    render();
    problem(problemText(load));
  } catch (err) {              // say so and keep checking: one picture that cannot be drawn
    console.error(err);        // must not end the updates while the page still says "live"
    etag = "";
    problem(`The latest data could not be shown (${err.message}). Still checking; reload the page if this stays.`);
  }
}

let loops = 0;                               // which call of loop() is the latest

async function loop() {                      // one check, then schedule the next
  if (EMBEDDED) return;                      // a saved report has no server to ask
  const mine = ++loops;
  clearTimeout(timer);
  try {
    if (!document.hidden) await poll();
  } finally {
    // a call that came while this one waited (another app or run picked, the tab shown
    // again) schedules the next check itself: only the latest one does, so the page never
    // runs two chains of checks at once
    if (mine === loops) {
      clearTimeout(timer);
      timer = setTimeout(loop, isRunning(state) ? POLL_MS : IDLE_POLL_MS);
    }
  }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) loop(); });

function reset() {
  etag = ""; ui.open.clear(); $("journeys").dataset.html = ""; closeOverlays(); loop();
}

function start() {
  setInterval(tick, 1000);
  takeRun();
  if (EMBEDDED) {
    state = EMBEDDED; checkedAt = Date.now();
    $("app").innerHTML = ""; $("app").add(new Option(EMBEDDED.app.name));
    $("platform").innerHTML = ""; $("platform").add(new Option(EMBEDDED.app.platform));
    $("app").disabled = $("platform").disabled = true;
    return render();
  }
  loadNotes();
  loadApps();
}

// Your notes are read when the page opens and again each time one is opened, so an edited
// note shows without a reload. A failure only leaves the tabs out.
async function loadNotes() {
  try {
    const r = await fetch("/api/notes");
    if (r.ok) notes = await r.json();
  } catch { /* no notes: the dashboard works without them */ }
  if (state) renderPage();
}

async function loadApps() {
  let apps;
  try {
    const r = await fetch("/api/apps");
    if (!r.ok) throw new Error((await r.text()).slice(0, 400) || `it answered ${r.status}`);
    apps = await r.json();
  } catch (err) {              // say so, and try again: the page is no use without the list
    problem(`The list of apps could not be loaded (${err.message}). Trying again every few seconds.`);
    return setTimeout(loadApps, IDLE_POLL_MS);
  }
  problem("");
  // only apps with something to show; all of them while none has anything yet
  const shown = apps.some(a => a.platforms.length) ? apps.filter(a => a.platforms.length) : apps;
  $("app").innerHTML = "";
  for (const a of shown) $("app").add(new Option(a.name, a.id));
  const asked = new URLSearchParams(location.search).get("app") || remember("journey.app", "");
  if (shown.some(a => a.id === asked)) $("app").value = asked;
  // the platforms the picked app has, keeping the one picked before when it has it too
  const platforms = () => {
    const app = shown.find(a => a.id === $("app").value), had = $("platform").value || remember("journey.platform", "");
    const list = app && app.platforms.length ? app.platforms : ["android"];
    $("platform").innerHTML = "";
    for (const name of list) $("platform").add(new Option(name === "ios" ? "iOS" : "Android", name));
    $("platform").value = list.includes(had) ? had : list[0];
  };
  platforms();
  // another app has other runs and other journeys: back to what is going on now, with
  // nothing typed in the search box (it may not even be shown for a short list)
  $("app").onchange = $("platform").onchange = e => {
    if (e && e.target === $("app")) platforms();
    keep("journey.app", $("app").value); keep("journey.platform", $("platform").value);
    ui.query = ""; $("search").value = "";
    if (picked) location.hash = ""; else reset();
  };
  loop();
}
start();
