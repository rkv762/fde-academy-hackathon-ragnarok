// Small DOM helpers. Text is ALWAYS set with textContent / text nodes: no HTML from the server, from records or from the assistant is ever
// parsed as markup (constitution Principle V).
const SVGNS = "http://www.w3.org/2000/svg";

export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "text") el.textContent = v;
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  for (const c of kids.flat(Infinity)) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function icon(name, cls = "") {
  const svg = document.createElementNS(SVGNS, "svg");
  svg.setAttribute("class", ("icon " + cls).trim());
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVGNS, "use");
  use.setAttribute("href", `/static/assets/icons.svg#${name}`);
  svg.append(use);
  return svg;
}

/** Empties an element and returns an appender that SKIPS null, undefined and false (the browser's own append() would print "null"). */
export function clear(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
  return { append(...kids) { for (const c of kids.flat(Infinity)) if (c != null && c !== false) el.append(c instanceof Node ? c : document.createTextNode(String(c))); return el; } };
}
export const $ = (sel, root = document) => root.querySelector(sel);
