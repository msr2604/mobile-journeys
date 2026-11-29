// Small pure helpers: text that is safe to put in a page, and numbers people can read.

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g,
    c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}

export function pct(share) {
  return Math.round((share || 0) * 100) + "%";
}

// A length of time in the largest unit that reads well: "45 s", "12 min", "2 h 5 min".
export function span(ms) {
  const seconds = Math.max(0, Math.round(ms / 1000));
  if (seconds < 90) return seconds + " s";
  const minutes = Math.round(seconds / 60);
  return minutes < 90 ? minutes + " min" : Math.floor(minutes / 60) + " h " + (minutes % 60) + " min";
}

// Times are stored in UTC and shown in the viewer's own time zone.
export function localTime(at) {
  const when = new Date(at);
  return isNaN(when) ? String(at || "").slice(11, 19)
    : when.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", second: "2-digit"});
}

// The same, to the minute: for when something started or ended.
export function clockTime(at) {
  const when = new Date(at);
  return isNaN(when) ? String(at || "").slice(11, 16)
    : when.toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
}

// A source is a link only when it parses as an http(s) address; anything else is skipped.
export function webAddress(source) {
  try {
    const url = new URL(source);
    return /^https?:$/.test(url.protocol) ? url : null;
  } catch {
    return null;
  }
}

export function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many || one + "s"}`;
}

// A day and a time, short: "Nov 28, 9:45 AM". "" when it is no date.
export function dayTime(at) {
  const when = new Date(at);
  return !at || isNaN(when) ? ""
    : when.toLocaleString([], {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
}

// A run's id is when it began, in UTC: "20261129T102629Z" -> "2026-11-29T10:26:29Z".
// "" when it is not one.
export function runStarted(run) {
  const m = /^(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z$/.exec(String(run || ""));
  return m ? `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6]}Z` : "";
}
