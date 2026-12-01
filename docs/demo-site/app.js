'use strict';
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
function bar(value){const t=el('div',undefined,'track'),f=el('div',undefined,'fill');f.style.width=`${Math.max(0,Math.min(100,value))}%`;t.append(f);return t;}
const d=window.DEMO_DATA;
if(!d){$('result').textContent='Exported data unavailable. Run the local export script.';}else{
d.cases.forEach((c,i)=>{const o=el('option',({"Clear match":"A clear match","Competing candidates":"Several possible matches","Missing corroboration":"Not enough information","Unrelated record":"No matching business"})[c.label] || c.label);o.value=i;$('case').append(o);});
function current(){return d.cases[Number($('case').value)];}
function update(){const c=current();$('query').replaceChildren();for(const k of ['name','address','postcode'])$('query').append(el('dt',k),el('dd',c.query[k]||'Not supplied'));$('result').textContent='Ready to show the matching results.';}
$('case').addEventListener('change',update);update();
$('run').addEventListener('click',()=>{const c=current(),r=$('result');r.replaceChildren(el('p',`${c.candidate_count} candidates scored · ${c.results.length} retained`,'muted'));if(!c.results.length)r.append(el('strong','No candidate meets the minimum matching score'));for(const m of c.results){const a=el('article',undefined,'result');a.append(el('strong',m.record.name),el('small',`${m.record.address} · ${m.record.postcode}`),el('p',`${m.status==='auto_match'?'Automatic match':'Manual review'} · ${m.score.toFixed(2)}/100`,'score'),bar(m.score),el('small',`Name score ${m.name_score.toFixed(2)} · supporting details: ${m.corroborated?'yes':'no'}`));r.append(a);}});
$('policy').textContent=`Automatic ≥ ${d.policy.auto}; review ≥ ${d.policy.review}; margin ≥ ${d.policy.margin}; name ≥ ${d.policy.min_name}; address/postcode corroboration required. Scores are heuristic, not probabilities.`;
for(const c of d.companies)$('pool').append(el('p',`${c.id} · ${c.name} · ${c.address} · ${c.postcode}`,'muted'));
$('commit').textContent=`Export source commit: ${d.commit}`;
}
for(const [n,v] of [[1,23.9],[2,30.67],[4,29.29]]){const r=el('div',undefined,'barrow');r.append(el('span',`${n} worker${n===1?'':'s'}`),bar(v/35*100),el('span',`${v} jobs/s`));$('bars').append(r);}
// Add a reviewed, public HTTPS video URL here after recording.
const videoUrl='';if(videoUrl.startsWith('https://')){$('video').href=videoUrl;$('video').hidden=false;}
