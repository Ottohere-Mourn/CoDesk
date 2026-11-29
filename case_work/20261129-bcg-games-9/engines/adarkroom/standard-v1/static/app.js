// Original village income table; all amounts below are read from the authority.
import {connect,locked,submit} from './client.js';
const $=id=>document.getElementById(id);
const notes={gatherer:'+1 wood',hunter:'+0.5 fur, +0.5 meat',tanner:'5 fur → 1 leather',charcutier:'5 meat + 5 wood → 1 cured meat'};
function element(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function button(label,action,disabled,aria){const b=element('button',label);b.disabled=disabled||locked();b.setAttribute('aria-label',aria||label);b.onclick=()=>submit(action);return b;}
function render(s){
 $('scenario').textContent=`${s.scenario_id} · SHA256 ${s.scenario_sha256.slice(0,16)}`;
 $('population').textContent=`${s.population} villagers`;$('capacity').textContent=`${s.limits.stock_cap} maximum each`;
 $('jobs').replaceChildren();
 for(const [job,count]of Object.entries(s.workers)){
  const row=element('div',undefined,'job'),title=element('div',job),stalled=s.stalled[job];
  title.append(element('small',notes[job]+(stalled?` · ${stalled} waiting`:''),stalled?'stalled':''));row.append(title);
  if(job==='gatherer'){row.append(element('span',''),element('strong',String(count)),element('span',''));}
  else{row.append(button('−',{type:'assign',from_job:job,to_job:'gatherer'},count===0,`Remove one ${job}`),element('strong',String(count)),button('+',{type:'assign',from_job:'gatherer',to_job:job},s.workers.gatherer===0,`Add one ${job}`));}
  $('jobs').append(row);
 }
 $('inventory').replaceChildren();for(const [name,amount]of Object.entries(s.stores)){const row=element('div',undefined,'stock');row.append(element('span',name),element('strong',String(amount)));$('inventory').append(row);}
 $('shipments').replaceChildren();for(const product of ['leather','cured meat']){const row=element('div',undefined,'shipment');row.append(element('span',`${product} · sent ${s.shipped[product]}`));for(const quantity of [1,10])row.append(button(`Send ${quantity}`,{type:'ship',product,quantity},s.stores[product]<quantity,`Send ${quantity} ${product}`));$('shipments').append(row);}
 $('reserve').textContent=`Forest reserves: wood ${s.reserve.wood} · fur ${s.reserve.fur} · meat ${s.reserve.meat} | ${s.population} villagers total`;
}
await connect(render);
