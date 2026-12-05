"""RecreationWorld-inspired Multi-Depth Interactive HTML/CSS/JS Execution & Layout Verifier.

Loads `index.html` plus all referenced local `.css` and `.js` modules (never penalizing clean modularization),
executes real interactive user action sequences (`click`, `input`, `change`, `keydown`, responsive viewport
switches) inside Node.js, records Canvas2D / SVG rendering primitives and CSS computed properties, and runs
optional headless Chromium verification when inside the desktop container.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any


def find_node_binary() -> str:
    hit = shutil.which("node")
    if hit:
        return hit
    for cand in (
        "/usr/lib/rstudio/resources/app/bin/node/bin/node",
        "/home/v-yukezhao/.local/share/nodejs/current/bin/node",
        "/usr/local/bin/node",
        "/usr/bin/node",
    ):
        if Path(cand).is_file():
            return cand
    raise RuntimeError("Node.js runtime not found")


_NODE_DOM_HARNESS_JS = r"""
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const spec = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const appDir = spec.app_dir;
const entryPath = path.join(appDir, spec.entry_html || 'index.html');
if (!fs.existsSync(entryPath)) {
  console.log(JSON.stringify({ ok: false, error: 'missing_entry_html' }));
  process.exit(0);
}
const rawHtml = fs.readFileSync(entryPath, 'utf8');

// Collect all inline <style> + linked <link rel="stylesheet" href="...">
let combinedCss = '';
for (const m of rawHtml.matchAll(/<link\b[^>]*>/gi)) {
  const tag = m[0];
  if (/rel\s*=\s*["']?stylesheet/i.test(tag)) {
    const hm = tag.match(/href\s*=\s*["']([^"']+)["']/i);
    if (hm && !/^https?:/i.test(hm[1])) {
      const cp = path.join(appDir, hm[1].replace(/^\.\//, ''));
      if (fs.existsSync(cp)) combinedCss += '\n' + fs.readFileSync(cp, 'utf8');
    }
  }
}
for (const m of rawHtml.matchAll(/<style\b[^>]*>([\s\S]*?)<\/style>/gi)) {
  combinedCss += '\n' + m[1];
}

// Parse CSS rules (including @media (max-width: Npx) blocks)
function parseCssBlocks(cssText) {
  const cleaned = cssText.replace(/\/\*[\s\S]*?\*\//g, '');
  const rules = [];
  let i = 0;
  function parseDecls(body) {
    const map = {};
    for (const part of body.split(';')) {
      const idx = part.indexOf(':');
      if (idx > 0) {
        const k = part.slice(0, idx).trim().toLowerCase();
        const v = part.slice(idx + 1).replace(/!important/gi, '').trim();
        if (k) map[k] = v;
      }
    }
    return map;
  }
  while (i < cleaned.length) {
    const open = cleaned.indexOf('{', i);
    if (open === -1) break;
    const header = cleaned.slice(i, open).trim();
    let depth = 1, j = open + 1;
    while (j < cleaned.length && depth > 0) {
      if (cleaned[j] === '{') depth++;
      else if (cleaned[j] === '}') depth--;
      j++;
    }
    const body = cleaned.slice(open + 1, j - 1);
    if (/^@media/i.test(header)) {
      const mw = header.match(/max-width\s*:\s*(\d+)px/i);
      const maxW = mw ? parseInt(mw[1], 10) : null;
      for (const sub of parseCssBlocks(body)) {
        sub.maxWidth = maxW;
        rules.push(sub);
      }
    } else if (!header.startsWith('@')) {
      const decls = parseDecls(body);
      for (const sel of header.split(',').map(s => s.trim()).filter(Boolean)) {
        rules.push({ selector: sel, decls, maxWidth: null });
      }
    }
    i = j;
  }
  return rules;
}
const cssRules = parseCssBlocks(combinedCss);

// Minimal, faithful HTML5/SVG/Canvas2D DOM Tree
const VOID_TAGS = new Set(['area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr']);

class ClassList {
  constructor(el) { this.el = el; }
  _set() { return new Set((this.el.attributes['class'] || '').split(/\s+/).filter(Boolean)); }
  _sync(s) { this.el.attributes['class'] = Array.from(s).join(' '); }
  add(...cls) { const s = this._set(); cls.forEach(c => c && s.add(c)); this._sync(s); }
  remove(...cls) { const s = this._set(); cls.forEach(c => s.delete(c)); this._sync(s); }
  toggle(c, force) {
    const s = this._set();
    const has = s.has(c);
    const next = force !== undefined ? !!force : !has;
    if (next) s.add(c); else s.remove(c);
    this._sync(s);
    return next;
  }
  contains(c) { return this._set().has(c); }
}

function parseInlineStyle(str) {
  const out = {};
  for (const part of String(str || '').split(';')) {
    const idx = part.indexOf(':');
    if (idx > 0) {
      out[part.slice(0, idx).trim().toLowerCase()] = part.slice(idx + 1).replace(/!important/gi, '').trim();
    }
  }
  return out;
}

function camelToKebab(k) {
  return String(k).replace(/[A-Z]/g, m => '-' + m.toLowerCase());
}

let canvasOps = [];

class DomElement {
  constructor(tagName, ownerDocument) {
    this.tagName = String(tagName || 'DIV').toUpperCase();
    this.nodeType = 1;
    this.ownerDocument = ownerDocument;
    this.parentNode = null;
    this.children = [];
    this.childNodes = [];
    this.attributes = {};
    this.dataset = {};
    this.listeners = {};
    this.value = '';
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this._styleMap = {};
    this.style = new Proxy(this._styleMap, {
      set: (target, prop, val) => {
        if (prop === 'cssText') {
          Object.keys(target).forEach(k => delete target[k]);
          Object.assign(target, parseInlineStyle(val));
        } else {
          target[camelToKebab(String(prop))] = String(val ?? '');
        }
        return true;
      },
      get: (target, prop) => {
        if (prop === 'setProperty') return (k, v) => { target[String(k).toLowerCase()] = String(v ?? ''); };
        if (prop === 'getPropertyValue') return (k) => target[String(k).toLowerCase()] || '';
        const kb = camelToKebab(String(prop));
        return target[kb] ?? '';
      }
    });
    this.classList = new ClassList(this);
    this._ctx2d = null;
  }
  get id() { return this.attributes['id'] || ''; }
  set id(v) { this.attributes['id'] = String(v); }
  get className() { return this.attributes['class'] || ''; }
  set className(v) { this.attributes['class'] = String(v ?? ''); }
  setAttribute(k, v) {
    const kl = String(k).toLowerCase();
    const vs = String(v ?? '');
    this.attributes[kl] = vs;
    if (kl === 'value') this.value = vs;
    if (kl === 'checked') this.checked = true;
    if (kl === 'hidden') this.hidden = true;
    if (kl === 'disabled') this.disabled = true;
    if (kl === 'style') Object.assign(this._styleMap, parseInlineStyle(vs));
    if (kl.startsWith('data-')) {
      const dk = kl.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      this.dataset[dk] = vs;
    }
  }
  getAttribute(k) {
    const kl = String(k).toLowerCase();
    return Object.prototype.hasOwnProperty.call(this.attributes, kl) ? this.attributes[kl] : null;
  }
  removeAttribute(k) {
    const kl = String(k).toLowerCase();
    delete this.attributes[kl];
    if (kl === 'hidden') this.hidden = false;
    if (kl === 'disabled') this.disabled = false;
    if (kl === 'checked') this.checked = false;
  }
  hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, String(k).toLowerCase()); }
  appendChild(node) {
    if (!node) return node;
    if (node.nodeType === 11) {
      for (const c of [...node.childNodes]) this.appendChild(c);
      return node;
    }
    if (node.parentNode) node.parentNode.removeChild(node);
    node.parentNode = this;
    this.childNodes.push(node);
    if (node.nodeType === 1) this.children.push(node);
    return node;
  }
  append(...nodes) {
    for (const n of nodes) {
      this.appendChild(typeof n === 'string' ? this.ownerDocument.createTextNode(n) : n);
    }
  }
  removeChild(node) {
    this.childNodes = this.childNodes.filter(n => n !== node);
    this.children = this.children.filter(n => n !== node);
    node.parentNode = null;
    return node;
  }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  replaceChildren(...nodes) {
    this.childNodes = [];
    this.children = [];
    this.append(...nodes);
  }
  get textContent() {
    return this.childNodes.map(n => n.nodeType === 3 ? n.data : n.textContent).join('');
  }
  set textContent(v) {
    this.childNodes = [];
    this.children = [];
    if (v !== '' && v !== null && v !== undefined) {
      this.appendChild(this.ownerDocument.createTextNode(String(v)));
    }
  }
  get innerText() { return this.textContent; }
  set innerText(v) { this.textContent = v; }
  get innerHTML() {
    return this.childNodes.map(n => n.nodeType === 3 ? n.data : n.outerHTML).join('');
  }
  set innerHTML(html) {
    this.childNodes = [];
    this.children = [];
    const frag = parseHtmlFragment(String(html ?? ''), this.ownerDocument);
    for (const n of frag) this.appendChild(n);
  }
  get outerHTML() {
    const attrs = Object.entries(this.attributes).map(([k, v]) => `${k}="${v}"`).join(' ');
    const open = attrs ? `<${this.tagName.toLowerCase()} ${attrs}>` : `<${this.tagName.toLowerCase()}>`;
    return `${open}${this.innerHTML}</${this.tagName.toLowerCase()}>`;
  }
  addEventListener(type, fn) {
    const t = String(type).toLowerCase();
    if (!this.listeners[t]) this.listeners[t] = [];
    if (typeof fn === 'function') this.listeners[t].push(fn);
  }
  removeEventListener(type, fn) {
    const t = String(type).toLowerCase();
    if (this.listeners[t]) this.listeners[t] = this.listeners[t].filter(f => f !== fn);
  }
  dispatchEvent(ev) {
    ev.target = ev.target || this;
    let cur = this;
    while (cur) {
      ev.currentTarget = cur;
      const fns = [...(cur.listeners[ev.type] || [])];
      const inlineAttr = cur.getAttribute && cur.getAttribute('on' + ev.type);
      const propFn = cur['on' + ev.type];
      for (const fn of fns) fn.call(cur, ev);
      if (typeof propFn === 'function') propFn.call(cur, ev);
      else if (inlineAttr && globalContext) {
        const wrapped = vm.runInContext(`(function(event){ ${inlineAttr} })`, globalContext);
        wrapped.call(cur, ev);
      }
      if (ev._stopped || ev.bubbles === false) break;
      cur = cur.parentNode;
    }
    return !ev.defaultPrevented;
  }
  click() {
    if (this.tagName === 'INPUT' && this.getAttribute('type') === 'checkbox') {
      this.checked = !this.checked;
    }
    this.dispatchEvent(makeEvent('click', { bubbles: true }));
  }
  closest(sel) {
    let cur = this;
    while (cur && cur.nodeType === 1) {
      if (matchesSelector(cur, sel)) return cur;
      cur = cur.parentNode;
    }
    return null;
  }
  matches(sel) { return matchesSelector(this, sel); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  querySelectorAll(sel) {
    const out = [];
    const groups = String(sel).split(',').map(s => s.trim()).filter(Boolean);
    function walk(node) {
      for (const ch of node.children || []) {
        if (groups.some(g => matchesChain(ch, g))) out.push(ch);
        walk(ch);
      }
    }
    walk(this);
    return out;
  }
  getBoundingClientRect() {
    return { x: 0, y: 0, left: 0, top: 0, width: Number(this.attributes.width || 640), height: Number(this.attributes.height || 360) };
  }
  getContext(kind) {
    if (kind !== '2d') return null;
    if (!this._ctx2d) {
      const id = this.id || this.className || 'canvas';
      this._ctx2d = {
        fillStyle: '#000', strokeStyle: '#000', lineWidth: 1, font: '12px sans-serif', globalAlpha: 1,
        clearRect: (x, y, w, h) => canvasOps.push({ canvas: id, op: 'clearRect', args: [x, y, w, h] }),
        fillRect: (x, y, w, h) => canvasOps.push({ canvas: id, op: 'fillRect', style: this._ctx2d.fillStyle, args: [x, y, w, h] }),
        strokeRect: (x, y, w, h) => canvasOps.push({ canvas: id, op: 'strokeRect', args: [x, y, w, h] }),
        beginPath: () => canvasOps.push({ canvas: id, op: 'beginPath' }),
        closePath: () => {},
        moveTo: (x, y) => canvasOps.push({ canvas: id, op: 'moveTo', args: [x, y] }),
        lineTo: (x, y) => canvasOps.push({ canvas: id, op: 'lineTo', args: [x, y] }),
        arc: (x, y, r, a0, a1) => canvasOps.push({ canvas: id, op: 'arc', args: [x, y, r] }),
        fill: () => canvasOps.push({ canvas: id, op: 'fill', style: this._ctx2d.fillStyle }),
        stroke: () => canvasOps.push({ canvas: id, op: 'stroke', style: this._ctx2d.strokeStyle }),
        fillText: (t, x, y) => canvasOps.push({ canvas: id, op: 'fillText', text: String(t), args: [x, y] }),
        save: () => {}, restore: () => {}, translate: () => {}, scale: () => {}, rotate: () => {}, setLineDash: () => {},
        measureText: (t) => ({ width: String(t).length * 7 }),
        createLinearGradient: () => ({ addColorStop: () => {} }),
      };
    }
    return this._ctx2d;
  }
}

function makeEvent(type, init = {}) {
  return {
    type: String(type).toLowerCase(),
    bubbles: init.bubbles !== false,
    key: init.key || '',
    code: init.code || '',
    clientX: init.clientX || 0,
    clientY: init.clientY || 0,
    defaultPrevented: false,
    _stopped: false,
    preventDefault() { this.defaultPrevented = true; },
    stopPropagation() { this._stopped = true; },
  };
}

function matchesSimple(el, token) {
  if (!el || el.nodeType !== 1) return false;
  if (token === '*') return true;
  let rest = token;
  const attrMatches = [...rest.matchAll(/\[([a-zA-Z0-9_-]+)(?:=([^\]]+))?\]/g)];
  rest = rest.replace(/\[[^\]]+\]/g, '');
  for (const am of attrMatches) {
    const ak = am[1].toLowerCase();
    const av = el.getAttribute(ak);
    if (av === null) return false;
    if (am[2] !== undefined && av !== am[2].replace(/^['"]|['"]$/g, '')) return false;
  }
  const idMatches = [...rest.matchAll(/#([a-zA-Z0-9_-]+)/g)];
  rest = rest.replace(/#[a-zA-Z0-9_-]+/g, '');
  for (const im of idMatches) {
    if (el.id !== im[1]) return false;
  }
  const clsMatches = [...rest.matchAll(/\.([a-zA-Z0-9_-]+)/g)];
  rest = rest.replace(/\.[a-zA-Z0-9_-]+/g, '');
  for (const cm of clsMatches) {
    if (!el.classList.contains(cm[1])) return false;
  }
  rest = rest.replace(/:[a-zA-Z0-9_-]+(\([^)]*\))?/g, '').trim();
  if (rest && el.tagName !== rest.toUpperCase()) return false;
  return true;
}

function matchesChain(el, chain) {
  const parts = chain.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return false;
  if (!matchesSimple(el, parts[parts.length - 1])) return false;
  let cur = el.parentNode;
  for (let idx = parts.length - 2; idx >= 0; idx--) {
    const direct = parts[idx] === '>';
    if (direct) continue;
    const requireDirect = parts[idx + 1] === '>';
    while (cur && cur.nodeType === 1 && !matchesSimple(cur, parts[idx])) {
      if (requireDirect) return false;
      cur = cur.parentNode;
    }
    if (!cur || cur.nodeType !== 1) return false;
    cur = cur.parentNode;
  }
  return true;
}

function matchesSelector(el, sel) {
  return String(sel).split(',').some(g => matchesChain(el, g.trim()));
}

function decodeEntities(s) {
  return s.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&nbsp;/g, ' ');
}

function parseHtmlFragment(html, doc) {
  const clean = html.replace(/<!--[\s\S]*?-->/g, '');
  const root = new DomElement('FRAGMENT', doc);
  const stack = [root];
  const tagRe = /<\/?([a-zA-Z][a-zA-Z0-9:-]*)(\s[^>]*)?>|([^<]+)/g;
  let m;
  while ((m = tagRe.exec(clean)) !== null) {
    const full = m[0];
    if (m[3] !== undefined) {
      const txt = decodeEntities(m[3]);
      if (txt) stack[stack.length - 1].appendChild(doc.createTextNode(txt));
      continue;
    }
    const tag = m[1].toLowerCase();
    if (full.startsWith('</')) {
      for (let k = stack.length - 1; k > 0; k--) {
        if (stack[k].tagName.toLowerCase() === tag) {
          stack.length = k;
          break;
        }
      }
      continue;
    }
    const el = new DomElement(tag, doc);
    const attrStr = m[2] || '';
    const selfClose = /\/\s*>$/.test(full) || VOID_TAGS.has(tag);
    for (const am of attrStr.matchAll(/([a-zA-Z_:][a-zA-Z0-9_.:-]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g)) {
      const ak = am[1];
      const av = am[2] ?? am[3] ?? am[4] ?? '';
      el.setAttribute(ak, decodeEntities(av));
    }
    if (tag === 'option' && stack[stack.length - 1].tagName === 'SELECT' && (!stack[stack.length - 1].value || el.hasAttribute('selected'))) {
      stack[stack.length - 1].value = el.getAttribute('value') ?? '';
    }
    stack[stack.length - 1].appendChild(el);
    if (!selfClose) stack.push(el);
  }
  return root.childNodes;
}

let viewportW = 1440, viewportH = 900;
const storageMap = new Map();

const documentObj = {
  nodeType: 9,
  listeners: {},
  documentElement: null,
  head: null,
  body: null,
  createElement: (t) => new DomElement(t, documentObj),
  createElementNS: (_ns, t) => new DomElement(t, documentObj),
  createDocumentFragment: () => ({ nodeType: 11, childNodes: [], appendChild(n) { this.childNodes.push(n); return n; } }),
  createTextNode: (d) => ({ nodeType: 3, data: String(d ?? '') }),
  getElementById: (id) => documentObj.documentElement.querySelector('#' + id),
  querySelector: (s) => documentObj.documentElement.querySelector(s),
  querySelectorAll: (s) => documentObj.documentElement.querySelectorAll(s),
  addEventListener(type, fn) {
    const t = String(type).toLowerCase();
    if (!this.listeners[t]) this.listeners[t] = [];
    this.listeners[t].push(fn);
  },
  dispatchEvent(ev) {
    for (const fn of (this.listeners[ev.type] || [])) fn.call(this, ev);
  },
};

const htmlEl = new DomElement('html', documentObj);
documentObj.documentElement = htmlEl;
const bodyMatch = rawHtml.match(/<body\b([^>]*)>([\s\S]*?)<\/body>/i);
const bodyHtml = bodyMatch ? bodyMatch[2] : rawHtml;
const headEl = new DomElement('head', documentObj);
const bodyEl = new DomElement('body', documentObj);
if (bodyMatch && bodyMatch[1]) {
  for (const am of bodyMatch[1].matchAll(/([a-zA-Z_:][a-zA-Z0-9_.:-]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'))?/g)) {
    bodyEl.setAttribute(am[1], am[2] ?? am[3] ?? '');
  }
}
htmlEl.appendChild(headEl);
htmlEl.appendChild(bodyEl);
documentObj.head = headEl;
documentObj.body = bodyEl;

// Strip <script> tags when populating body DOM, but collect them in order for execution
const scriptsToRun = [];
for (const m of rawHtml.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
  const attrs = m[1] || '';
  const srcM = attrs.match(/src\s*=\s*["']([^"']+)["']/i);
  if (srcM && !/^https?:/i.test(srcM[1])) {
    const sp = path.join(appDir, srcM[1].replace(/^\.\//, '').split('?')[0]);
    if (fs.existsSync(sp)) scriptsToRun.push({ name: srcM[1], code: fs.readFileSync(sp, 'utf8') });
  } else if (m[2] && m[2].trim()) {
    scriptsToRun.push({ name: 'inline', code: m[2] });
  }
}
const cleanBody = bodyHtml.replace(/<script\b[\s\S]*?<\/script>/gi, '');
for (const n of parseHtmlFragment(cleanBody, documentObj)) bodyEl.appendChild(n);
for (const selEl of bodyEl.querySelectorAll('select')) {
  if (!selEl.value && selEl.children.length > 0) {
    selEl.value = selEl.children[0].getAttribute('value') || selEl.children[0].textContent.trim();
  }
}

function computeStyle(el) {
  const merged = {};
  for (const r of cssRules) {
    if (r.maxWidth !== null && viewportW > r.maxWidth) continue;
    if (matchesChain(el, r.selector)) Object.assign(merged, r.decls);
  }
  Object.assign(merged, el._styleMap || {});
  return {
    ...merged,
    getPropertyValue: (k) => merged[String(k).toLowerCase()] || '',
  };
}

const windowListeners = {};
let globalContext = null;
const windowObj = {
  document: documentObj,
  get innerWidth() { return viewportW; },
  get innerHeight() { return viewportH; },
  devicePixelRatio: 1,
  localStorage: {
    getItem: (k) => storageMap.has(String(k)) ? storageMap.get(String(k)) : null,
    setItem: (k, v) => storageMap.set(String(k), String(v)),
    removeItem: (k) => storageMap.delete(String(k)),
    clear: () => storageMap.clear(),
  },
  matchMedia: (q) => {
    const m = String(q).match(/max-width\s*:\s*(\d+)px/i);
    const matches = m ? viewportW <= parseInt(m[1], 10) : false;
    return { matches, media: q, addEventListener: () => {}, removeEventListener: () => {} };
  },
  getComputedStyle: (el) => computeStyle(el),
  requestAnimationFrame: (cb) => { cb(16.67); return 1; },
  cancelAnimationFrame: () => {},
  setTimeout: (cb) => { cb(); return 1; },
  clearTimeout: () => {},
  setInterval: () => 1,
  clearInterval: () => {},
  addEventListener: (t, fn) => {
    const tl = String(t).toLowerCase();
    if (!windowListeners[tl]) windowListeners[tl] = [];
    windowListeners[tl].push(fn);
  },
  dispatchEvent: (ev) => {
    for (const fn of (windowListeners[ev.type] || [])) fn.call(windowObj, ev);
  },
  CustomEvent: function(t, init) { return makeEvent(t, init || {}); },
  Event: function(t, init) { return makeEvent(t, init || {}); },
  KeyboardEvent: function(t, init) { return makeEvent(t, init || {}); },
  HTMLElement: DomElement,
  Math, JSON, Number, String, Boolean, Array, Object, Set, Map, RegExp, Date, parseFloat, parseInt, isNaN, isFinite, console,
};
windowObj.window = windowObj;
windowObj.globalThis = windowObj;
windowObj.self = windowObj;
globalContext = vm.createContext(windowObj);

const runtimeErrors = [];
for (const sc of scriptsToRun) {
  try {
    vm.runInContext(sc.code, globalContext, { filename: sc.name, timeout: 4000 });
  } catch (err) {
    runtimeErrors.push(`${sc.name}: ${err.message}`);
  }
}
documentObj.dispatchEvent(makeEvent('domcontentloaded', { bubbles: false }));
windowObj.dispatchEvent(makeEvent('load', { bubbles: false }));

function isVisible(el) {
  let cur = el;
  while (cur && cur.nodeType === 1) {
    if (cur.hidden || cur.hasAttribute('hidden')) return false;
    const cs = computeStyle(cur);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return false;
    cur = cur.parentNode;
  }
  return true;
}

function snapshotState(queries) {
  const snap = {
    viewport: [viewportW, viewportH],
    body_classes: bodyEl.className,
    visible_text: bodyEl.children.filter(isVisible).map(c => c.textContent).join(' ').replace(/\s+/g, ' ').trim(),
    canvas_op_count: canvasOps.length,
    svg_count: bodyEl.querySelectorAll('svg').length,
    svg_primitives: bodyEl.querySelectorAll('path, rect, circle, line, polyline, polygon').length,
    queries: {},
  };
  for (const [qName, qSpec] of Object.entries(queries || {})) {
    const els = bodyEl.querySelectorAll(qSpec.selector);
    const visEls = els.filter(isVisible);
    const first = els[0] || null;
    const cs = first ? computeStyle(first) : {};
    snap.queries[qName] = {
      count: els.length,
      visible_count: visEls.length,
      text: first ? first.textContent.replace(/\s+/g, ' ').trim() : '',
      visible_texts: visEls.map(e => e.textContent.replace(/\s+/g, ' ').trim()),
      value: first ? first.value : '',
      checked: first ? !!first.checked : false,
      attrs: first ? first.attributes : {},
      style: qSpec.style_props ? Object.fromEntries(qSpec.style_props.map(p => [p, cs[p] || ''])) : {},
    };
  }
  return snap;
}

const initialSnap = snapshotState(spec.queries || {});
const stepResults = [];
for (const step of (spec.steps || [])) {
  try {
    if (step.op === 'set_viewport') {
      viewportW = step.width || 1440;
      viewportH = step.height || 900;
      windowObj.dispatchEvent(makeEvent('resize', { bubbles: false }));
    } else if (step.op === 'click') {
      const el = bodyEl.querySelector(step.selector);
      if (el) el.click();
    } else if (step.op === 'input') {
      const el = bodyEl.querySelector(step.selector);
      if (el) {
        el.value = String(step.value);
        el.setAttribute('value', String(step.value));
        el.dispatchEvent(makeEvent('input', { bubbles: true }));
        el.dispatchEvent(makeEvent('change', { bubbles: true }));
      }
    } else if (step.op === 'keydown') {
      const tgt = step.selector ? bodyEl.querySelector(step.selector) : documentObj.body;
      if (tgt) tgt.dispatchEvent(makeEvent('keydown', { bubbles: true, key: step.key, code: step.key }));
      documentObj.dispatchEvent(makeEvent('keydown', { bubbles: false, key: step.key, code: step.key }));
      windowObj.dispatchEvent(makeEvent('keydown', { bubbles: false, key: step.key, code: step.key }));
    }
  } catch (err) {
    runtimeErrors.push(`step(${step.name || step.op}): ${err.message}`);
  }
  stepResults.push({
    name: step.name || step.op,
    snapshot: snapshotState(spec.queries || {}),
  });
}

console.log(JSON.stringify({
  ok: runtimeErrors.length === 0,
  runtime_errors: runtimeErrors,
  script_count: scriptsToRun.length,
  css_rule_count: cssRules.length,
  has_media_query: cssRules.some(r => r.maxWidth !== null),
  initial: initialSnap,
  steps: stepResults,
}));
"""


def evaluate_web_app_interactive(
    app_dir: Path,
    *,
    entry_html: str = "index.html",
    queries: dict[str, dict[str, Any]] | None = None,
    steps: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not (app_dir / entry_html).is_file():
        return {"ok": False, "error": "missing_index_html", "steps": []}
    node_bin = find_node_binary()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_p = Path(tmp)
        harness_p = tmp_p / "dom_harness.js"
        spec_p = tmp_p / "spec.json"
        harness_p.write_text(_NODE_DOM_HARNESS_JS, encoding="utf-8")
        spec_p.write_text(
            json.dumps(
                {
                    "app_dir": str(app_dir),
                    "entry_html": entry_html,
                    "queries": queries or {},
                    "steps": steps or [],
                }
            ),
            encoding="utf-8",
        )
        cp = subprocess.run(
            [node_bin, str(harness_p), str(spec_p)],
            capture_output=True,
            text=True,
            timeout=25,
        )
        if cp.returncode != 0 or not cp.stdout.strip():
            return {"ok": False, "error": cp.stderr[-600:] or "node_harness_failed", "steps": []}
        out = json.loads(cp.stdout.strip().splitlines()[-1])

    if shutil.which("chromium"):
        with tempfile.TemporaryDirectory() as ctmp:
            cp_c = subprocess.run(
                [
                    "chromium",
                    "--headless",
                    "--no-sandbox",
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                    f"--user-data-dir={ctmp}",
                    "--dump-dom",
                    f"file://{(app_dir / entry_html).resolve()}",
                ],
                capture_output=True,
                text=True,
                timeout=25,
            )
            out["chromium_headless_dom_ok"] = cp_c.returncode == 0 and len(cp_c.stdout) > 80
    return out


def extract_first_float(text: str) -> float | None:
    m = re.search(r"[-+]?\d+(?:,\d{3})*(?:\.\d+)?", str(text or ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None
