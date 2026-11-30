// Presentation-only client. All authoritative mutations go through the local API.

const $=id=>document.getElementById(id);

const actor=new URLSearchParams(location.search).get('actor')==='B'?'B':'A';

let state=null,busy=false,pending=null,render=()=>{};let maxSteps=200;
export const current=()=>state;

export const locked=()=>busy||pending!==null||!state||state.status!=='running';

export function message(text,error=false){$('message').textContent=text;$('message').classList.toggle('error',error);}

function refresh(){

 if(state){maxSteps=state.limits.max_steps;$('step').textContent=`STEP ${state.step}/${maxSteps}`;$('revision').textContent=`REV ${state.revision}`;render(state);}
 $('advance').disabled=busy||!state||(!pending&&state.status!=='running');

 $('advance').textContent=pending?'Retry request':'Advance 1 tick';

}

function snapshot(next){if(state&&next.revision<state.revision)return;state=next;refresh();}

async function send(request){
 if(busy)return;
 const input=$('actor-token'),token=input.value.trim();
 if(!token){message('Enter your private bearer token before submitting.',true);return;}
 input.value='';
 busy=true;refresh();
 try{
  const response=await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json','Authorization':`Bearer ${token}`},body:JSON.stringify(request)});
  const result=await response.json();

  if(response.status>=500)throw new Error('Unconfirmed persistence');

  pending=null;if(result.state)snapshot(result.state);

  message(result.ok?`Applied at step ${result.state.step}${result.replayed?' (retry; not repeated)':''}`:(result.retry_after_sec?`${result.message} Retry after ${result.retry_after_sec}s.`:(result.message||result.code)),!result.ok);
 }catch(error){pending=request;message('Response lost. Retry keeps the SAME request; no duplicate work.',true);}

 finally{busy=false;refresh();}

}

export async function submit(action){

 if(locked())return;

 pending={actor,request_id:crypto.randomUUID(),expected_revision:state.revision,action};

 await send(pending);

}

$('advance').onclick=()=>pending?send(pending):submit({type:'advance'});

async function poll(){

 try{const r=await fetch('/api/state');if(!r.ok)throw new Error('Read failed');if(!busy)snapshot(await r.json());}

 catch(error){if(!busy)message('Local authority unavailable. The world does not run in the background.',true);}

 finally{setTimeout(poll,1200);} // Read-only refresh; never advances the simulation.

}

export async function connect(renderer){

 render=renderer;

 try{const r=await fetch('/api/state');if(!r.ok)throw new Error('Read failed');snapshot(await r.json());message('Every accepted action advances one tick. Waiting changes nothing.');poll();}

 catch(error){message(`Startup failed: ${error.message}. Reload after starting the service.`,true);}

}

