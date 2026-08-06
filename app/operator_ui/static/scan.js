const terminal=new Set(['completed','failed']);
async function refresh(){
 const r=await fetch(`/api/scans/${window.PI_SCAN_ID}`,{cache:'no-store'}); if(!r.ok)return;
 const data=await r.json(),run=data.run;
 const rs=document.getElementById('run-status'); rs.textContent=run.status; rs.className=`status ${run.status}`;
 document.getElementById('creative-count').textContent=run.discovered_creatives||0;
 document.getElementById('landing-count').textContent=run.discovered_landings||0;
 document.getElementById('elapsed').textContent=`${Math.round(Number(run.elapsed_seconds||0))}s`;
 data.stages.forEach(s=>{const el=document.querySelector(`[data-stage="${s.stage_key}"]`);if(!el)return;const st=el.querySelector('.status');st.textContent=s.status;st.className=`status ${s.status}`;const pct=s.items_total?Math.min(100,Math.round(s.items_completed/s.items_total*100)):0;el.querySelector('.progress i').style.width=`${pct}%`;el.querySelector('p').textContent=`${s.items_completed} / ${s.items_total} · ${s.last_message||'Waiting'}`;});
 const err=document.getElementById('scan-error'); if(run.error_message){err.hidden=false;err.textContent=run.error_message;}
 if(!terminal.has(run.status))setTimeout(refresh,1800);
}
refresh();
