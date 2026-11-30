// Adapted from Gridworks src/sim.js, MIT. Read-only visual model.

export const TILE=32, WORLD_W=26, WORLD_H=14;

const ELEVATOR_ITEMS=[];

const kindOf=()=> 'item';

export function portsOf(node, ctx) {

  const def = ctx.catalog[node.key];

  const ports = [];

  const inP = (id, kind, res, i) => ports.push({ id, dir: 'in', kind, res, side: 'W', idx: i });

  const outP = (id, kind, res, i) => ports.push({ id, dir: 'out', kind, res, side: 'E', idx: i });

  if (def.type === 'miner') {

    inP('res0', 'resource', null, 0);

    outP('out0', def.minerCat === 'mineral' ? 'item' : 'fluid', node.depositRes ?? null, 0);

  } else if (def.type === 'deposit') {

    if (node.cat === 'plant') { outP('out0', 'item', null, 0); }

    else {

      const n = node.cat === 'water' ? { 0.5: 2, 1: 3, 2: 4 }[node.mult] : 1;

      for (let i = 0; i < n; i++) outP('out' + i, 'resource', node.res, i);

    }

  } else if (def.type === 'machine' && node.recipe) {

    const r = ctx.recipeByKey[node.recipe];

    r.ingredients.forEach(([res], i) => inP('in' + i, kindOf(res, ctx), res, i));

    r.products.forEach(([res], i) => outP('out' + i, kindOf(res, ctx), res, i));

  } else if (def.type === 'store') {

    inP('in0', def.storeKind, null, 0);

    outP('out0', def.storeKind, null, 0);

  } else if (def.type === 'generator') {

    if (def.burn) Object.keys(def.burn).forEach((res, i) => inP('in' + i, kindOf(res, ctx), res, i));

    else ports.push({ id: 'in0', dir: 'in', kind: 'item', res: null, side: 'W', idx: 0,

                      accepts: Object.keys(def.fuels) });

  } else if (def.type === 'hub') {

    inP('in0', 'item', null, 0);



  } else if (def.type === 'elevator') {

    ports.push({ id: 'in0', dir: 'in', kind: 'item', res: null, side: 'W', idx: 0,

                 accepts: ELEVATOR_ITEMS });

  } else if (def.type === 'logistic') {

    for (let i = 0; i < def.nIn; i++) inP('in' + i, def.lkind, null, i);

    // Per-output rules (spec: smart splitter). `any` = anything no sibling claimed by item.

    const filters = def.nOut > 1 ? (node.filters ?? []) : [];

    const claimed = filters.filter((f) => f?.mode === 'item').map((f) => f.res);

    for (let i = 0; i < def.nOut; i++) {

      const f = filters[i] ?? { mode: 'any' };

      if (f.mode === 'item') ports.push({ id: 'out' + i, dir: 'out', kind: def.lkind, res: f.res, side: 'E', idx: i, mode: 'item' });

      // An overflow port gets no `excludes`: it carries whatever the non-overflow outputs left,

      // claimed or not — a blocked item output is exactly what overflow exists for.

      else ports.push({ id: 'out' + i, dir: 'out', kind: def.lkind, res: null, side: 'E', idx: i, mode: f.mode,

                        excludes: f.mode === 'any' && def.nOut > 1 ? claimed : undefined });

    }

  }

  if (def.draw > 0) ports.push({ id: 'pin', dir: 'in', kind: 'power', res: null, side: 'N', idx: 0 });

  if (def.powerOut > 0) ports.push({ id: 'pout', dir: 'out', kind: 'power', res: null, side: 'N', idx: 1 });

  return ports;

}



export function getPort(node, portId, ctx) {

  return portsOf(node, ctx).find((p) => p.id === portId);

}



const LIT_TYPES = new Set(['miner', 'machine', 'generator', 'store']);

const LIGHT_BY_STATUS = {

  'no power': 'red', 'no fuel': 'red', 'no recipe': 'red', 'no deposit': 'red',

  'waiting for input': 'yellow', 'output full': 'yellow', full: 'yellow',

  mining: 'green', crafting: 'green', generating: 'green', storing: 'green',

};

// A partially-supplied machine still reports 'crafting'; below this ratio it is visibly

// slowed and must not read as healthy.

export const THROTTLE_LIGHT = 0.95;



export function lightOf(node, def) {

  if (!LIT_TYPES.has(def.type)) return null;

  const light = LIGHT_BY_STATUS[node.status] ?? null;

  if (light !== 'green') return light;

  return (node.ratio ?? 1) < THROTTLE_LIGHT ? 'yellow' : 'green';

}





export const wireCapacity=()=>1;



export function canPlace(state,key,x,y,ctx){

 const size=ctx.catalog[key]?.size;

 const ok=!!size && Object.hasOwn(ctx.buildCaps,key) && Number.isInteger(x) && Number.isInteger(y)

   && x>=0 && y>=0 && x+size<=WORLD_W && y+size<=WORLD_H

   && state.nodes.filter(n=>n.key===key).length<ctx.buildCaps[key]

   && !state.nodes.some(n=>{const z=ctx.catalog[n.key].size;return x<n.x+z && n.x<x+size && y<n.y+z && n.y<y+size;});

 return {ok,snap:{x,y},reason:'Occupied, outside task area, or allocation used'};

}

export function canConnect(a,ap,b,bp,state,ctx){

 const p=getPort(a,ap,ctx),q=getPort(b,bp,ctx);

 return a.id!==b.id && p && q && p.kind===q.kind && (p.kind==='power'||p.dir!==q.dir)

   && (!p.res||!q.res||p.res===q.res);

}

