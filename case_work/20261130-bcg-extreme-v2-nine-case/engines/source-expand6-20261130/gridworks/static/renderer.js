// Derived from Gridworks (MIT); offline BC adapter. See ../NOTICE.md.

// game.js — canvas rendering + input. Logic lives in sim.js.

import * as S from './model.js';

import { icon, meter, ICON_PATH } from './icons.js';

import { settings } from './settings.js';

import * as FX from './fx.js';



const T = S.TILE;

const KIND_COLOR = { item: '#58d68d', fluid: '#5dade2', power: '#f4d03f', resource: '#e17055' };

const TYPE_COLOR = {

  miner: '#f5a623', machine: '#4dd8ff', store: '#a29bfe',

  generator: '#f4d03f', hub: '#ff6b81', deposit: '#8d6e63', logistic: '#58d68d',

  elevator: '#c084fc',

};

// status-light colors, matching .status.bad/.warn/.good in style.css.

// no white entry: overclocking, the only thing that would emit it, does not exist yet.

const LIGHT_COLOR = { red: '#ff7675', yellow: '#f4d03f', green: '#58d68d' };

const DEP_STYLE = {

  mineral: { fill: '#241c14', edge: '#8d6e63' },

  oil: { fill: '#15151c', edge: '#7d7d8f' },

  water: { fill: '#0d2230', edge: '#38bdf8' },

  plant: { fill: '#12240f', edge: '#7bed9f' },

};



const canvas = document.getElementById('canvas');

const cx = canvas.getContext('2d');

const tip = document.createElement('div');

tip.id = 'tooltip';

document.body.appendChild(tip);

let ctx, state;

const cam = { x: 0, y: 0, z: 1 };

const ui = { mode: 'idle', placeKey: null, wireFrom: null, sel: null, hover: null,

  mouse: { x: 0, y: 0 }, drag: null, hint: '',

  paused: false, speed: 1 };



// ------------------------------------------------------------------ geometry



const toWorld = (px, py) => ({ x: (px - cam.x) / cam.z, y: (py - cam.y) / cam.z });

const nodePx = (n) => {

  const s = ctx.catalog[n.key].size * T;

  return { x: n.x * T, y: n.y * T, w: s, h: s };

};



// Ports live between the header and the progress bar. When a side has a single port the tile

// reads as layers — input in the upper half of that span, output in the lower half — which is

// every smelter, constructor, miner and container. A side with two or more ports spreads over the

// whole span instead: the halves cannot hold two 10px rings plus labels on a 96px tile.

// 1x1 logistics and deposits keep the plain full-tile spread; they have no header text to dodge.

const HEADER = 40;      // name baseline 14, status baseline 25

const BAR_H = 12;       // progress bar sits at r.h - 12; ports stop 18 above the bottom

function portPos(node, port) { return { ...portXY(node, port), side: port.side }; }

function portXY(node, port) {

  const r = nodePx(node);

  const sibs = S.portsOf(node, ctx).filter((p) => p.side === port.side);

  const i = sibs.findIndex((p) => p.id === port.id);

  const t = (i + 1) / (sibs.length + 1);

  const x = port.side === 'W' ? r.x : r.x + r.w;

  if (port.side === 'N') return { x: r.x + t * r.w, y: r.y };

  const def = ctx.catalog[node.key];

  if (def.type === 'deposit' || def.type === 'logistic') return { x, y: r.y + t * r.h };

  const top = r.y + HEADER, span = r.h - HEADER - 18;

  if (sibs.length === 1) {

    const half = span / 2 - 3;

    return { x, y: port.side === 'W' ? top + half / 2 : top + span / 2 + 3 + half / 2 };

  }

  return { x, y: top + t * span };

}



// Vertical gap between adjacent ports on one side of a node, used to gate the label loop so it

// never draws two labels close enough to overprint — derived from portPos itself (rather than

// re-deriving the band/fallback math) so it can never drift out of sync with what actually drew.

function rowPitch(node, side) {

  const sibs = S.portsOf(node, ctx).filter((p) => p.side === side);

  if (sibs.length < 2) return Infinity;

  return Math.abs(portPos(node, sibs[1]).y - portPos(node, sibs[0]).y);

}



function portAt(wx, wy) {

  // Below this zoom, ports on adjacent sides sit closer together on screen than the 9px hit

  // threshold below, so hits stop being distinguishable and a click means "pan", not "wire".

  if (cam.z < 0.25) return null;

  // Ports on a 3×3 side can sit 10px apart, inside the 14px default-zoom radius, so first-match

  // would always pick the top one; track the nearest instead.

  const radius = 9 / cam.z + 4;

  let best = null, bestD = Infinity;

  for (const node of state.nodes) {

    for (const port of S.portsOf(node, ctx)) {

      const p = portPos(node, port);

      const d = Math.hypot(p.x - wx, p.y - wy);

      if (d >= radius) continue;

      if (d < bestD) { bestD = d; best = { node, port }; }

    }

  }

  return best;

}

function nodeAt(wx, wy) {

  for (let i = state.nodes.length - 1; i >= 0; i--) {

    const r = nodePx(state.nodes[i]);

    if (wx >= r.x && wx <= r.x + r.w && wy >= r.y && wy <= r.y + r.h) return state.nodes[i];

  }

  return null;

}

function wireEnds(w) {

  const a = state.nodes.find((n) => n.id === w.a.n);

  const b = state.nodes.find((n) => n.id === w.b.n);

  if (!a || !b) return null;

  const pa = S.getPort(a, w.a.p, ctx), pb = S.getPort(b, w.b.p, ctx);

  if (!pa || !pb) return null;

  return [portPos(a, pa), portPos(b, pb)];

}

function wireAt(wx, wy) {

  for (const w of state.wires) {

    const ends = wireEnds(w);

    if (!ends) continue;

    if (distToPath(wirePath(ends[0], ends[1], w), wx, wy) < 7 / cam.z + 3) return w;

  }

  return null;

}



function handleAt(wx, wy) {

  if (ui.sel?.type !== 'wire') return null;

  const w = state.wires.find((q) => q.id === ui.sel.id);

  if (!w || w.style !== 'straight') return null;

  for (let i = 0; i < w.pts.length; i++) {

    if (Math.hypot(w.pts[i].x - wx, w.pts[i].y - wy) < 8 / cam.z + 3) return { w, i };

  }

  return null;

}



const NEXT_STYLE = { noodle: 'straight', straight: 'square', square: 'noodle' };

function wirePath(p1, p2, w) {

  if (w?.style === 'straight') return [p1, ...w.pts, p2];

  if (w?.style === 'square') return FX.squarePath(p1, p1.side ?? 'E', p2, p2.side ?? 'W', w.pts);

  // noodle: sample the cubic bezier

  const dx = Math.max(40, Math.abs(p2.x - p1.x) / 2);

  const c1 = { x: p1.x + dx, y: p1.y }, c2 = { x: p2.x - dx, y: p2.y };

  const pts = [];

  const N = 32; // ponytail: fixed sampling, plenty smooth at max zoom 2.5

  for (let i = 0; i <= N; i++) {

    const t = i / N, u = 1 - t;

    pts.push({

      x: u * u * u * p1.x + 3 * u * u * t * c1.x + 3 * u * t * t * c2.x + t * t * t * p2.x,

      y: u * u * u * p1.y + 3 * u * u * t * c1.y + 3 * u * t * t * c2.y + t * t * t * p2.y,

    });

  }

  return pts;

}



function strokePts(pts) {

  cx.beginPath();

  cx.moveTo(pts[0].x, pts[0].y);

  for (let i = 1; i < pts.length; i++) cx.lineTo(pts[i].x, pts[i].y);

  cx.stroke();

}



function distToPath(pts, wx, wy) {

  let best = Infinity;

  for (let i = 0; i < pts.length - 1; i++) {

    const a = pts[i], b = pts[i + 1];

    const vx = b.x - a.x, vy = b.y - a.y;

    const len2 = vx * vx + vy * vy;

    const t = len2 ? Math.max(0, Math.min(1, ((wx - a.x) * vx + (wy - a.y) * vy) / len2)) : 0;

    best = Math.min(best, Math.hypot(a.x + t * vx - wx, a.y + t * vy - wy));

  }

  return best;

}



// ----------------------------------------------------------------- rendering



function draw(now) {

  drawNow = now;

  night = settings.dayNight ? FX.nightDepth(state.time ?? 0) : 0;

  canvas.width = canvas.clientWidth; canvas.height = canvas.clientHeight;

  cx.fillStyle = '#0a0c12';

  cx.fillRect(0, 0, canvas.width, canvas.height);

  cx.save();

  cx.translate(cam.x, cam.y);

  cx.scale(cam.z, cam.z);



  FX.manta(cx, state.time ?? 0, S.WORLD_W * T, S.WORLD_H * T);

  drawGrid();

  cx.restore();

  FX.nightTint(cx, canvas.width, canvas.height, night);   // darkens background, manta and grid only

  cx.save();

  cx.translate(cam.x, cam.y);

  cx.scale(cam.z, cam.z);

  for (const w of state.wires) drawWire(w, now);

  if (ui.mode === 'wire' && ui.wireFrom) drawWirePreview();

  for (const n of state.nodes) drawNode(n);

  FX.drawPulses(cx, now);

  FX.drawParticles(cx, now);

  if (ui.mode === 'place' && ui.placeKey) drawGhost();

  cx.restore();



}



function drawGrid() {

  // Below this zoom the lines sit closer together (2.56px apart at the 0.08 floor) than the

  // 1px stroke width, so upwards of a thousand stroke() calls paint ~39% of the screen and it

  // reads as a flat wash, not a grid. Skip the lines; the world-border strokeRect below still

  // shows the map's extent.

  if (cam.z >= 0.15) {

    const tl = toWorld(0, 0), br = toWorld(canvas.width, canvas.height);

    const x0 = Math.max(0, Math.floor(tl.x / T)), x1 = Math.min(S.WORLD_W, Math.ceil(br.x / T));

    const y0 = Math.max(0, Math.floor(tl.y / T)), y1 = Math.min(S.WORLD_H, Math.ceil(br.y / T));

    for (let gx = x0; gx <= x1; gx++) {

      cx.strokeStyle = gx % 8 === 0 ? 'rgba(77,216,255,0.10)' : 'rgba(77,216,255,0.04)';

      cx.lineWidth = 1 / cam.z;

      cx.beginPath(); cx.moveTo(gx * T, y0 * T); cx.lineTo(gx * T, y1 * T); cx.stroke();

    }

    for (let gy = y0; gy <= y1; gy++) {

      cx.strokeStyle = gy % 8 === 0 ? 'rgba(77,216,255,0.10)' : 'rgba(77,216,255,0.04)';

      cx.beginPath(); cx.moveTo(x0 * T, gy * T); cx.lineTo(x1 * T, gy * T); cx.stroke();

    }

  }

  cx.strokeStyle = 'rgba(77,216,255,0.35)';

  cx.lineWidth = 2 / cam.z;

  cx.strokeRect(0, 0, S.WORLD_W * T, S.WORLD_H * T);

}



function panel(x, y, w, h, edge, glow) {

  cx.beginPath();

  cx.roundRect(x, y, w, h, 6);

  cx.fillStyle = 'rgba(14,19,29,0.92)';

  cx.fill();

  cx.shadowColor = edge; cx.shadowBlur = glow * (1 + night);

  cx.strokeStyle = edge; cx.lineWidth = 1.6 / cam.z + 0.4;

  cx.stroke();

  cx.shadowBlur = 0;

}



const GLYPH = {};

for (const [k, d] of Object.entries(ICON_PATH)) GLYPH[k] = new Path2D(d);

const glyphKind = (port) => (port.kind === 'resource' ? 'ore' : port.kind);



// Ring in the kind colour; the kind glyph inside it, scaled from the 16-unit icon box to ~7px.

// 1x1 logistics tiles keep the old filled dot for inputs — a 7px glyph is unreadable there.

function drawPort(node, port, def) {

  const p = portPos(node, port);

  const col = KIND_COLOR[port.kind];

  cx.beginPath(); cx.arc(p.x, p.y, 7, 0, 7);

  cx.fillStyle = '#0a0c12'; cx.fill();

  cx.lineWidth = 2; cx.strokeStyle = col;

  cx.shadowColor = col; cx.shadowBlur = 6;

  cx.stroke(); cx.shadowBlur = 0;

  if (def.type === 'logistic') {

    if (port.dir === 'in') { cx.beginPath(); cx.arc(p.x, p.y, 2, 0, 7); cx.fillStyle = col; cx.fill(); }

    return;

  }

  const g = GLYPH[glyphKind(port)];

  if (!g) return;

  cx.save();

  cx.translate(p.x - 3.5, p.y - 3.5); cx.scale(7 / 16, 7 / 16);

  cx.lineWidth = 2.2; cx.strokeStyle = col; cx.stroke(g);

  cx.restore();

}



// Attached wires for a port: the far port's resource (for unpinned ports like a container's

// out0) and the summed flow. Called per visible port per frame; state.wires is small.

// ponytail: linear scan; index by node id if wire counts ever make this show in a profile.

function portLink(node, port) {

  let res = port.res ?? null, flow = 0, attached = false;

  for (const w of state.wires) {

    const end = w.a.n === node.id && w.a.p === port.id ? w.b : w.b.n === node.id && w.b.p === port.id ? w.a : null;

    if (!end) continue;

    attached = true; flow += w.flow ?? 0;

    if (!res) { const far = state.nodes.find((q) => q.id === end.n); res = (far && S.getPort(far, end.p, ctx)?.res) ?? null; }

  }

  return { res, flow, attached };

}



// Last-seen light per node id, for pulses. Cleared whenever `state` is replaced so a loaded

// save does not fire a ring per node; a node's first frame sets without pulsing. Ids come from

// state.nextId and are never reused, so stale entries are harmless. // ponytail: never pruned

const lastLight = new Map();

let drawNow = 0;

let night = 0;



function drawNode(n) {

  const def = ctx.catalog[n.key];

  const r = nodePx(n);

  const light = S.lightOf(n, def);

  const prev = lastLight.get(n.id);

  if (prev !== undefined && prev !== light) FX.pulse(r, LIGHT_COLOR[light] ?? TYPE_COLOR[def.type], drawNow);

  lastLight.set(n.id, light);

  const color = LIGHT_COLOR[light] ?? TYPE_COLOR[def.type] ?? '#4dd8ff';



  if (def.type === 'deposit') {

    const st = DEP_STYLE[n.cat];

    cx.beginPath(); cx.roundRect(r.x + 2, r.y + 2, r.w - 4, r.h - 4, 8);

    cx.fillStyle = st.fill; cx.fill();

    cx.strokeStyle = st.edge; cx.lineWidth = 1.2; cx.setLineDash([4, 3]);

    cx.stroke(); cx.setLineDash([]);

    FX.shimmer(cx, r.x, r.y, r.w, r.h, drawNow);

    cx.fillStyle = st.edge; cx.font = '14px monospace'; cx.textAlign = 'center';

    cx.fillText(ctx.names[n.res] ?? n.res, r.x + r.w / 2, r.y + r.h / 2 - 2);

    cx.fillText(n.purity, r.x + r.w / 2, r.y + r.h / 2 + 9);

    for (const port of S.portsOf(n, ctx)) drawPort(n, port, def);

    if (ui.sel?.type === 'node' && ui.sel.id === n.id) selOutline(r.x - 3, r.y - 3, r.w + 6, r.h + 6);

    return;

  }



  panel(r.x + 1, r.y + 1, r.w - 2, r.h - 2, color, 10);



  cx.fillStyle = '#e8f6ff'; cx.font = 'bold 16px monospace'; cx.textAlign = 'center';

  cx.fillText(def.name, r.x + r.w / 2, r.y + 19, r.w - 10);

  const product = def.type === 'machine' && n.recipe && light === 'green'

    ? ctx.recipeByKey[n.recipe]?.products?.[0]?.[0] : null;

  let statusLine = product ? `→ ${ctx.names[product] ?? product}` : n.status;

  if (def.type === 'store' || def.type === 'miner') {

    const total = Object.values(n.buf).reduce((s, v) => s + v, 0);

    statusLine = `${n.status} · ${Math.floor(total)}`;

  }

  cx.fillStyle = light === 'red' ? LIGHT_COLOR.red : '#7a8aa0'; cx.font = '14px monospace';

  cx.textAlign = 'center';

  cx.fillText(statusLine, r.x + r.w / 2, r.y + 37, r.w - 8);



  // Progress bar. Machines have a real craft cycle; miners and generators run continuously,

  // so their bar cycles once per unit mined / burned — it reads as "working", not "how far".

  const fuel = def.type === 'generator' && Object.keys(def.burn ?? def.fuels ?? {}).find((k) => (n.buf[k] ?? 0) > 0);

  const prog = def.type === 'machine' && n.recipe ? n.progress

    : def.type === 'miner' && n.status === 'mining' ? (n.made ?? 0) % 1

    : fuel ? 1 - (n.buf[fuel] % 1) : null;

  if (prog != null) {

    const by = r.y + r.h - BAR_H;

    cx.fillStyle = '#152232';

    cx.fillRect(r.x + 8, by, r.w - 16, 5);

    cx.fillStyle = color;

    cx.fillRect(r.x + 8, by, (r.w - 16) * Math.min(1, prog), 5);

  }



  const ports = S.portsOf(n, ctx);

  for (const port of ports) drawPort(n, port, def);

  if (false) {

    // 2×2 tiles only have 21px of label width - text condensed to ~27% is unreadable.

    const maxW = r.w / 2 - 11;

    cx.font = '8px monospace';

    for (const side of ['W', 'E']) {

      const pitch = rowPitch(n, side);

      if (pitch < 10) continue;

      for (const port of ports) {

        if (port.side !== side) continue;

        const { res, flow, attached } = portLink(n, port);

        if (!attached) continue;

        const p = portPos(n, port);

        const left = side === 'W';

        cx.textAlign = left ? 'left' : 'right';

        const x = left ? r.x + 9 : r.x + r.w - 9;

        cx.fillStyle = '#cfe8ff';

        cx.fillText(`${res ? (ctx.names[res] ?? res) : port.kind} ${Math.round(flow * 60)}/min`, x, p.y + 3, maxW);

      }

    }

  }

  if (ui.sel?.type === 'node' && ui.sel.id === n.id) selOutline(r.x - 3, r.y - 3, r.w + 6, r.h + 6);

}



function selOutline(x, y, w, h) {

  cx.setLineDash([5, 4]); cx.strokeStyle = '#ffffffaa'; cx.lineWidth = 1.5 / cam.z;

  cx.strokeRect(x, y, w, h); cx.setLineDash([]);

}



function drawWire(w, now) {

  const ends = wireEnds(w);

  if (!ends) return;

  const pts = wirePath(ends[0], ends[1], w);

  const color = KIND_COLOR[w.kind];

  const selected = ui.sel?.type === 'wire' && ui.sel.id === w.id;

  cx.lineWidth = selected ? 3.5 : (w.kind === 'fluid' ? 3 : 2);

  cx.shadowColor = color; cx.shadowBlur = (selected ? 10 : 5) * (1 + night);

  if (w.kind === 'power') {

    cx.strokeStyle = color + 'cc';

    strokePts(pts);

  } else {

    cx.strokeStyle = color + '44';

    strokePts(pts);

    cx.shadowBlur = 0;

    const cap = S.wireCapacity(w, ctx);

    // ponytail: bbox cull, no spatial index

    const M = 10;

    const vtl = toWorld(0, 0), vbr = toWorld(canvas.width, canvas.height);

    let minX = pts[0].x, maxX = pts[0].x, minY = pts[0].y, maxY = pts[0].y;

    for (const p of pts) { minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x); minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y); }

    const onScreen = maxX >= vtl.x - M && minX <= vbr.x + M && maxY >= vtl.y - M && minY <= vbr.y + M;

    if (onScreen) FX.flow(cx, w, pts, (w.flow ?? 0) / cap, 1 + (w.mark ?? 0) * 0.4, now, color);

  }

  cx.shadowBlur = 0;

  if (selected && w.style !== 'noodle') {

    for (let i = 0; i < w.pts.length; i++) {

      const p = w.pts[i];

      const s = 5 / cam.z + 2;

      cx.fillStyle = ui.sel.wp === i ? '#ffffff' : color;

      cx.fillRect(p.x - s / 2, p.y - s / 2, s, s);

    }

  }

}



function drawWirePreview() {

  const from = ui.wireFrom;

  const p1 = portPos(from.node, from.port);

  const p2 = ui.mouse;

  const over = portAt(p2.x, p2.y);

  const ok = over && S.canConnect(from.node, from.port.id, over.node, over.port.id, state, ctx);

  cx.strokeStyle = ok ? KIND_COLOR[from.port.kind] : (over ? '#ff7675' : KIND_COLOR[from.port.kind] + '66');

  cx.lineWidth = 2; cx.setLineDash([5, 5]);

  strokePts(wirePath(p1, over ? portPos(over.node, over.port) : p2, { style: settings.wireStyle, pts: [] }));

  cx.setLineDash([]);

}



function drawGhost() {

  const def = ctx.catalog[ui.placeKey];

  const gx = Math.round(ui.mouse.x / T - def.size / 2);

  const gy = Math.round(ui.mouse.y / T - def.size / 2);

  const chk = S.canPlace(state, ui.placeKey, gx, gy, ctx);

  const px = (chk.ok ? chk.snap.x : gx) * T, py = (chk.ok ? chk.snap.y : gy) * T;

  cx.globalAlpha = 0.55;

  panel(px, py, def.size * T, def.size * T, chk.ok ? '#58d68d' : '#ff7675', 12);

  cx.globalAlpha = 1;

  ui.hint = chk.ok ? `click to place ${def.name} · shift = multi · esc = cancel` : (chk.reason ?? '');

}







// BC adapter. Geometry and drawing above are retained from the pinned Gridworks UI.

// No render frame ever advances the world. The API snapshot is the only game state.

export function configure(model){ctx=model;}

export function setSnapshot(snapshot){state=snapshot; if(ui.wireFrom){

 const n=state.nodes.find(n=>n.id===ui.wireFrom.node.id);

 const p=n && S.getPort(n,ui.wireFrom.port.id,ctx);

 if(n&&p)ui.wireFrom={node:n,port:p}; else cancel();

} repaint();}

export function repaint(){if(!state||!ctx)return;

 cam.z=Math.min((canvas.clientWidth-48)/(S.WORLD_W*T),(canvas.clientHeight-48)/(S.WORLD_H*T));

 cam.x=(canvas.clientWidth-S.WORLD_W*T*cam.z)/2;

 cam.y=(canvas.clientHeight-S.WORLD_H*T*cam.z)/2;

 draw((state.time||0)*1000);

}

export function hit(e){const r=canvas.getBoundingClientRect();const p=toWorld(e.clientX-r.left,e.clientY-r.top);

 ui.mouse=p;return {point:p,port:portAt(p.x,p.y),node:nodeAt(p.x,p.y),wire:wireAt(p.x,p.y)};

}

export function hover(e){hit(e);repaint();}

export function choose(sel){ui.sel=sel;repaint();}

export function placing(key){ui.mode='place';ui.placeKey=key;ui.wireFrom=null;repaint();}

export function cancel(){ui.mode='idle';ui.placeKey=null;ui.wireFrom=null;repaint();}

export function clickIntent(e){const h=hit(e);

 if(ui.mode==='place'){

   const size=ctx.catalog[ui.placeKey].size;

   return {action:{type:'place',key:ui.placeKey,x:Math.round(h.point.x/T-size/2),y:Math.round(h.point.y/T-size/2)}};

 }

 if(h.port){

   if(!ui.wireFrom){ui.mode='wire';ui.wireFrom=h.port;repaint();return {message:'Choose a matching destination port.'};}

   const a={n:ui.wireFrom.node.id,p:ui.wireFrom.port.id},b={n:h.port.node.id,p:h.port.port.id};cancel();

   return {action:{type:'connect',a,b}};

 }

 if(h.node){cancel();const selection={type:'node',id:h.node.id};choose(selection);return {selection};}

 if(h.wire){cancel();const selection={type:'wire',id:h.wire.id};choose(selection);return {selection};}

 cancel();choose(null);return {selection:null};

}

