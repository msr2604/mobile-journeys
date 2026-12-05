// Your own notes: markdown files in the workspace's pages/ folder, shown as extra tabs. They
// stay on this machine (the workspace is not part of the code). The markdown is a small,
// safe subset: everything is escaped first, and links go only to http(s) or this page.
import { esc } from "./format.js";

function inline(text) {
  return esc(text)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+|#[^\s)]*)\)|(https?:\/\/[^\s<]*[^\s<.,;:)])/g,
      (_, label, href, bare) => bare ? `<a href="${bare}">${bare}</a>` : `<a href="${href}">${label}</a>`);
}

function cells(line) {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(c => c.trim());
}

// Headings, paragraphs, lists (with [ ] and [x] boxes), tables, rules and inline code,
// bold and links (written as [text](address), or a bare address). Anything else is shown as plain text.
export function markdown(text) {
  const lines = String(text || "").replace(/\r/g, "").split("\n"), out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) { const n = Math.min(h[1].length + 1, 4); out.push(`<h${n}>${inline(h[2])}</h${n}>`); i++; continue; }
    if (/^\s*(---+|\*\*\*+)\s*$/.test(line)) { out.push("<hr>"); i++; continue; }
    if (line.trim().startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(lines[i++]);
      const body = rows.filter(r => !/^\s*\|?[\s:|-]+\|?\s*$/.test(r)).map(cells);
      const [head, ...rest] = body;
      out.push(`<div class="notetable"><table><thead><tr>${head.map(c => `<th>${inline(c)}</th>`).join("")}</tr></thead>` +
        `<tbody>${rest.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
      continue;
    }
    const item = /^\s*([-*]|\d+\.)\s+/;
    if (item.test(line)) {
      const ordered = /^\s*\d+\./.test(line), items = [];
      while (i < lines.length && item.test(lines[i])) {
        let t = lines[i++].replace(item, "");
        const box = t.match(/^\[( |x|X)\]\s+/);
        if (box) t = t.slice(box[0].length);
        items.push(`<li${box ? ` class="${box[1] === " " ? "todo" : "done"}"` : ""}>` +
          (box ? `<span class="box" aria-hidden="true">${box[1] === " " ? "☐" : "☑"}</span><span class="sr">${box[1] === " " ? "to do: " : "done: "}</span>` : "") +
          `${inline(t)}</li>`);
      }
      out.push(`<${ordered ? "ol" : "ul"}>${items.join("")}</${ordered ? "ol" : "ul"}>`);
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|\s*\||\s*([-*]|\d+\.)\s)/.test(lines[i])) para.push(lines[i++].trim());
    out.push(`<p>${inline(para.join(" "))}</p>`);
  }
  return out.join("\n");
}

export function notePage(notes, name) {
  const note = (notes || []).find(n => n.name === name);
  if (!note) return `<p>No note called ${esc(name)}. Notes are the markdown files in the workspace's <code>pages/</code> folder.</p>`;
  return `<article class="panel note">${markdown(note.text)}</article>`;
}
