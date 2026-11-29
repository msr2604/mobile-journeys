// The page itself: fetch the state, hand it to the renderers, react to clicks and keys.
// All the thinking is in model.js and render.js; this file only touches the DOM.
import { span } from "./format.js";
import { isRunning, journeysOf, shotUrl, freshness } from "./model.js";
import { headline, metrics, filterBar, journeyList, feed, moveLog, nowCard, viewingLine, coverageSheet, runOptions, freshnessText, freshnessAnnouncement, phaseWords } from "./render.js";
import { buildCommand, buildPage, journeyPage, scorecardPage } from "./pages.js";

// While a stage is running the page checks every 2 s. With nothing running it only needs
// to notice a run starting, so it checks every 15 s, and not at all while the tab is hidden.
const POLL_MS = 2000, IDLE_POLL_MS = 15000;
const STALE_MS = 180000;                     // no change for 3 minutes while running = stale
const $ = id => document.getElementById(id);

let state = null;            // the picture being shown
let etag = "";               // its fingerprint, sent back so unchanged answers are empty
let checkedAt = 0, reachable = true, timer = 0;
const LOG_VIEWS = ["changes", "moves", "events"];
let logView = LOG_VIEWS.includes(remember("journey.log", "changes")) ? remember("journey.log", "changes") : "changes";
const ui = {filter: "all", query: "", open: new Set(), closed: new Set(["stopped", "locked"])};
const openGroups = new Set();
const build = {picks: new Set(), value: "", open: openGroups};   // the builder's ticks, and which folds are open
const view = {journey: "", index: 0};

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

// Something went wrong that the person should know about; "" clears it.
function problem(text) {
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

// Which page is showing: the list (no hash), one journey (#journey/ID), the builder (#build)
// or the scorecard.
function route() {
  const hash = location.hash.replace(/^#/, "");
  if (hash === "scorecard") return {page: "scorecard"};
  if (hash === "build") return {page: "build"};
  if (hash.startsWith("journey/")) {
    try { return {page: "journey", id: decodeURIComponent(hash.slice(8))}; }
    catch { return {page: "journey", id: ""}; }          // a mangled address: "not on the list"
  }
  return {page: ""};
}

function renderPage() {
  const where = route(), main = document.querySelector("main");
  main.classList.toggle("onpage", !!where.page);
  $("page").hidden = !where.page;
  if (!where.page) return false;
  put("page", where.page === "scorecard" ? scorecardPage(state, build)
            : where.page === "build" ? buildPage(state, build)
            : journeyPage(state, where.id, !!EMBEDDED, build));
  return true;
}

function tick() {            // every second: freshness and the running clock, nothing else
  if (!state) return;
  const f = freshness(state, Date.now(), checkedAt, reachable, !!EMBEDDED, STALE_MS);
  $("dot").className = "dot" + (f.dot ? " " + f.dot : "");
  $("fresh").textContent = freshnessText(f);
  $("fresh").className = f.tone;
  showNow();                                   // its "so far" and "left" move with the clock
  const say = freshnessAnnouncement(f);        // read out only when the state changes
  if ($("announce").textContent !== say) $("announce").textContent = say;
  const run = state.run, clock = $("elapsed");
  if (clock && run && run.started_at && !run.finished_at && isRunning(state))
    clock.textContent = span(Date.now() - new Date(run.started_at).getTime());
}

function showNow() {
  const html = EMBEDDED ? "" : nowCard(state, Date.now());
  put("now", html);
  $("now").hidden = !html;
  const a = state.activity;
  $("now").className = "now" + (!a ? "" : a.state === "running" ? " running" : a.state === "done" ? "" : " bad");
}

function render() {
  const book = state.book, src = state.source, run = state.run;
  const stage = phaseWords(book, state.activity);
  $("phase").innerHTML = "";
  $("phase").title = stage.why;                 // why it stopped: there for whoever hovers
  const strong = document.createElement("b");
  strong.textContent = stage.label;
  $("phase").append(strong, stage.detail ? " " + stage.detail : "");
  if (put("run", runOptions(state))) $("run").disabled = !!EMBEDDED || (state.runs || []).length + (state.walks || []).length < 2;
  put("headline", headline(state));
  put("metrics", metrics(state, Date.now(), openGroups));
  put("filters", filterBar(journeysOf(state), ui.filter));
  $("search").hidden = !journeysOf(state).length;
  $("note").textContent = (src
    ? `Source: ${src.screens} screens and ${src.paths} paths in the code. Out of scope: ${src.screens_sign_in} need sign-in` +
      (src.screens_safety ? `, ${src.screens_safety} open only past a safety limit (paying, donating, publishing)` : "") +
      (src.screens_unseen ? `, ${src.screens_unseen} are Compose screens that cannot be told apart on the phone` : "") + `. `
    : "") + (run && !run.is_latest ? "Showing an earlier run: journeys it did not walk are greyed out." : "");
  put("viewing", viewingLine(state));
  $("viewing").hidden = !state.following;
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
  const url = shotUrl(state, j, s, false, !!EMBEDDED);
  if (img.dataset.src !== url) { img.src = url; img.dataset.src = url; img.alt = s.screen; }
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
  box.querySelector("[data-close]").focus();
}
function closeOverlays() {
  const wasOpen = document.querySelector(".overlay.open");
  document.querySelectorAll(".overlay").forEach(o => o.classList.remove("open"));
  const back = wasOpen && opener && document.querySelector(opener);
  if (back) back.focus();
  opener = "";
}
function keepFocusIn(box, e) {
  const stops = [...box.querySelectorAll("button:not([disabled]), a[href]")];
  if (!stops.length) return;
  const first = stops[0], last = stops[stops.length - 1], at = document.activeElement;
  if (!box.contains(at) || (!e.shiftKey && at === last)) { e.preventDefault(); first.focus(); }
  else if (e.shiftKey && at === first) { e.preventDefault(); last.focus(); }
}
function showFeed(shown) {
  $("feedpanel").classList.toggle("hidden", !shown);
  document.querySelector("main").classList.toggle("nofeed", !shown);
  $("hidefeed").textContent = shown ? "hide" : "show the log";
  $("hidefeed").setAttribute("aria-expanded", String(shown));
  keep("journey.feed", shown ? "shown" : "hidden");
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
  else if (e.target.id === "hidefeed") showFeed($("feedpanel").classList.contains("hidden"));
  else if (e.target.id === "prev") { view.index -= 1; showShot(); }
  else if (e.target.id === "next") { view.index += 1; showShot(); }
  else if ((el = hit(".shot"))) { view.journey = el.dataset.journey; view.index = +el.dataset.index; showShot(); }
  else if ((el = hit("[data-view]"))) { $("run").value = el.dataset.view; reset(); }
  else if ((el = hit("[data-copy]"))) copyText($(el.dataset.copy), el);
  else if ((el = hit("[data-toggle]"))) { flip(ui.open, el.dataset.toggle); renderList(); }
  else if ((el = hit("[data-section]"))) { flip(ui.closed, el.dataset.section); renderList(); }
  else if ((el = hit("[data-filter]"))) { ui.filter = el.dataset.filter; if (state) render(); }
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

window.addEventListener("hashchange", () => {
  if (!state) return;
  closeOverlays();
  renderPage();
  window.scrollTo(0, 0);
});

$("search").addEventListener("input", e => { ui.query = e.target.value; if (state) renderList(); });

// ---- loading --------------------------------------------------------------------------
async function poll() {
  const q = `app=${encodeURIComponent($("app").value)}&platform=${$("platform").value}` +
    `&run=${encodeURIComponent($("run").value || "")}`;
  let fresh = null;
  try {
    const r = await fetch(`/api/state?${q}`, {headers: etag ? {"If-None-Match": etag} : {}});
    reachable = true; checkedAt = Date.now();
    if (r.status === 304) return tick();                  // nothing changed: nothing to redo
    if (!r.ok) return problem((await r.text()).slice(0, 400) || `The dashboard server answered ${r.status}.`);
    etag = r.headers.get("ETag") || "";
    fresh = await r.json();
  } catch (err) { reachable = false; return tick(); }
  problem("");
  state = fresh;
  render();
}

async function loop() {                      // one check, then schedule the next
  clearTimeout(timer);
  if (!document.hidden) await poll();
  timer = setTimeout(loop, isRunning(state) ? POLL_MS : IDLE_POLL_MS);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) loop(); });

function reset() {
  etag = ""; ui.open.clear(); $("journeys").dataset.html = ""; closeOverlays(); loop();
}

function start() {
  setInterval(tick, 1000);
  showFeed(remember("journey.feed", "shown") === "shown");
  if (EMBEDDED) {
    state = EMBEDDED; checkedAt = Date.now();
    $("app").innerHTML = ""; $("app").add(new Option(EMBEDDED.app.name));
    $("platform").innerHTML = ""; $("platform").add(new Option(EMBEDDED.app.platform));
    $("app").disabled = $("platform").disabled = true;
    return render();
  }
  loadApps();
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
  $("app").innerHTML = "";
  for (const a of apps) $("app").add(new Option(a.name + (a.platforms.length ? "" : " (no data yet)"), a.id));
  const withData = apps.find(a => a.platforms.length);
  const want = new URLSearchParams(location.search).get("app") || (withData && withData.id);
  if (want) $("app").value = want;
  $("app").onchange = $("platform").onchange = () => { $("run").innerHTML = ""; $("run").dataset.html = ""; reset(); };
  $("run").onchange = reset;
  loop();
}
start();
