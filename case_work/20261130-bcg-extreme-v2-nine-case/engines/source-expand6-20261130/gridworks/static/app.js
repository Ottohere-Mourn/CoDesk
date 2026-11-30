import * as view from './renderer.js';

const $=id=>document.getElementById(id);
const actor=new URLSearchParams(location.search).get('actor')==='B'?'B':'A';
let state=null,model=null,selected=null,busy=false,pending=null;
const message=(text,error=false)=>{$('message').textContent=text;$('message').classList.toggle('error',error);};
const count=n=>Number(n||0).toFixed(1).replace(/\.0$/,'');
function snapshot(s){if(state&&s.revision<state.revision)return;state=s;view.setSnapshot(s);hud();inspect();}
function locked(){return busy||pending!==null||!state||state.status!=='running';}
function hud(){
 if(!state)return;
 $('step').textContent=`STEP ${state.step}/${state.limits.max_steps}`;
 $('revision').textContent=`REV ${state.revision}`;
 $('power').textContent=`POWER ${count(state.power.demand)} / ${count(state.power.supply)} MW`;
 $('plates').textContent=count(state.shipped['iron-plate']);$('rods').textContent=count(state.shipped['iron-rod']);
 const cs=state.nodes.filter(n=>n.key==='constructor').length, ss=state.nodes.filter(n=>n.key==='storage-container').length;
 const maxConstructors=state.limits.buildings.constructor,maxStorage=state.limits.buildings['storage-container'];
 $('allocation').textContent=`Constructors ${cs}/${maxConstructors} · Storage ${ss}/${maxStorage} · ${state.bounds.width} × ${state.bounds.height} site`;
 $('constructor').disabled=locked()||cs>=maxConstructors;$('storage').disabled=locked()||ss>=maxStorage;
 $('advance').disabled=busy||!state||state.status!=='running';
 $('advance').textContent=pending?'Retry request':'Advance +4s';
 $('clock').textContent=state.status==='running'?'Clock advances on accepted actions only':'Step budget reached';
}
function element(tag,text,cls){const e=document.createElement(tag);if(text)e.textContent=text;if(cls)e.className=cls;return e;}
function button(label,action,cls){const b=element('button',label,cls);b.disabled=locked();b.onclick=()=>submit(action);return b;}
function inspect(){
 const box=$('inspector');box.replaceChildren();
 if(!state||!selected){box.append(element('h2','Workshop'),element('p','Click a machine to inspect it.'),element('p','Click an output port, then a matching input. Yellow ports connect power.'));return;}
 if(selected.type==='wire'){
  const w=state.wires.find(w=>w.id===selected.id);
  if(!w){selected=null;inspect();return;}
  box.append(element('h2',`${w.kind.toUpperCase()} link`),element('p',`#${w.a.n} ${w.a.p} → #${w.b.n} ${w.b.p}`,'details'),element('p',`Last flow: ${count(w.flow*60)} / min`),button('Disconnect',{type:'disconnect',wire:w.id},'danger'));return;
 }
 const n=state.nodes.find(n=>n.id===selected.id);
 if(!n){selected=null;inspect();return;}
 const def=model.catalog[n.key];box.append(element('h2',`${def.name} #${n.id}`),element('p',n.status||'Ready'));
 if(def.draw)box.append(element('p',`${def.draw} MW · Supply ${Math.round((n.ratio||0)*100)}%`,'details'));
 if(def.type==='machine'){
  const label=element('label','Recipe');label.htmlFor='recipe';const select=element('select');select.id='recipe';select.disabled=locked();
  const empty=element('option','Choose recipe');empty.value='';empty.disabled=true;select.append(empty);
  for(const [key,r] of Object.entries(model.recipeByKey))if(r.category===def.cat){const option=element('option',r.name);option.value=key;select.append(option);}
  select.value=n.recipe||'';select.onchange=()=>submit({type:'recipe',node:n.id,recipe:select.value});box.append(label,select);
 }
 for(const [resource,amount] of Object.entries(n.buf).filter(([,n])=>n>0.01).slice(0,4)){
  const row=element('div',null,'buf-row');row.append(element('span',model.names[resource]||resource),element('strong',count(amount)));box.append(row);
 }
 const link=state.wires.filter(w=>w.a.n===n.id||w.b.n===n.id);
 if(link.length){const select=element('select');select.setAttribute('aria-label','Attached connection');
  const option=element('option','Inspect a connection…');option.value='';select.append(option);
  for(const w of link){const o=element('option',`#${w.id} ${w.kind}: ${w.a.n} → ${w.b.n}`);o.value=w.id;select.append(o);}
  select.onchange=()=>{if(!select.value)return;selected={type:'wire',id:Number(select.value)};view.choose(selected);inspect();};box.append(select);
 }
 if(!n.fixed)box.append(button('Remove facility',{type:'remove',node:n.id},'danger'));
 else box.append(element('p','Anchored facility. Links remain editable.','details'));
}
async function send(request){
 const input=$('actor-token'),token=input.value.trim();
 if(!token){message('Enter your private bearer token before submitting.',true);return;}
 input.value='';
 busy=true;hud();inspect();
 try{
  const response=await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json','Authorization':`Bearer ${token}`},body:JSON.stringify(request)});
  const result=await response.json();
  if(response.status>=500)throw new Error('Authority could not confirm persistence');
  pending=null;
  if(result.state)snapshot(result.state);
  if(result.ok){view.cancel();message(`Applied · step ${result.state.step}${result.replayed?' (retry: not applied twice)':''}`);}
  else{view.cancel();message(result.retry_after_sec?`${result.message} Retry after ${result.retry_after_sec}s.`:(result.message||result.code),true);}
 }catch(error){pending=request;message('Connection interrupted. Retry the SAME request; do not issue a new action.',true);}
 finally{busy=false;hud();inspect();}
}
async function submit(action){
 if(locked())return;
 const request={actor,request_id:crypto.randomUUID(),expected_revision:state.revision,action};
 pending=request;await send(request);
}
$('advance').onclick=()=>pending?send(pending):submit({type:'advance'});
$('constructor').onclick=()=>{if(!locked()){view.placing('constructor');message('Click an empty 3 × 3 area.');}};
$('storage').onclick=()=>{if(!locked()){view.placing('storage-container');message('Click an empty 2 × 2 area.');}};
$('cancel').onclick=()=>{view.cancel();message(pending?'A request is unresolved. Use Retry request.':'Tool cancelled.');};
$('canvas').addEventListener('mousemove',e=>view.hover(e));
$('canvas').addEventListener('click',e=>{
 if(locked())return;const result=view.clickIntent(e);
 if(result.action)submit(result.action);
 else if('selection'in result){selected=result.selection;inspect();}
 else if(result.message)message(result.message);
});
window.addEventListener('keydown',e=>{if(e.key==='Escape'){view.cancel();message('Tool cancelled.');}});
window.addEventListener('resize',()=>view.repaint());
async function poll(){
 try{const r=await fetch('/api/state');if(!r.ok)throw new Error('Read failed');const s=await r.json();if(!busy)snapshot(s);}
 catch(error){if(!busy)message('Local authority is unavailable. No production runs while disconnected.',true);}
 finally{setTimeout(poll,1200);} // polling reads only; it NEVER ticks the world
}
try{
 const scenarioResponse=await fetch('/api/scenario');if(!scenarioResponse.ok)throw new Error('Scenario unavailable');
 const scenario=await scenarioResponse.json();$('scenario').textContent=`${scenario.scenario.scenario_id} · SHA256 ${scenario.scenario_sha256.slice(0,16)}`;
 const response=await fetch('/catalog.json');if(!response.ok)throw new Error('Catalog unavailable');
 model=await response.json();view.configure(model);
 const initial=await fetch('/api/state');if(!initial.ok)throw new Error('Authority unavailable');snapshot(await initial.json());
 message('Build, select a recipe, connect matching ports. Every accepted action advances 4 seconds.');poll();
}catch(error){message(`Startup failed: ${error.message}`,true);}
