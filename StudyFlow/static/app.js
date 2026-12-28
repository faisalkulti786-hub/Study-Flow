const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)], E=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])), fmt=(x,n=1)=>x==null?'—':Number(x).toFixed(n), content=$('#content');
const publicDemo = document.documentElement.dataset.publicDemo === 'true';
let session=null, page='overview', data=null, sid=null, revision=0, registering=false, pending=0, toastTimer, timer=null, seconds=1500;
const pages=[['overview','⌂','Overview'],['predict','✧','Predictor'],['students','♙','Students'],['roadmap','▤','Roadmap'],['models','◉','Model Lab'],['emails','✉','Interventions']];
function toast(msg){$('#toast').textContent=msg;$('#toast').style.display='block';clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').style.display='none',4200)}
async function api(path,method='GET',body=null,raw=false){
 pending++;$('#progress').style.width='70%';
 try{const headers={};if(session)headers.Authorization='Bearer '+session.token;let payload=body;
 if(body!==null&&!(body instanceof FormData)){headers['Content-Type']='application/json';payload=JSON.stringify(body)}
 const r=await fetch(path,{method,headers,body:payload});if(!r.ok){const j=await r.json().catch(()=>({error:'Request failed '+r.status}));throw Error(j.error)}
 return raw?r:await r.json()}finally{if(--pending===0){$('#progress').style.width='100%';setTimeout(()=>{if(!pending)$('#progress').style.width='0'},250)}}
}
function showError(e){toast(e.message||String(e))}
function on(sel,event,fn){const node=$(sel);if(node)node.addEventListener(event,async e=>{try{await fn(e)}catch(err){showError(err)}})}
function formdata(form){return Object.fromEntries(new FormData(form))}
function dialog(html){$('#modalBody').innerHTML=html;$('#modal').showModal()}
on('#closeModal','click',()=>$('#modal').close());
function login(s) {
  session=s;
  $('#welcome').hidden=true;
  $('#workspace').hidden=false;
  $('#avatar').textContent=s.user.name[0];
  $('#role').textContent=(s.user.demo?'DEMO · ':'')+s.user.role.toUpperCase();
  $('#nav').innerHTML=pages
    .filter(([id])=>id!=='emails'||(!publicDemo&&s.user.role==='mentor'))
    .map(([id,icon,label])=>'<button data-page="'+id+'"><span class="glyph">'+icon+'</span>'+label+'</button>')
    .join('')+'<button data-page="settings"><span class="glyph">⚙</span>Settings</button>';
  $$('[data-page]').forEach(b=>b.onclick=()=>navigate(b.dataset.page));
  navigate('overview');
}
$$('[data-demo]').forEach(b=>b.onclick=async()=>{try{login(await api('/api/demo','POST',{role:b.dataset.demo}))}catch(e){showError(e)}});
on('#toggleRegister','click',()=>{registering=!registering;$('#registerFields').hidden=!registering;$('#authTitle').textContent=registering?'Create your account':'Welcome back';$('#authSubmit').textContent=registering?'Register':'Sign in';$('#toggleRegister').textContent=registering?'Back to sign in':'Create account'});
on('#authForm','submit',async e=>{e.preventDefault();let d=formdata(e.target);if(registering){let r=await api('/api/register','POST',d);$('#verification').innerHTML='<p class="muted">'+E(r.message)+'</p><button id="verifyAccount">Verify locally</button>';on('#verifyAccount','click',async()=>{await api('/api/verify','POST',{token:r.verification_token});toast('Verified. You can sign in.');$('#verification').textContent='';$('#toggleRegister').click()})}else login(await api('/api/login','POST',d))});
on('#logout','click',()=>{session=null;revision++;$('#workspace').hidden=true;$('#welcome').hidden=false;content.innerHTML=''});
function toggleTheme(){let t=document.documentElement.dataset.theme==='dark'?'light':'dark';document.documentElement.dataset.theme=t;localStorage.setItem('studyflow-theme',t)}
document.documentElement.dataset.theme=localStorage.getItem('studyflow-theme')==='light'?'light':'dark';on('#theme','click',toggleTheme);on('#refresh','click',()=>navigate(page));
function timerLabel(){let m=String(Math.floor(seconds/60)).padStart(2,'0'),s=String(seconds%60).padStart(2,'0');$('#timerBtn').textContent='◷ '+m+':'+s}
on('#timerBtn','click',()=>{if(timer){clearInterval(timer);timer=null;toast('Focus paused');return}timer=setInterval(()=>{seconds--;timerLabel();if(seconds<=0){clearInterval(timer);timer=null;toast('Focus session complete! Take a break.');seconds=1500;timerLabel()}},1000);toast('Focus timer started. Tap to pause.')});
async function navigate(p){page=p;const rev=++revision;$$('[data-page]').forEach(b=>b.classList.toggle('active',b.dataset.page===p));$('#pageTitle').textContent=pages.find(x=>x[0]===p)?.[2]||'Settings';content.innerHTML='<div class="loading" aria-label="Loading"></div>';try{data=await api('/api/overview');if(rev!==revision)return;if(!data.students.some(s=>s.id===sid))sid=data.students[0]?.id??null;await ({overview,predict:predictPage,students:studentsPage,roadmap,models,emails,settings}[p])()}catch(e){if(rev===revision){content.innerHTML='<div class="card"><p>'+E(e.message)+'</p><button id="retry">Retry</button></div>';on('#retry','click',()=>navigate(p))}}}
function card(title,body){return '<section class="card"><h3>'+title+'</h3>'+body+'</section>'}
function metric(label,value,sub){return '<section class="card"><div class="eyebrow">'+label+'</div><div class="metric">'+value+'</div><small>'+sub+'</small></section>'}
function bar(label,v,max=100){return '<div class="barrow"><span>'+E(label)+'</span><div class="track"><div class="fill" style="width:'+Math.max(0,Math.min(100,v/max*100))+'%"></div></div><b>'+fmt(v,1)+'</b></div>'}
function gauge(v,max=100){return '<div class="gauge" style="--angle:'+Math.min(100,Math.max(0,v/max*100))+'%"><div><b>'+fmt(v,1)+'</b><small>/ '+max+'</small></div></div>'}
function tag(r){return '<span class="tag '+(r==='Needs support'?'risk':r==='On track'?'safe':'')+'">'+E(r)+'</span>'}
function studentSelect(){return '<select id="studentSelect">'+data.students.map(s=>'<option value="'+s.id+'" '+(s.id===sid?'selected':'')+'>'+E(s.name)+'</option>').join('')+'</select>'}
async function overview() {
  const v=data.summary;
  const description=publicDemo
    ?'Review sample assessments and try the predictor with different study scenarios.'
    :'See progress across your assessments, then explore the model to plan the next step.';
  content.innerHTML='<section class="card hero"><div class="eyebrow">YOUR LEARNING SPACE</div><h1>Welcome, '+
    E(session.user.name.split(' ')[0])+'.</h1><p class="muted">'+description+
    '</p><button class="primary" id="goPredict">Explore AI predictor →</button></section><div class="grid kpis">'+
    metric('LEARNERS',v.student_count,'Visible roster')+metric('ASSESSMENTS',v.assessment_count,'Recorded results')+
    metric('MEAN SCORE',v.average_score==null?'—':fmt(v.average_score)+'%',publicDemo?'Sample grades':'Actual grades')+
    metric('NEED SUPPORT',v.at_risk_count,'Assessment mean below 60%')+'</div><div class="grid">'+
    card('Learner focus',studentSelect()+'<div id="focus"></div>')+card('Subject mastery','<div id="mastery"></div>')+
    '</div>'+card('Cohort snapshot','<div class="tablewrap"><table><thead><tr><th>Student</th><th>Program</th><th>Mean</th><th>Progress</th></tr></thead><tbody>'+
    data.students.map(s=>'<tr><td>'+E(s.name)+'</td><td>'+E(s.program)+'</td><td>'+fmt(s.score)+'%</td><td>'+tag(s.risk)+'</td></tr>').join('')+
    '</tbody></table></div>');
  on('#goPredict','click',()=>navigate('predict'));
  function focus() {
    const student=data.students.find(s=>s.id===sid);
    $('#focus').innerHTML=student
      ?(student.score==null?'<p>No assessments yet.</p>':gauge(student.score))+
        '<p class="center">'+tag(student.risk)+' · '+E(student.exam_date||'Exam not scheduled')+'</p>'
      :'<p>No learners yet.</p>';
    const emptyMastery=publicDemo?'No sample assessments available.':'Add assessments to see mastery.';
    $('#mastery').innerHTML=student?.subject_scores.map(x=>bar(x.subject,x.score)).join('')||
      '<p class="muted">'+emptyMastery+'</p>';
  }
  focus();
  on('#studentSelect','change',e=>{sid=Number(e.target.value);focus()});
}
function sliders(){return [['G1','Term 1 grade',0,20,8],['G2','Term 2 grade',0,20,7],['studytime','Study time category',1,4,2],['failures','Past failures',0,3,1],['absences','Absences',0,93,4]].map(([k,label,lo,hi,v])=>'<label>'+label+'<span id="v'+k+'">'+v+'</span><input name="'+k+'" type="range" min="'+lo+'" max="'+hi+'" value="'+v+'"></label>').join('')}
function datasetOptions(customLabel) {
  const benchmark='<option value="mat">Mathematics</option><option value="por">Portuguese</option>';
  return publicDemo?benchmark:benchmark+'<option value="custom">'+E(customLabel)+'</option>';
}
async function predictPage(){content.innerHTML='<div class="grid"><section class="card"><h3>UCI benchmark · 0–20</h3><form id="predForm"><div class="fieldgrid"><label>Dataset<select name="subject">'+datasetOptions('Uploaded dataset (mentor)')+'</select></label><label>Algorithm<select name="model"><option>Random Forest</option><option>XGBoost</option><option>Decision Tree</option></select></label>'+sliders()+'<label>Higher education plan<select name="higher"><option>yes</option><option>no</option></select></label><label>Internet access<select name="internet"><option>yes</option><option>no</option></select></label></div><p class="muted">Term 2 estimate. Absences timing in UCI is uncertain; explore with caution.</p><div class="actions"><button class="primary">Predict</button><button type="button" id="low">Lower grades</button><button type="button" id="high">Higher grades</button></div></form></section>'+card('Live forecast','<div id="forecast" aria-live="polite" class="loading"></div>')+'</div>'+card('Campus transfer · exploratory 0–100',studentSelect()+'<select id="campusSub"></select><button id="campus" class="primary">'+(publicDemo?'Estimate from sample grades':'Estimate from recent grades')+'</button><div id="campusOut" class="muted"></div>');
 const f=$('#predForm');let seq=0,delay;
 async function run(){let n=++seq,d=formdata(f);for(let k of ['G1','G2','studytime','failures','absences'])d[k]=Number(d[k]);try{let r=await api('/api/predict','POST',d);if(n!==seq||page!=='predict')return;let out=$('#forecast');out.className='';out.innerHTML=gauge(r.expected_score,20)+'<div class="center">'+tag(r.at_risk?'Needs support':'On track')+'<p>'+fmt(r.risk_probability*100)+'% estimated risk · '+E(r.profile)+'</p></div>'+ (r.lesson?'<details><summary>Suggested practice · '+E(r.lesson.topic)+'</summary><p>'+E(r.lesson.explanation)+'</p><b>'+E(r.lesson.question)+'</b><details><summary>Check answer</summary>'+E(r.lesson.solution)+'</details><p>'+E(r.lesson.retry)+'</p></details>':'')+'<h3>Why this score?</h3><small>Each feature replaced individually by its training reference. Differences are not additive or causal.</small>'+r.factors.map(f=>'<div class="barrow"><span>'+E(f.feature)+'</span><div class="track"><div class="fill" style="width:'+Math.min(100,Math.abs(f.impact)*30)+'%;background:var(--'+(f.impact<0?'rose':'green')+')"></div></div><b>'+ (f.impact>0?'+':'')+fmt(f.impact,2)+'</b></div>').join('')}catch(e){if(n===seq&&$('#forecast')){$('#forecast').className='';$('#forecast').textContent=e.message}}}
 f.onsubmit=e=>{e.preventDefault();run()};f.oninput=e=>{if(e.target.type==='range')$('#v'+e.target.name).textContent=e.target.value;clearTimeout(delay);delay=setTimeout(run,180)};
 function preset(a,b,c){for(let [k,v] of Object.entries({G1:a,G2:b,failures:c})){f.elements[k].value=v;$('#v'+k).textContent=v}run()}on('#low','click',()=>preset(8,7,1));on('#high','click',()=>preset(15,16,0));run();
 function campusSubjects(){$('#campusSub').innerHTML=(data.students.find(s=>s.id===sid)?.subject_scores||[]).map(x=>'<option>'+E(x.subject)+'</option>').join('')}
 campusSubjects();on('#studentSelect','change',e=>{sid=Number(e.target.value);campusSubjects()});on('#campus','click',async()=>{let r=await api('/api/campus/'+sid,'POST',{subject:$('#campusSub').value,save:!publicDemo});$('#campusOut').innerHTML='<b>'+fmt(r.expected_score)+' / 100</b><p>'+E(r.scope)+'</p><p>UCI risk estimate '+fmt(r.risk_probability*100)+'% (unvalidated campus transfer)</p>'})}
function field(name,label,value='',type='text',attrs=''){return '<label>'+label+'<input name="'+name+'" type="'+type+'" value="'+E(value)+'" '+attrs+'></label>'}
function studentForm(s={}){dialog('<h2>'+ (s.id?'Edit learner':'Add learner')+'</h2><form id="studentForm"><div class="fieldgrid">'+field('name','Name',s.name,'text','required')+field('program','Program',s.program,'text','required')+field('semester','Semester',s.semester,'text','required')+field('email','Email',s.email,'email')+field('exam_date','Exam date',s.exam_date,'date')+field('attendance_pct','Attendance %',s.attendance_pct??100,'number','min="0" max="100" required')+field('study_hours_per_week','Study hours / week',s.study_hours_per_week??2,'number','min="0" max="168" step=".5" required')+field('past_failures','Past failures',s.past_failures??0,'number','min="0" max="3" required')+'</div><button class="primary wide">Save learner</button></form>');on('#studentForm','submit',async e=>{e.preventDefault();await api('/api/students'+(s.id?'/'+s.id:''),s.id?'PUT':'POST',formdata(e.target));$('#modal').close();toast('Learner saved');navigate('students')})}
function assessmentForm(studentId,r={}){if($('#modal').open)$('#modal').close();dialog('<h2>'+ (r.id?'Edit assessment':'Log assessment')+'</h2><form id="assessmentForm"><div class="fieldgrid">'+field('subject','Subject',r.subject,'text','required')+field('topic','Topic',r.topic,'text','required')+field('score','Score',r.score,'number','min="0" step=".01" required')+field('max_score','Out of',r.max_score??20,'number','min=".01" step=".01" required')+field('assessment_date','Date',r.assessment_date??data.date,'date','required')+field('study_minutes','Study minutes',r.study_minutes??30,'number','min="0" max="1440" required')+'<label>Type<select name="assessment_type">'+['Quiz','Assignment','Midterm','Practice'].map(t=>'<option '+(r.assessment_type===t?'selected':'')+'>'+t+'</option>').join('')+'</select></label></div><button class="primary wide">Save assessment</button></form>');on('#assessmentForm','submit',async e=>{e.preventDefault();await api('/api/assessments'+(r.id?'/'+r.id:''),r.id?'PUT':'POST',{...formdata(e.target),student_id:studentId});$('#modal').close();toast('Assessment saved');navigate('students')})}
async function download(path,name){const r=await api(path,'GET',null,true),url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
async function profile(id) {
  if ($('#modal').open) $('#modal').close();
  const r=await api('/api/students/'+id),s=r.student;
  const addAssessment=publicDemo?'':'<button id="addAssessment" class="primary">+ Assessment</button>';
  const rows=r.assessments.map(a=>{
    const actions=publicDemo?'':'<td><button data-editass="'+a.id+'">Edit</button> <button data-delass="'+a.id+'" class="danger">Delete</button></td>';
    return '<tr><td>'+E(a.subject)+' / '+E(a.topic)+'</td><td>'+a.score+'/'+a.max_score+'</td>'+actions+'</tr>';
  }).join('');
  const topics=r.weak.slice(0,6).map(w=>bar(w.topic,w.mastery)).join('')||'<p>No assessments</p>';
  dialog('<h2>'+E(s.name)+'</h2><p class="muted">'+E(s.program)+' · Semester '+E(s.semester)+'</p>'+
    tag(s.risk)+'<div class="actions">'+addAssessment+'<button id="pdf">PDF report</button></div>'+
    '<h3>Priority topics</h3>'+topics+'<h3>Assessments</h3><div class="tablewrap"><table><tbody>'+rows+'</tbody></table></div>');
  on('#addAssessment','click',()=>assessmentForm(id));
  on('#pdf','click',()=>download('/api/report/'+id+'.pdf','student-report.pdf'));
  $$('[data-editass]').forEach(b=>b.onclick=()=>assessmentForm(id,r.assessments.find(a=>a.id===+b.dataset.editass)));
  $$('[data-delass]').forEach(b=>b.onclick=async()=>{
    if(confirm('Delete this assessment?')){
      await api('/api/assessments/'+b.dataset.delass,'DELETE');
      await profile(id);
    }
  });
}
function studentsPage() {
 const mentor=session.user.role==='mentor';
 const canEdit=mentor&&!publicDemo;
 const mentorActions=canEdit?'<button id="add" class="primary">+ Add learner</button><button id="bulk">Import CSV</button>':'';
 const exportButton=mentor?'<button id="csv">Export CSV</button>':'';
 const batchButton=canEdit?'<button id="batch">Batch estimates</button>':'';
 content.innerHTML='<section class="card"><div class="actions"><h3 style="margin:0">Learner directory</h3>'+mentorActions+exportButton+batchButton+'</div><div class="toolbar"><input id="search" placeholder="Search by name or program"><select id="filter"><option>All</option><option>On track</option><option>Building</option><option>Needs support</option><option>No marks</option></select><select id="sort"><option value="name">Name</option><option value="score">Score</option></select></div><div class="tablewrap"><table><thead><tr><th>Name</th><th>Program</th><th>Semester</th><th>Mean</th><th>Status</th>'+(canEdit?'<th>Actions</th>':'')+'</tr></thead><tbody id="roster"></tbody></table></div></section>';
 function render() {
   const search=$('#search').value.toLowerCase(),filter=$('#filter').value;
   const rows=data.students.filter(s=>(s.name+' '+s.program).toLowerCase().includes(search)&&(filter==='All'||s.risk===filter))
     .sort((a,b)=>$('#sort').value==='name'?a.name.localeCompare(b.name):(b.score??-1)-(a.score??-1));
   $('#roster').innerHTML=rows.map(s=>{
     const actions=canEdit?'<td><button data-edit="'+s.id+'">Edit</button> <button data-delete="'+s.id+'" class="danger">Delete</button></td>':'';
     return '<tr><td><button data-open="'+s.id+'">'+E(s.name)+'</button></td><td>'+E(s.program)+'</td><td>'+E(s.semester)+'</td><td>'+fmt(s.score)+'</td><td>'+tag(s.risk)+'</td>'+actions+'</tr>';
   }).join('')||'<tr><td colspan="'+(canEdit?6:5)+'">No matching learners</td></tr>';
   $$('[data-open]').forEach(b=>b.onclick=()=>profile(+b.dataset.open));
   $$('[data-edit]').forEach(b=>b.onclick=()=>studentForm(data.students.find(s=>s.id===+b.dataset.edit)));
   $$('[data-delete]').forEach(b=>b.onclick=async()=>{
     if(confirm('Delete learner and related assessments?')){
       await api('/api/students/'+b.dataset.delete,'DELETE');
       navigate('students');
     }
   });
 }
 render();on('#search','input',render);on('#filter','change',render);on('#sort','change',render);on('#add','click',()=>studentForm());on('#csv','click',()=>download('/api/export.csv','cohort.csv'));on('#bulk','click',bulk);on('#batch','click',async()=>{let j=await api('/api/batch','POST',{});dialog('<h2>Batch exploratory estimates</h2><p>Uses recent grades, study hours and failures. No campus validation.</p><div id="batchStatus"></div>');while($('#modal').open){let r=await api('/api/jobs/'+j.id);$('#batchStatus').innerHTML='<progress max="'+Math.max(1,r.total)+'" value="'+r.processed+'"></progress><p>'+E(r.status)+' · '+r.processed+'/'+r.total+'</p><p>'+E(JSON.parse(r.summary_json||'{}').message||'')+'</p>';if(r.status!=='running')break;await new Promise(r=>setTimeout(r,600))}})}
function parseCSV(s){const rows=[];let row=[],v='',q=false;for(let i=0;i<s.length;i++){const c=s[i];if(c==='"'){if(q&&s[i+1]==='"'){v+='"';i++}else q=!q}else if(c===','&&!q){row.push(v);v=''}else if(c==='\n'&&!q){row.push(v.replace(/\r$/,''));rows.push(row);row=[];v=''}else v+=c}if(v||row.length){row.push(v);rows.push(row)}if(q)throw Error('Unclosed CSV quote');let h=rows.shift().map(x=>x.trim().toLowerCase());return rows.filter(r=>r.some(Boolean)).map(r=>Object.fromEntries(h.map((k,i)=>[k,r[i]??''])))}
function bulk(){dialog('<h2>Bulk learner import</h2><p class="muted">CSV headers: name, program, semester. Optional exam_date, email, attendance_pct, study_hours_per_week, past_failures.</p><input id="csvFile" type="file" accept=".csv"><button id="previewCSV">Validate rows</button><div id="csvPreview"></div>');let rows;on('#previewCSV','click',async()=>{let f=$('#csvFile').files[0];if(!f)throw Error('Choose CSV');rows=parseCSV(await f.text());let p=await api('/api/import','POST',{rows});$('#csvPreview').innerHTML='<p>'+p.valid+' valid rows</p><pre>'+E(JSON.stringify(p.preview,null,2))+'</pre><button id="confirmCSV" class="primary">Confirm import</button>';on('#confirmCSV','click',async()=>{let r=await api('/api/import','POST',{rows,confirm:true});$('#modal').close();toast(r.imported+' learners imported');navigate('students')})})}
async function roadmap() {
 const planTitle=publicDemo?'Sample 7-day study plan':'Personal study plan';
 const generateButton=publicDemo?'':'<button id="makePlan" class="primary">Generate 7-day plan</button>';
 content.innerHTML='<div class="grid">'+card(planTitle,studentSelect()+generateButton+'<div id="tasks"></div>')+card('Activity & topics','<div id="activity"></div>')+'</div>'+card('Resource library','<div class="toolbar"><input id="resourceSearch" placeholder="Search subjects or topics"></div><div id="resources" class="grid"></div>');
 let all=await api('/api/resources');if(page!=='roadmap')return;function renderResources(){let q=$('#resourceSearch').value.toLowerCase();$('#resources').innerHTML=all.filter(r=>(r.subject+' '+r.title).toLowerCase().includes(q)).map(r=>'<section class="card resource"><small>'+E(r.subject)+' · '+r.duration_mins+' min</small><h3>'+E(r.title)+'</h3><a href="'+E(r.url)+'" target="_blank" rel="noopener noreferrer">Open reference ↗</a></section>').join('')||'<p>No matches</p>'}renderResources();on('#resourceSearch','input',renderResources);
 async function tasks(method='GET') {
   if(!sid){$('#tasks').textContent=publicDemo?'No sample learners available':'Add a learner first';return}
   const [plan,profile]=await Promise.all([api('/api/tasks/'+sid,method),api('/api/students/'+sid)]);
   if(page!=='roadmap')return;
   const progress=publicDemo?'':'<p class="muted">'+plan.filter(task=>task.is_completed).length+' / '+plan.length+' completed</p>';
   $('#tasks').innerHTML=progress+plan.map(task=>{
     const item='<span>'+E(task.title)+'<small> · '+E(task.scheduled_date)+'</small></span>';
     if(publicDemo)return '<div class="task">'+item+'</div>';
     return '<label class="task '+(task.is_completed?'done':'')+'"><input type="checkbox" data-task="'+task.id+'" '+(task.is_completed?'checked':'')+'>'+item+'</label>';
   }).join('');
   $$('[data-task]').forEach(b=>b.onchange=async()=>{
     await api('/api/task/'+b.dataset.task,'PATCH',{completed:b.checked});
     toast(b.checked?'Task completed ✓':'Task reopened');
     tasks();
   });
   const dates=new Set(profile.assessments.map(a=>a.assessment_date)),now=new Date(data.date+'T12:00:00Z');
   const heat=Array.from({length:42},(_,i)=>{
     const d=new Date(now);
     d.setUTCDate(d.getUTCDate()-41+i);
     const date=d.toISOString().slice(0,10);
     return '<span class="'+(dates.has(date)?'on':'')+'" title="'+date+'"></span>';
   }).join('');
   $('#activity').innerHTML='<div class="heat">'+heat+'</div><p class="muted">42-day assessment activity</p>'+profile.weak.slice(0,8).map(w=>bar(w.subject+' · '+w.topic,w.mastery)).join('');
 }
 on('#studentSelect','change',e=>{sid=+e.target.value;return tasks()});
 on('#makePlan','click',()=>tasks('POST'));
 return tasks();
}
function scatter(points,cluster=false){if(!points.length)return '';let xs=points.map(p=>cluster?p.x:p.actual),ys=points.map(p=>cluster?p.y:p.predicted),x0=cluster?Math.min(...xs):0,x1=cluster?Math.max(...xs):20,y0=cluster?Math.min(...ys):0,y1=cluster?Math.max(...ys):20,X=x=>28+(x-x0)/(x1-x0||1)*300,Y=y=>162-(y-y0)/(y1-y0||1)*140;return '<svg class="chart" viewBox="0 0 350 188" role="img" aria-label="'+(cluster?'PCA cluster scatter':'Actual versus predicted grade')+'"><path d="M28 12 V162 H330" fill="none" stroke="var(--line)" stroke-width="2"/>'+(!cluster?'<path d="M28 162 L328 22" stroke="var(--muted)" stroke-dasharray="4 4"/>':'')+points.map((p,i)=>'<circle cx="'+X(xs[i])+'" cy="'+Y(ys[i])+'" r="3" opacity=".7" fill="'+(cluster?['#8c96ff','#22d3ee','#34d399','#fbbf24','#fb7185'][p.cluster]:'var(--accent)')+'"><title>'+ (cluster?'Cluster '+(p.cluster+1):'Actual '+p.actual+' | predicted '+fmt(p.predicted,2))+'</title></circle>').join('')+'</svg>'}
async function models(){content.innerHTML='<section class="card"><div class="toolbar"><label>Dataset<select id="modelSubject">'+datasetOptions('Custom uploaded')+'</select></label><button id="reloadModel">Refresh metrics</button></div><p class="muted">Held-out test metrics from actual model fitting. CV selects depth on training folds only.</p><div id="modelOut"></div></section>'+ (!publicDemo&&session.user.role==='mentor'&&!session.user.demo?card('CSV retraining','<p>Upload labelled CSV with G1, G2, G3, studytime, failures, absences, higher, internet. New models are isolated in Custom.</p><input id="trainFile" type="file" accept=".csv"><button id="train" class="primary">Train models</button><div id="job"></div>'):'');
 async function refresh(){let d=await api('/api/model-lab?subject='+$('#modelSubject').value);if(page!=='models')return;let f=d.models['Random Forest'];$('#modelOut').innerHTML='<div class="grid kpis">'+metric('RECORDS',d.rows,d.train+' train · '+d.test+' test')+metric('RF MAE',fmt(f.MAE,2),'Marks / 20')+metric('RF ACCURACY',fmt(f.accuracy*100)+'%','At-risk classification')+metric('G2 BASELINE',fmt(d.baseline_mae,2),'Mean absolute error')+'</div><div class="tablewrap"><table><thead><tr><th>Model</th><th>MAE</th><th>RMSE</th><th>R²</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>F1</th><th>ROC AUC</th></tr></thead><tbody>'+Object.entries(d.models).map(([k,v])=>'<tr><td>'+E(k)+'</td>'+['MAE','RMSE','R2','accuracy','precision','recall','F1','AUC'].map(t=>'<td>'+fmt(v[t],3)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div><div class="grid">'+card('Actual vs predicted · Random Forest',scatter(f.points))+card('Confusion matrix · Random Forest','<div class="matrix">'+f.matrix.flat().map((n,i)=>'<div><small>'+['True negative','False positive','False negative','True positive'][i]+'</small><div class="metric">'+n+'</div></div>').join('')+'</div>')+card('K-Means · PCA training profiles',scatter(d.scatter,true)+d.clusters.map(c=>'<p><span class="tag">Cluster '+(c.id+1)+'</span> '+E(c.label)+' · '+c.count+' records</p>').join(''))+card('Silhouette selection',d.curve.map(c=>bar('k = '+c.k,c.silhouette,1)).join('')+'<small>Inertia: '+d.curve.map(c=>c.k+': '+fmt(c.inertia,0)).join(' · ')+'</small>')+card('Forest feature importance',Object.entries(d.importance).sort((a,b)=>b[1]-a[1]).map(([k,v])=>bar(k,v*100)).join(''))+card('Decision Tree rules','<details><summary>View fitted rules</summary><pre>'+E(d.rules)+'</pre></details><small>Numeric features standardized by training preprocessing.</small>')+'</div>'}
 refresh().catch(showError);on('#modelSubject','change',refresh);on('#reloadModel','click',refresh);on('#train','click',async()=>{let f=$('#trainFile').files[0];if(!f)throw Error('Choose a CSV');let form=new FormData();form.append('file',f);let j=await api('/api/retrain','POST',form);while(page==='models'){let r=await api('/api/jobs/'+j.id);$('#job').innerHTML='<p>'+E(r.status)+' · '+r.processed+'%</p><progress max="100" value="'+r.processed+'"></progress>';if(r.status!=='running'){if(r.status==='done'){$('#modelSubject').value='custom';await refresh()}break}await new Promise(r=>setTimeout(r,750))}})}
async function emails(){content.innerHTML=card('Email intervention center','<p class="muted">Local preview mode. No real mail is sent. Seven-day per-alert cooldown.</p>'+studentSelect()+'<select id="kind">'+['at_risk','weekly_digest','post_test','reminder','batch_summary'].map(k=>'<option>'+k+'</option>').join('')+'</select><button id="sendPreview" class="primary">Create email preview</button><div id="mailLog"></div>');async function refresh(){let logs=await api('/api/emails');if(page!=='emails')return;$('#mailLog').innerHTML=logs.map(l=>'<details><summary>'+E(l.subject)+' · '+E(l.status)+' · '+E(l.sent_at.slice(0,10))+'</summary><iframe title="Email preview" sandbox srcdoc="'+E(l.body_html)+'"></iframe></details>').join('')||'<p>No email activity yet.</p>'}on('#studentSelect','change',e=>sid=+e.target.value);on('#sendPreview','click',async()=>{let r=await api('/api/email/'+sid,'POST',{kind:$('#kind').value});toast(r.status);refresh()});refresh()}
function settings() {
  const exitLabel=publicDemo?'Exit demo':'Sign out';
  const removeSamples=!publicDemo&&session.user.role==='mentor'&&data.students.some(s=>s.is_demo)
    ?'<button id="clearDemo" class="danger">Remove sample profiles</button>':'';
  const note=publicDemo
    ?'This public demo uses fictional learner records. Campus predictions are exploratory transfers of UCI models.'
    :'This is a local educational prototype. Campus predictions are exploratory transfers of UCI models. No automatic email delivery or production deployment.';
  content.innerHTML=card('Workspace preferences','<div class="actions"><button id="theme2">Toggle dark / light</button><button id="logout2">'+exitLabel+'</button>'+removeSamples+'</div><p class="muted">'+note+'</p>');
  on('#theme2','click',toggleTheme);
  on('#logout2','click',()=>$('#logout').click());
  on('#clearDemo','click',async()=>{
    if(confirm('Remove sample profiles and their assessments?')){
      await api('/api/demo-data','DELETE');
      navigate('overview');
    }
  });
}
