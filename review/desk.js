const el = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const label = s => esc(s).replaceAll('_',' ');
const badge = (s,warn=false) => '<span class="tag '+(warn?'warn':'')+'">'+label(s)+'</span>';
let samples, emails=[], currentScope, activeEmail, escalated, noticeTimer;
function notice(s){el('status').textContent=s;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>el('status').textContent='',6000);}
async function api(path,data){
 const r=await fetch('/api/v1'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 const out=await r.json(); if(!r.ok)throw Error(typeof out.detail==='string'?out.detail:'Check the submitted fields.'); return out;
}
function busy(id,fn){el(id).onsubmit=async event=>{
 event.preventDefault();const button=event.submitter;button.disabled=true;const title=button.textContent;button.textContent='Working…';
 try{await fn();}catch(e){notice(e.message);}finally{button.disabled=false;button.textContent=title;}
};}
function link(url,title){
 try{const u=new URL(url,location.origin);if(u.protocol==='https:' || u.origin===location.origin)return '<a href="'+esc(u.href)+'" target="_blank" rel="noreferrer">'+esc(title)+' ↗</a>';}catch{}
 return esc(title);
}
function sources(items){return items.map(s=>'<div class="source">'+link(s.url,s.title)+'<small>'+esc(s.heading)+'</small>'+
 (s.image_url?link(s.image_url,'Open source screenshot'):'')+'</div>').join('');}
function show(id,html){el(id).innerHTML='<article class="result">'+html+'</article>';el(id).scrollIntoView({behavior:'smooth',block:'nearest'});}
document.querySelectorAll('nav button').forEach(btn=>btn.onclick=()=>{
 document.querySelectorAll('nav button').forEach(b=>{const active=b===btn;b.classList.toggle('selected',active);el(b.dataset.page).hidden=!active;});
 el('crumb').textContent=btn.textContent;window.scrollTo(0,0);});
el('unknown').onclick=()=>{el('question').value='Can I settle my subscription in gold bullion?';el('question').focus();};
busy('ask',async()=>{
 const answer=await api('/knowledge/query',{question:el('question').value});escalated=answer.escalation_id;
 show('answer',badge(answer.needs_human?'Expert review':'Source-backed answer',answer.needs_human)+'<h2>'+ (answer.needs_human?'Question escalated':'Answer')+'</h2><p>'+esc(answer.answer)+'</p>'+sources(answer.sources)+
 (escalated?'<details><summary>Resolve expert request</summary><small>'+esc(escalated)+'</small><form id="resolve"><label>Reviewer<input id="expert" required minlength="2"></label><label>Verified answer<textarea id="verified" required minlength="3"></textarea></label><button class="primary">Record resolution</button></form></details>':''));
 if(escalated)busy('resolve',async()=>{await api('/knowledge/escalations/'+escalated+'/resolve',{reviewer:el('expert').value,approved_answer:el('verified').value});notice('Resolution saved. Ask the same question to retrieve the reviewed answer.');el('resolve').hidden=true;});
});
function selectMail(){const item=samples.emails[Number(el('example').value)];el('subject').value=item.subject;el('message').value=item.body;}
async function refreshInbox(){
 emails=await api('/inbox/emails');el('queue').innerHTML=emails.slice(0,8).map((r,i)=>'<div class="item"><button class="textbutton" data-email="'+i+'">'+esc(r.input.subject)+'</button><br><small>'+label(r.review?.decision || 'Awaiting review')+'</small></div>').join('')||'<p class="muted">Draft a message to begin.</p>';
 el('queue').querySelectorAll('button').forEach(b=>b.onclick=()=>renderDraft(emails[Number(b.dataset.email)]));
 const streaks=await api('/inbox/autonomy');el('streaks').innerHTML=streaks.map(r=>'<div>'+label(r.category)+' · '+r.consecutive_unchanged+'/20</div>').join('')||'<p class="muted">No reviews recorded yet.</p>';
}
function renderDraft(record){
 const d=record.draft;activeEmail=d.email_id;
 show('draftout',badge(d.category)+' '+badge(d.risk+' risk',d.risk==='high')+'<h2>Reply for review</h2>'+sources(d.sources)+
 '<form id="decision"><label>Response<textarea id="reply" rows="6" required>'+esc(record.review?.final_reply||d.draft_reply)+'</textarea></label>'+
 (record.review?'<p>'+badge(record.review.decision)+' · '+esc(record.review.reviewer)+'</p>':'<label>Correction reason<input id="reason" placeholder="Optional review note"></label><label>Reviewer<input id="reviewer" required value="Local reviewer"></label><label>Decision<select id="action"><option value="approved">Approve to local outbox</option><option value="rejected">Reject draft</option><option value="escalated">Escalate to a specialist</option></select></label><button class="primary">Record review</button>')+'</form>');
 if(!record.review)busy('decision',async()=>{let decision=el('action').value;
 if(decision==='approved'&&el('reply').value.trim()!==d.draft_reply.trim())decision='edited';
 await api('/inbox/emails/'+activeEmail+'/review',{final_reply:el('reply').value,decision,correction_reason:el('reason').value||null,reviewer:el('reviewer').value});
 await refreshInbox();renderDraft(emails.find(x=>x.draft.email_id===activeEmail));notice('Review saved. Delivery is simulated locally.');});
}
busy('draft',async()=>{const d=await api('/inbox/drafts',{subject:el('subject').value,body:el('message').value,from_address:'customer@example.test'});await refreshInbox();renderDraft(emails.find(r=>r.draft.email_id===d.email_id));});
const projectPath=()=>'/scope/projects/'+encodeURIComponent(el('project').value.trim());
function selectMeeting(){const k=el('meeting').value;el('project').value=k==='meeting-b'?'tide-market':'cedar-guild';el('meetid').value=k;el('parentbox').hidden=!k.endsWith('followup');el('transcript').value=samples.meetings[k];refreshVersions().catch(e=>notice(e.message));}
el('upload').onchange=async()=>{if(el('upload').files[0])el('transcript').value=await el('upload').files[0].text();};
async function refreshVersions(){const history=await api(projectPath()+'/history');el('versions').innerHTML=history.map((r,i)=>'<div class="item"><button class="textbutton" data-version="'+i+'">Version '+r.version+' · '+esc(r.meeting)+'</button><br><small>'+esc(r.reviewer||'Awaiting approval')+'</small></div>').join('')||'<p class="muted">Analyze the first meeting to create a draft.</p>';
 el('versions').querySelectorAll('button').forEach(b=>b.onclick=()=>{const r=history[Number(b.dataset.version)];renderScope(r.result,r.changes);});}
el('project').onchange=()=>refreshVersions().catch(e=>notice(e.message));
function renderScope(p,changes=[]){
 currentScope=p;
 const totals=['low_hours','likely_hours','high_hours'].map(k=>p.estimate_tasks.reduce((a,t)=>a+t[k],0));
 const diff=changes.length?'<h3>Changes from approved v'+p.baseline_version+'</h3>'+changes.map(c=>'<div class="item">'+badge(c.change_type,c.change_type==='out_of_scope')+' '+esc(c.description)+'</div>').join(''):'';
 const requirements=p.requirements.map(r=>'<details><summary>'+esc(r.description)+'</summary><p>'+esc(r.acceptance_criteria.join(' '))+'</p>'+badge(r.feasibility)+'<p><small>'+esc(r.meeting_id)+' · line '+r.line+' — '+esc(r.source_excerpt)+'</small></p>'+sources(r.sources)+'</details>').join('');
 show('scopeout',badge(p.approval_status,p.approval_status==='draft')+'<h2>Scope of work · v'+p.version+'</h2>'+diff+
 '<p>'+esc(p.objective)+'.</p><span class="metric">'+totals[1]+' h</span> likely effort · '+totals[0]+'–'+totals[2]+' h range'+
 '<h3>Deliverables</h3>'+requirements+'<details><summary>Task estimates and assumptions</summary><table class="estimate"><tr><th>Task</th><th>Low / likely / high</th></tr>'+
 p.estimate_tasks.map(t=>'<tr><td>'+esc(t.description)+'<br><small>'+esc(t.assumption)+'</small></td><td>'+t.low_hours+' / '+t.likely_hours+' / '+t.high_hours+'</td></tr>').join('')+'</table></details>'+
 '<details><summary>Proposal preview</summary><p class="proposal">'+esc(p.proposal_text)+'</p></details>'+
 (p.approval_status==='approved'?link('/api/v1/scope/projects/'+encodeURIComponent(p.project_id)+'/export?version='+p.version,'Open approved proposal'):
 '<form id="approve"><label>Reviewer name<input required minlength="2" id="approver" placeholder="Enter your name"></label><button class="primary">Approve version '+p.version+'</button></form>'));
 if(p.approval_status==='draft')busy('approve',async()=>{const revised=await api('/scope/projects/'+encodeURIComponent(p.project_id)+'/approve',{version:p.version,reviewer:el('approver').value});await refreshVersions();renderScope(revised,changes);notice('Approved version saved.');});
}
busy('analyze',async()=>{const follow=!el('parentbox').hidden;
 const result=await api(projectPath()+(follow?'/follow-up':'/meetings'),{project_id:el('project').value,meeting_id:el('meetid').value,transcript:el('transcript').value,parent_meeting_id:follow?el('parent').value:null});
 await refreshVersions();renderScope(result.package||result,result.changes||[]);});
(async()=>{const [health,articles,s]=await Promise.all([api('/health'),api('/knowledge/articles'),api('/samples')]);samples=s;
 el('connection').textContent=health.ai_backend==='claude'?'Claude mode':'Offline demo';
 el('count').textContent=health.article_count+' active source articles';el('index').innerHTML=articles.map(a=>'<div class="item">'+link(a.url,a.title)+'</div>').join('');
 el('example').innerHTML=s.emails.map((m,i)=>'<option value="'+i+'">'+esc(m.subject)+'</option>').join('');
 el('example').onchange=selectMail;el('meeting').onchange=selectMeeting;selectMail();selectMeeting();await refreshInbox();})().catch(e=>notice(e.message));
