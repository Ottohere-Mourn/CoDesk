// Modified micropolisJS tile rendering (GPLv3). Native atlas; authoritative state only.
import {connect,current,locked,submit,message} from './client.js';
const $=id=>document.getElementById(id),canvas=$('canvas'),ctx=canvas.getContext('2d');
const sheet=new Image();let ready=false,tool='inspect',hover=null;
const cell=40;let lots=[];const scenarioResponse=await fetch('/api/scenario');if(!scenarioResponse.ok)throw new Error('Scenario unavailable');const scenarioEnvelope=await scenarioResponse.json(),scenario=scenarioEnvelope.scenario;lots=scenario.lots;$('scenario').textContent=`${scenario.scenario_id} · SHA256 ${scenarioEnvelope.scenario_sha256.slice(0,16)}`;
sheet.onload=()=>{ready=true;draw();};sheet.onerror=()=>message('Local tile atlas missing. Check the static bundle.',true);sheet.src='/tiles.png';
const inside=(x,y,z)=>x>=z.x&&x<z.x+3&&y>=z.y&&y<z.y+3;
function tile(id,x,y){if(ready)ctx.drawImage(sheet,(id%32)*16,Math.floor(id/32)*16,16,16,x*cell,y*cell,cell,cell);}
function building(center,size,x,y){let id=center-size-1;for(let yy=0;yy<size;yy++)for(let xx=0;xx<size;xx++)tile(id++,x+xx,y+yy);}
function segments(cells,color,width){const set=new Set(cells.map(p=>p.join(',')));ctx.strokeStyle=color;ctx.lineWidth=width;ctx.beginPath();for(const [x,y]of cells){const a=x*cell+20,b=y*cell+20;ctx.moveTo(a-3,b);ctx.lineTo(a+3,b);for(const [dx,dy]of [[1,0],[0,1]])if(set.has(`${x+dx},${y+dy}`)){ctx.moveTo(a,b);ctx.lineTo(a+dx*cell,b+dy*cell);}}ctx.stroke();}
function draw(){
 const s=current();if(!s)return;ctx.imageSmoothingEnabled=false;
 ctx.fillStyle='#91a66d';ctx.fillRect(0,0,960,560);
 for(let y=0;y<scenario.height;y++)for(let x=0;x<scenario.width;x++){tile(0,x,y);ctx.strokeStyle='#3e63322b';ctx.lineWidth=1;ctx.strokeRect(x*cell,y*cell,cell,cell);}
 for(const [x,y]of lots){ctx.fillStyle='#c8d6a933';ctx.fillRect(x*cell,y*cell,120,120);ctx.setLineDash([6,5]);ctx.strokeStyle='#e7ecbf';ctx.lineWidth=2;ctx.strokeRect(x*cell+2,y*cell+2,116,116);ctx.setLineDash([]);}
 if(!s.plant){ctx.fillStyle='#66dd9944';ctx.fillRect(cell,cell,160,160);ctx.setLineDash([7,5]);ctx.strokeStyle='#79ffad';ctx.lineWidth=3;ctx.strokeRect(cell+2,cell+2,156,156);ctx.setLineDash([]);}
 for(const [x,y]of s.roads)tile(66,x,y);segments(s.roads,'#697071',14);segments(s.roads,'#c3c5a4',2);
 for(const [x,y]of s.wires)tile(210,x,y);segments(s.wires,s.power.overload?'#ff695d':'#ffe690',3);
 if(s.plant)building(750,4,s.plant.x,s.plant.y);
 ctx.fillStyle='#152b29e8';ctx.fillRect(40,200,210,31);ctx.fillStyle='#fff1bd';ctx.font='bold 20px sans-serif';ctx.fillText(`PLANT ${s.plant?'BUILT':'NOT BUILT'} · POWER ${s.power.supply}`,55,222);
 for(const z of s.zones){
  building(z.kind==='residential'?244:616,3,z.x,z.y);
  ctx.strokeStyle=z.active?'#48eea0':z.powered?'#f5d878':'#ff785c';ctx.lineWidth=3;ctx.strokeRect(z.x*cell+2,z.y*cell+2,116,116);
  ctx.fillStyle='#142720e8';ctx.fillRect(z.x*cell,z.y*cell+84,120,36);ctx.fillStyle='#f8fff2';ctx.font='bold 17px sans-serif';ctx.fillText(z.active?`${z.progress}/${scenario.commission_ticks} ticks`:!z.powered?'NO POWER':'NO ROAD',z.x*cell+5,z.y*cell+106);
  ctx.fillStyle='#65dfab';ctx.fillRect(z.x*cell,z.y*cell+116,120*z.progress/scenario.commission_ticks,4);
 }
 ctx.fillStyle='#152b29';ctx.fillRect(0,8*cell,86,27);ctx.fillStyle='#fff';ctx.font='bold 17px sans-serif';ctx.fillText('ENTRY →',3,8*cell+20);
 if(hover){let [x,y]=hover,size=1;if(['residential','industrial'].includes(tool)){const p=lots.find(([lx,ly])=>x>=lx&&x<lx+3&&y>=ly&&y<ly+3);if(p)[x,y]=p;size=3;}ctx.strokeStyle='#fff';ctx.lineWidth=3;ctx.strokeRect(x*cell+2,y*cell+2,size*cell-4,size*cell-4);}
}
function render(s){
 $('cash').textContent=`$${s.cash}`;$('power').textContent=`POWER ${s.power.demand}/${s.power.supply}${s.power.overload?' OVERLOAD':''}`;
 $('services').textContent=`${s.zones.filter(z=>z.active&&z.progress===scenario.commission_ticks).length} commissioned · ${s.zones.length}/${lots.length} lots`;
 for(const b of document.querySelectorAll('[data-tool]'))b.disabled=locked();draw();
}
function point(e){const r=canvas.getBoundingClientRect();return [Math.floor((e.clientX-r.left)/r.width*scenario.width),Math.floor((e.clientY-r.top)/r.height*scenario.height)];}
for(const b of document.querySelectorAll('[data-tool]'))b.onclick=()=>{if(locked())return;tool=b.dataset.tool;for(const n of document.querySelectorAll('[data-tool]'))n.classList.toggle('selected',n===b);message(tool==='inspect'?'Click a zone to inspect services.':tool.startsWith('erase')?'Demolition costs $1; no refund. Shared infrastructure affects every zone.':'Click a cell to build. Homes and industry use marked 3 × 3 lots.');draw();};
canvas.addEventListener('mousemove',e=>{hover=point(e);draw();});canvas.addEventListener('mouseleave',()=>{hover=null;draw();});
canvas.addEventListener('click',e=>{
 if(locked())return;let [x,y]=point(e);if(x<0||y<0||x>=24||y>=14)return;
 if(tool==='inspect'){const z=current().zones.find(z=>inside(x,y,z));$('selection').textContent=z?`${z.kind} #${z.id} · Road ${z.road_access?'OK':'missing'} · Power ${z.powered?'OK':'missing'} · ${z.progress}/18`:`Cell ${x},${y}`;return;}
 if(tool.startsWith('erase-')){submit({type:'bulldoze',layer:tool.slice(6),x,y});return;}
 if(['residential','industrial'].includes(tool)){const p=lots.find(([lx,ly])=>x>=lx&&x<lx+3&&y>=ly&&y<ly+3);if(p)[x,y]=p;}
 submit({type:'build',kind:tool,x,y});
});
await connect(render);
