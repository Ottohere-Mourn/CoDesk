"""Reproducible offline asset assembly from pinned upstream; Python stdlib only."""
import json
from pathlib import Path
import shutil

from engine import CATALOG, RECIPES, ROOT, WIDTH, HEIGHT, BUILD_CAPS


def build():
    out = ROOT / "static"
    out.mkdir(exist_ok=True)
    src = ROOT / "upstream/src"
    for name in ("icons.js", "fx.js"):
        shutil.copyfile(src / name, out / name)
    shutil.copyfile(ROOT / "upstream/LICENSE", out / "UPSTREAM_LICENSE.txt")
    shutil.copyfile(ROOT / "upstream/Brand/brand/wordmark.svg", out / "wordmark.svg")
    # Presentation settings only. No localStorage, telemetry, clocks or simulation.
    (out / "settings.js").write_text("export const settings = {flow:true,pulses:false,bursts:false,dayNight:false,manta:false,wireStyle:'noodle'};\n", encoding="utf-8")
    catalog = {k: dict(v, key=k) for k, v in CATALOG.items()}
    catalog["miner-mk3"]["minerCat"] = "mineral"
    catalog["biomass-burner"]["fuels"] = {"wood": 100}
    catalog["splitter"].update(lkind="item", nIn=1, nOut=3)
    catalog["storage-container"]["storeKind"] = "item"
    catalog["deposit"]["name"] = "Iron ore"
    catalog["miner-mk3"]["name"] = "Mine III"
    catalog["biomass-burner"]["name"] = "30 MW"
    catalog["the-hub"]["name"] = "HUB"
    data = {"catalog": catalog, "recipeByKey": RECIPES,
            "names": {"iron-ore": "Iron ore", "iron-ingot": "Iron ingot", "iron-plate": "Iron plate", "iron-rod": "Iron rod", "wood": "Wood"},
            "belts": [{"rate": 60}], "bounds": {"width": WIDTH, "height": HEIGHT}, "buildCaps": BUILD_CAPS}
    (out / "catalog.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    sim = (src / "sim.js").read_text(encoding="utf-8")
    # Only read-only helpers are shipped. No upstream tick/newGame/save/import code.
    helpers = sim[sim.index("export function portsOf("):sim.index("export function canConnect(")]
    helpers += sim[sim.index("const LIT_TYPES"):sim.index("// ----------------------------------------------------------------------- tick")]
    helpers = helpers.replace("    inP('in1', 'fluid', null, 1);", "")
    model = f"// Adapted from Gridworks src/sim.js, MIT. Read-only visual model.\nexport const TILE=32, WORLD_W={WIDTH}, WORLD_H={HEIGHT};\n"
    model += "const ELEVATOR_ITEMS=[];\nconst kindOf=()=> 'item';\n" + helpers
    model += "\nexport const wireCapacity=()=>1;\n"
    model += """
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
"""
    (out / "model.js").write_text(model, encoding="utf-8")
    game = (src / "game.js").read_text(encoding="utf-8")
    code = game[:game.index("// ---------------------------------------------------------------- minimap")]
    code = code.replace("import * as S from './sim.js';", "import * as S from './model.js';")
    code = code.replace("import { settings, saveSettings } from './settings.js';", "import { settings } from './settings.js';")
    start, end = code.index("const SAVE_KEY"), code.index("const KIND_COLOR")
    code = code[:start] + code[end:]
    code = code.replace("let ctx, state;", "let ctx, state;")
    code = code.replace("canvas.width = innerWidth; canvas.height = innerHeight;", "canvas.width = canvas.clientWidth; canvas.height = canvas.clientHeight;")
    code = code.replace("  drawMinimap();", "")
    code = code.replace("cx.font = 'bold 10px monospace'", "cx.font = 'bold 16px monospace'")
    code = code.replace("cx.font = '9px monospace'", "cx.font = '14px monospace'")
    code = code.replace("r.y + 14, r.w - 10", "r.y + 19, r.w - 10")
    # Tiny per-port text duplicates the large inspector; omit rather than squeeze it.
    code = code.replace("if (def.type !== 'logistic' && def.size >= 3)", "if (false)")
    code = code.replace("r.y + 25, r.w - 8", "r.y + 37, r.w - 8")
    code = code.replace("const HEADER = 28;", "const HEADER = 40;")
    code = code.replace("cx.arc(p.x, p.y, 5, 0, 7)", "cx.arc(p.x, p.y, 7, 0, 7)")
    code += """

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
"""
    (out / "renderer.js").write_text("// Derived from Gridworks (MIT); offline BC adapter. See ../NOTICE.md.\n" + code, encoding="utf-8")
    print("Assembled offline renderer, read-only model, icons and catalog.")


if __name__ == "__main__":
    build()
