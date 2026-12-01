'use strict';
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
function bar(value){const t=el('div',undefined,'track'),f=el('div',undefined,'fill');f.style.width=`${Math.max(0,Math.min(100,value))}%`;t.append(f);return t;}
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
let replayTimer=0;
const steps=[...document.querySelectorAll('#replay span')];
function resetReplay(){clearTimeout(replayTimer);steps.forEach(x=>x.classList.remove('active','complete'));$('run').disabled=false;$('replay-note').textContent='Ready to replay the saved decision.';}
const d=window.DEMO_DATA;
if(!d){$('result').textContent='Exported data unavailable. Run the local export script.';}else{
d.cases.forEach((c,i)=>{const o=el('option',({"Clear match":"A clear match","Competing candidates":"Several possible matches","Missing corroboration":"Not enough information","Unrelated record":"No matching business"})[c.label] || c.label);o.value=i;$('case').append(o);});
function current(){return d.cases[Number($('case').value)];}
function update(){resetReplay();$('guess').value='';$('feedback').textContent='';const c=current();$('query').replaceChildren();for(const k of ['name','address','postcode'])$('query').append(el('dt',k),el('dd',c.query[k]||'Not supplied'));$('result').textContent='Ready to show the matching results.';}
$('case').addEventListener('change',update);update();
function renderResult(c){const r=$('result');r.replaceChildren(el('p',`${c.candidate_count} candidates scored · ${c.results.length} retained`,'muted'));if(!c.results.length)r.append(el('strong','No candidate meets the minimum matching score'));for(const m of c.results){const a=el('article',undefined,'result');a.append(el('strong',m.record.name),el('small',`${m.record.address} · ${m.record.postcode}`),el('p',`${m.status==='auto_match'?'Automatic match':'Manual review'} · ${m.score.toFixed(2)}/100`,'score'),bar(m.score),el('small',`Name score ${m.name_score.toFixed(2)} · supporting details: ${m.corroborated?'yes':'no'}`));r.append(a);}}
$('run').addEventListener('click',()=>{resetReplay();const c=current();$('run').disabled=true;$('result').textContent='Replaying saved prediction…';const labels=['Reading the fictional input',`${c.candidate_count} candidates scored`,'Showing saved similarity evidence',`${c.results.length} retained results`];let i=0;function tick(){steps.forEach((x,j)=>{x.classList.toggle('active',j===i);x.classList.toggle('complete',j<i);});$('replay-note').textContent=labels[i];if(i===3){steps.forEach(x=>{x.classList.remove('active');x.classList.add('complete');});renderResult(c);const actual=c.results.some(m=>m.status==='auto_match')?'auto':c.results.length?'review':'none';const guess=$('guess').value;$('feedback').textContent=guess?(guess===actual?'Your decision agrees with the saved policy.':'Your decision differs from the saved policy. Inspect the evidence to see why.'):'Try choosing your own decision before replaying another case.';$('run').disabled=false;return;}i++;if(reduced)tick();else replayTimer=setTimeout(tick,450);}tick();});
$('policy').textContent=`Automatic ≥ ${d.policy.auto}; review ≥ ${d.policy.review}; margin ≥ ${d.policy.margin}; name ≥ ${d.policy.min_name}; address/postcode corroboration required. Scores are heuristic, not probabilities.`;
for(const c of d.companies)$('pool').append(el('p',`${c.id} · ${c.name} · ${c.address} · ${c.postcode}`,'muted'));
$('pool-filter').addEventListener('input',()=>{const q=$('pool-filter').value.toLowerCase();for(const p of $('pool').children)p.hidden=!p.textContent.toLowerCase().includes(q);});
$('download').addEventListener('click',()=>{const blob=new Blob([JSON.stringify({source_commit:d.commit,policy:d.policy,case:current()},null,2)],{type:'application/json'});const url=URL.createObjectURL(blob),a=el('a');a.href=url;a.download='matching-example.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
$('commit').textContent=`Export source commit: ${d.commit}`;
}
for(const [n,v] of [[1,23.9],[2,30.67],[4,29.29]]){const r=el('div',undefined,'barrow');r.append(el('span',`${n} worker${n===1?'':'s'}`),bar(v/35*100),el('span',`${v} jobs/s`));$('bars').append(r);}
// Add a reviewed, public HTTPS video URL here after recording.
const videoUrl='';if(videoUrl.startsWith('https://')){$('video').href=videoUrl;$('video').hidden=false;}

// Measured local load tests, not live traffic.
const loadData=[{u:1,r:1.9596,p:20,n:53},{u:10,r:18.6219,p:87,n:538},{u:25,r:46.4716,p:52,n:1341},{u:50,r:86.2642,p:130,n:2436},{u:100,r:112.5881,p:590,n:3229}];
let mode='r';
function drawChart(){
 const idx=Number($('load').value), selected=loadData[idx], max=mode==='r'?120:600;
 $('load-label').textContent=selected.u;
 $('load-summary').replaceChildren(...[[selected.r.toFixed(2),'requests / second'],[selected.p+' ms','p95 latency'],[selected.n,'requests tested'],['0','recorded failures']].map(([v,l])=>{const a=el('div');a.append(el('strong',v),el('small',l));return a;}));
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 640 250');svg.setAttribute('role','img');svg.setAttribute('aria-label',mode==='r'?'Measured throughput by concurrent users':'Measured p95 latency by concurrent users');
 function shape(tag,attrs,text){const x=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))x.setAttribute(k,v);if(text!==undefined)x.textContent=text;svg.append(x);return x;}
 const X=i=>64+i*136,Y=v=>205-v/max*175;
 for(let j=0;j<=4;j++){const v=max*j/4,y=Y(v);shape('line',{x1:64,x2:608,y1:y,y2:y,class:'gridline'});shape('text',{x:54,y:y+4,'text-anchor':'end'},v);}
 shape('polyline',{points:loadData.map((v,i)=>`${X(i)},${Y(v[mode])}`).join(' '),class:'chartline',pathLength:1});
 loadData.forEach((v,i)=>{shape('text',{x:X(i),y:231,'text-anchor':'middle'},v.u);const dot=shape('circle',{cx:X(i),cy:Y(v[mode]),r:i===idx?8:5,class:i===idx?'point chosen':'point',tabindex:0,role:'button','aria-label':`${v.u} users: ${mode==='r'?v.r.toFixed(2)+' requests per second':v.p+' milliseconds'}`});const title=document.createElementNS(ns,'title');title.textContent=dot.getAttribute('aria-label');dot.append(title);const select=()=>{$('load').value=i;drawChart();};dot.addEventListener('click',select);dot.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select();$('chart').querySelectorAll('circle')[i].focus();}});});
 shape('text',{x:336,y:247,'text-anchor':'middle'},'Concurrent users (tested levels)');$('chart').replaceChildren(svg);
 $('throughput').setAttribute('aria-pressed',String(mode==='r'));$('latency').setAttribute('aria-pressed',String(mode==='p'));
}
$('load').addEventListener('input',drawChart);$('throughput').addEventListener('click',()=>{mode='r';drawChart();});$('latency').addEventListener('click',()=>{mode='p';drawChart();});drawChart();
if(!reduced&&'IntersectionObserver' in window){const observer=new IntersectionObserver(entries=>{entries.forEach(e=>{if(e.isIntersecting){e.target.classList.add('visible');observer.unobserve(e.target);}});},{threshold:.1});document.querySelectorAll('.panel,.metrics').forEach(x=>{x.classList.add('reveal');observer.observe(x);});}

function workerNote(){const n=Number($('workers').value),v={1:23.9,2:30.67,4:29.29}[n];$('worker-note').textContent=`${v.toFixed(2)} jobs/s recorded; ${((v/23.9-1)*100).toFixed(1)}% change compared with one worker. Single local trial.`;} $('workers').addEventListener('change',workerNote);workerNote();
