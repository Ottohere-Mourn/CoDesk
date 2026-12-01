let view=null;
const $=id=>document.getElementById(id);
function token(){return $('token').value.trim()}
async function refresh(){if(!token()){ $('status').textContent='Paste your runtime token first'; return; } const r=await fetch('/api/state',{headers:{Authorization:'Bearer '+token()},cache:'no-store'}); const j=await r.json(); if(!r.ok){$('status').textContent='HTTP '+r.status+' '+(j.error||'');return;} view=j; render(); $('status').textContent='Connected as Actor '+j.actor+' | revision '+j.revision; }
function card(text,cls){const d=document.createElement('div');d.className='card '+(cls||'');d.textContent=text;return d;}
function render(){if(!view)return;const p=view.public;$('public').textContent='Actor '+view.actor+' | score '+p.score+'/18 | stacks '+JSON.stringify(p.stacks)+' | fuses '+p.fuses+' | clue tokens '+p.hint_tokens+'/6 | step '+view.step+'/'+view.step_budget;
 $('partner').replaceChildren(...view.partner_hand.map(c=>card(c.color+' '+c.rank,c.color)));
 $('own').replaceChildren(...view.own_hint_memory.map((c,i)=>card('slot '+i+': '+(c.color||'?')+' / '+(c.rank??'?'),'back')));
 const a=$('actions');a.replaceChildren(); for(let i=0;i<view.own_hand_count;i++){const b=document.createElement('button');b.textContent='Play own slot '+i;b.onclick=()=>send({type:'play',index:i});a.append(b);const d=document.createElement('button');d.textContent='Discard own slot '+i;d.onclick=()=>send({type:'discard',index:i});a.append(d);}
 for(const value of ['red','blue','white']){const b=document.createElement('button');b.textContent='Hint '+value;b.onclick=()=>send({type:'hint',attribute:'color',value});a.append(b);}
 for(const value of [1,2,3]){const b=document.createElement('button');b.textContent='Hint rank '+value;b.onclick=()=>send({type:'hint',attribute:'rank',value});a.append(b);}}
async function send(action){if(!view)return;const body={request_id:'hanabi-'+Date.now()+'-'+Math.random().toString(16).slice(2),expected_revision:view.revision,action};const r=await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+token()},body:JSON.stringify(body)});const j=await r.json();$('message').textContent='HTTP '+r.status+' '+(j.message||j.error||'');await refresh();}
$('connect').onclick=refresh;
