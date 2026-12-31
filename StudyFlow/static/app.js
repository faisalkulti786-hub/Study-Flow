const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const E = x => String(x ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (x, n = 1) => x == null ? '—' : Number(x).toFixed(n);
const content = $('#content');
const publicDemo = document.documentElement.dataset.publicDemo === 'true';

let session = null;
let page = 'overview';
let data = null;
let sid = null;
let revision = 0;
let registering = false;
let pending = 0;
let toastTimer;

const pages = [
  ['overview', '⌂', 'Overview'],
  ['predict', '✧', 'Predictor'],
  ['students', '♙', 'Students'],
  ['roadmap', '▤', 'Roadmap'],
  ['models', '◉', 'Model Lab'],
  ['emails', '✉', 'Interventions'],
];

function toast(msg) {
  $('#toast').textContent = msg;
  $('#toast').style.display = 'block';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('#toast').style.display = 'none'; }, 4200);
}
window.addEventListener('studyflow:toast', e => toast(e.detail));

async function api(path, method = 'GET', body = null, raw = false) {
  pending++;
  $('#progress').style.width = '70%';
  try {
    const headers = {};
    if (session) headers.Authorization = 'Bearer ' + session.token;
    let payload = body;
    if (body !== null && !(body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(body);
    }
    const r = await fetch(path, { method, headers, body: payload });
    if (!r.ok) {
      const j = await r.json().catch(() => ({ error: 'Request failed ' + r.status }));
      throw Error(j.error);
    }
    return raw ? r : await r.json();
  } finally {
    if (--pending === 0) {
      $('#progress').style.width = '100%';
      setTimeout(() => { if (!pending) $('#progress').style.width = '0'; }, 250);
    }
  }
}

function showError(e) { toast(e.message || String(e)); }
function safe(fn) { return async (...args) => { try { return await fn(...args); } catch (err) { showError(err); } }; }
function on(sel, event, fn) { const node = $(sel); if (node) node.addEventListener(event, safe(fn)); }
function formdata(form) { return Object.fromEntries(new FormData(form)); }
function dialog(html) { $('#modalBody').innerHTML = html; $('#modal').showModal(); }

on('#closeModal', 'click', () => $('#modal').close());

function syncRoleFields() {
  const roleSel = $('#regRole');
  if (!roleSel) return;
  const isMentor = roleSel.value === 'mentor';
  const studentBox = $('#studentRegFields');
  const mentorBox = $('#mentorCodeWrap');
  if (studentBox) studentBox.hidden = isMentor;
  if (mentorBox) mentorBox.hidden = !isMentor;
}
on('#regRole', 'change', syncRoleFields);

function login(s) {
  session = s;
  $('#welcome').hidden = true;
  $('#workspace').hidden = false;
  $('#avatar').textContent = s.user.name[0];
  $('#role').textContent = (s.user.demo ? 'DEMO · ' : '') + s.user.role.toUpperCase();
  $('#nav').innerHTML = pages
    .filter(([id]) => id !== 'emails' || (!publicDemo && s.user.role === 'mentor'))
    .map(([id, icon, label]) => '<button data-page="' + id + '"><span class="glyph">' + icon + '</span>' + label + '</button>')
    .join('') + '<button data-page="settings"><span class="glyph">⚙</span>Settings</button>';
  $$('[data-page]').forEach(b => { b.onclick = () => navigate(b.dataset.page); });
  navigate('overview');
}

$$('[data-demo]').forEach(b => {
  b.onclick = safe(async () => login(await api('/api/demo', 'POST', { role: b.dataset.demo })));
});

on('#toggleRegister', 'click', () => {
  registering = !registering;
  $('#registerFields').hidden = !registering;
  $('#authTitle').textContent = registering ? 'Create your account' : 'Welcome back';
  $('#authSubmit').textContent = registering ? 'Register' : 'Sign in';
  $('#toggleRegister').textContent = registering ? 'Back to sign in' : 'Create account';
  syncRoleFields();
});

on('#authForm', 'submit', async e => {
  e.preventDefault();
  const d = formdata(e.target);
  if (registering) {
    const r = await api('/api/register', 'POST', d);
    $('#verification').innerHTML = '<p class="muted">' + E(r.message) + '</p><button id="verifyAccount" type="button">Verify locally</button>';
    on('#verifyAccount', 'click', async () => {
      await api('/api/verify', 'POST', { token: r.verification_token });
      toast('Verified. You can sign in.');
      $('#verification').textContent = '';
      $('#toggleRegister').click();
    });
  } else {
    login(await api('/api/login', 'POST', d));
  }
});

on('#logout', 'click', () => {
  session = null;
  revision++;
  $('#workspace').hidden = true;
  $('#welcome').hidden = false;
  content.innerHTML = '';
});

function toggleTheme() {
  const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = t;
  localStorage.setItem('studyflow-theme', t);
}
document.documentElement.dataset.theme = localStorage.getItem('studyflow-theme') === 'light' ? 'light' : 'dark';
on('#theme', 'click', toggleTheme);
on('#refresh', 'click', () => navigate(page));

async function navigate(p) {
  page = p;
  const rev = ++revision;
  $$('[data-page]').forEach(b => b.classList.toggle('active', b.dataset.page === p));
  $('#pageTitle').textContent = pages.find(x => x[0] === p)?.[2] || 'Settings';
  content.innerHTML = '<div class="loading" aria-label="Loading"></div>';
  try {
    data = await api('/api/overview');
    if (rev !== revision) return;
    if (!data.students.some(s => s.id === sid)) sid = data.students[0]?.id ?? null;
    await ({ overview, predict: predictPage, students: studentsPage, roadmap, models, emails, settings }[p])();
  } catch (e) {
    if (rev === revision) {
      content.innerHTML = '<div class="card"><p>' + E(e.message) + '</p><button id="retry">Retry</button></div>';
      on('#retry', 'click', () => navigate(p));
    }
  }
}

function card(title, body) { return '<section class="card"><h3>' + title + '</h3>' + body + '</section>'; }
function metric(label, value, sub) { return '<section class="card"><div class="eyebrow">' + label + '</div><div class="metric">' + value + '</div><small>' + sub + '</small></section>'; }
function bar(label, v, max = 100) { return '<div class="barrow"><span>' + E(label) + '</span><div class="track"><div class="fill" style="width:' + Math.max(0, Math.min(100, v / max * 100)) + '%"></div></div><b>' + fmt(v, 1) + '</b></div>'; }
function gauge(v, max = 100) { return '<div class="gauge" style="--angle:' + Math.min(100, Math.max(0, v / max * 100)) + '%"><div><b>' + fmt(v, 1) + '</b><small>/ ' + max + '</small></div></div>'; }
function tag(r) { return '<span class="tag ' + (r === 'Needs support' || r === 'high' ? 'risk' : r === 'On track' || r === 'low' ? 'safe' : '') + '">' + E(r) + '</span>'; }
function studentSelect() { return '<select id="studentSelect">' + data.students.map(s => '<option value="' + s.id + '" ' + (s.id === sid ? 'selected' : '') + '>' + E(s.name) + '</option>').join('') + '</select>'; }

async function overview() {
  const v = data.summary;
  const isMentor = session.user.role === 'mentor';
  const description = publicDemo
    ? 'Review sample assessments, predicted exam scores, learning clusters and personalized study plans.'
    : 'Track progress across assessments, spot weak subjects early, and act on personalized AI recommendations.';
  const clusterCard = isMentor
    ? card(
        'Cohort K-Means learning profiles',
        (data.cluster_summary || []).map(c => bar(c.label, c.count, Math.max(1, v.student_count))).join('') || '<p class="muted">Run batch estimates or add assessments to cluster learners.</p>',
      )
    : card('Recommended next resources', '<div id="dashRecs" class="muted">Loading personalized recommendations…</div>');

  content.innerHTML =
    '<section class="card hero"><div class="eyebrow">YOUR LEARNING SPACE</div><h1>Welcome, ' +
    E(session.user.name.split(' ')[0]) + '.</h1><p class="muted">' + description +
    '</p><div class="actions"><button class="primary" id="goPredict">Explore AI predictor →</button><button id="goRoadmap">View 7-day study plan</button></div></section>' +
    '<div class="grid kpis">' +
    metric('LEARNERS', v.student_count, 'Visible roster') +
    metric('ASSESSMENTS', v.assessment_count, 'Recorded results') +
    metric('MEAN SCORE', v.average_score == null ? '—' : fmt(v.average_score) + '%', publicDemo ? 'Sample grades' : 'Actual grades') +
    metric('NEED SUPPORT', v.at_risk_count, 'Assessment mean below 60%') +
    '</div><div class="grid">' +
    card('Learner focus & prediction', studentSelect() + '<div id="focus"></div>') +
    card('Subject mastery', '<div id="mastery"></div>') +
    '</div><div class="grid">' +
    clusterCard +
    card('Cohort snapshot', '<div class="tablewrap"><table><thead><tr><th>Student</th><th>Mean</th><th>Predicted</th><th>Cluster</th><th>Status</th></tr></thead><tbody>' +
    data.students.map(s =>
      '<tr><td>' + E(s.name) + '</td><td>' + fmt(s.score) + '%</td><td>' + (s.predicted_score == null ? '—' : fmt(s.predicted_score) + '%') +
      '</td><td>' + tag(s.cluster_label || 'Pending') + '</td><td>' + tag(s.risk) + '</td></tr>'
    ).join('') +
    '</tbody></table></div>') +
    '</div>';

  on('#goPredict', 'click', () => navigate('predict'));
  on('#goRoadmap', 'click', () => navigate('roadmap'));

  async function focus() {
    const st = data.students.find(s => s.id === sid);
    $('#focus').innerHTML = st
      ? (st.score == null ? '<p>No assessments yet.</p>' : gauge(st.score)) +
        '<p class="center">' + tag(st.risk) + ' ' + tag(st.cluster_label || 'Unclustered') + '</p>' +
        '<p class="center muted">Predicted exam: <b>' + (st.predicted_score == null ? 'Add 2 marks in a subject' : fmt(st.predicted_score) + '%') +
        '</b> · Exam: ' + E(st.exam_date || 'Not scheduled') + '</p>'
      : '<p>No learners yet.</p>';
    const emptyMastery = publicDemo ? 'No sample assessments available.' : 'Add assessments to see mastery.';
    $('#mastery').innerHTML = st?.subject_scores.map(x => bar(x.subject, x.score)).join('') || '<p class="muted">' + emptyMastery + '</p>';

    if (!isMentor && st && $('#dashRecs')) {
      try {
        const rec = await api('/api/recommend/' + st.id);
        if (page !== 'overview' || !$('#dashRecs')) return;
        $('#dashRecs').innerHTML = rec.resources.slice(0, 3).map(r =>
          '<div class="task"><div><b>' + E(r.title) + '</b> <span class="tag">' + r.match_score + '% match</span><br><small>' +
          E(r.match_reason) + '</small><br><a href="' + E(r.url) + '" target="_blank" rel="noopener noreferrer">Open reference ↗</a></div></div>'
        ).join('') || '<p class="muted">Log an assessment to unlock explainable recommendations.</p>';
      } catch (err) {
        if ($('#dashRecs')) $('#dashRecs').textContent = err.message;
      }
    }
  }
  await focus();
  on('#studentSelect', 'change', async e => { sid = Number(e.target.value); await focus(); });
}

function sliders() {
  return [
    ['G1', 'Term 1 grade', 0, 20, 8],
    ['G2', 'Term 2 grade', 0, 20, 7],
    ['studytime', 'Study time category', 1, 4, 2],
    ['failures', 'Past failures', 0, 3, 1],
    ['absences', 'Absences', 0, 93, 4],
  ].map(([k, label, lo, hi, v]) => '<label>' + label + '<span id="v' + k + '">' + v + '</span><input name="' + k + '" type="range" min="' + lo + '" max="' + hi + '" value="' + v + '"></label>').join('');
}

function datasetOptions(customLabel) {
  const benchmark = '<option value="mat">Mathematics (UCI)</option><option value="por">Portuguese (UCI)</option>';
  return publicDemo ? benchmark : benchmark + '<option value="custom">' + E(customLabel) + '</option>';
}

async function predictPage() {
  content.innerHTML =
    '<div class="grid"><section class="card"><h3>UCI / Kaggle benchmark · 0–20</h3><form id="predForm"><div class="fieldgrid"><label>Dataset<select name="subject">' +
    datasetOptions('Kaggle / Custom uploaded (mentor)') +
    '</select></label><label>Algorithm<select name="model"><option>Random Forest</option><option>XGBoost</option><option>Decision Tree</option></select></label>' +
    sliders() +
    '<label>Higher education plan<select name="higher"><option>yes</option><option>no</option></select></label><label>Internet access<select name="internet"><option>yes</option><option>no</option></select></label></div>' +
    '<p class="muted">Term 2 estimate. Absences timing in UCI is uncertain; explore with caution.</p>' +
    '<div class="actions"><button class="primary">Predict</button><button type="button" id="low">Lower grades</button><button type="button" id="high">Higher grades</button></div></form></section>' +
    card('Live forecast & explainability', '<div id="forecast" aria-live="polite" class="loading"></div>') + '</div>' +
    card('Campus transfer · exploratory 0–100',
      '<div class="toolbar">' + studentSelect() + '<select id="campusSub"></select>' +
      '<select id="campusModel"><option>Random Forest</option><option>XGBoost</option><option>Decision Tree</option></select>' +
      '<button id="campus" class="primary">' + (publicDemo ? 'Estimate from sample grades' : 'Estimate & save') + '</button></div>' +
      '<div id="campusOut" class="muted" style="margin-top:12px"></div>');

  const f = $('#predForm');
  let seq = 0;
  let delay;
  async function run() {
    const n = ++seq;
    const d = formdata(f);
    for (const k of ['G1', 'G2', 'studytime', 'failures', 'absences']) d[k] = Number(d[k]);
    try {
      const r = await api('/api/predict', 'POST', d);
      if (n !== seq || page !== 'predict') return;
      const out = $('#forecast');
      out.className = '';
      out.innerHTML = gauge(r.expected_score, 20) +
        '<div class="center">' + tag(r.at_risk ? 'Needs support' : 'On track') +
        '<p>' + fmt(r.risk_probability * 100) + '% estimated risk · ' + E(r.profile) + '</p></div>' +
        (r.lesson
          ? '<details><summary>Suggested practice · ' + E(r.lesson.topic) + '</summary><p>' + E(r.lesson.explanation) + '</p><b>' +
            E(r.lesson.question) + '</b><details><summary>Check answer</summary>' + E(r.lesson.solution) + '</details><p>' + E(r.lesson.retry) + '</p></details>'
          : '') +
        '<h3>Why this score?</h3><small>Each feature replaced individually by its training reference. Differences are not additive or causal.</small>' +
        r.factors.map(fac => '<div class="barrow"><span>' + E(fac.feature) + '</span><div class="track"><div class="fill" style="width:' + Math.min(100, Math.abs(fac.impact) * 30) + '%;background:var(--' + (fac.impact < 0 ? 'rose' : 'green') + ')"></div></div><b>' + (fac.impact > 0 ? '+' : '') + fmt(fac.impact, 2) + '</b></div>').join('');
    } catch (e) {
      if (n === seq && $('#forecast')) {
        $('#forecast').className = '';
        $('#forecast').textContent = e.message;
      }
    }
  }
  f.onsubmit = e => { e.preventDefault(); run(); };
  f.oninput = e => { if (e.target.type === 'range') $('#v' + e.target.name).textContent = e.target.value; clearTimeout(delay); delay = setTimeout(run, 180); };
  function preset(a, b, c) {
    for (const [k, v] of Object.entries({ G1: a, G2: b, failures: c })) {
      f.elements[k].value = v;
      $('#v' + k).textContent = v;
    }
    run();
  }
  on('#low', 'click', () => preset(8, 7, 1));
  on('#high', 'click', () => preset(15, 16, 0));
  run();

  function campusSubjects() {
    $('#campusSub').innerHTML = (data.students.find(s => s.id === sid)?.subject_scores || []).map(x => '<option>' + E(x.subject) + '</option>').join('');
  }
  campusSubjects();
  on('#studentSelect', 'change', e => { sid = Number(e.target.value); campusSubjects(); });
  on('#campus', 'click', async () => {
    const r = await api('/api/campus/' + sid, 'POST', { subject: $('#campusSub').value, model: $('#campusModel').value, save: !publicDemo });
    $('#campusOut').innerHTML = '<b>' + fmt(r.expected_score) + ' / 100</b> · ' + tag(r.profile) +
      '<p>' + E(r.scope) + '</p><p>UCI risk estimate ' + fmt(r.risk_probability * 100) + '% (unvalidated campus transfer)</p>';
  });
}

function field(name, label, value = '', type = 'text', attrs = '') {
  return '<label>' + label + '<input name="' + name + '" type="' + type + '" value="' + E(value) + '" ' + attrs + '></label>';
}

function studentForm(s = {}) {
  dialog('<h2>' + (s.id ? 'Edit learner' : 'Add learner') + '</h2><form id="studentForm"><div class="fieldgrid">' +
    field('name', 'Name', s.name, 'text', 'required') +
    field('program', 'Program', s.program, 'text', 'required') +
    field('semester', 'Semester', s.semester, 'text', 'required') +
    field('email', 'Email', s.email, 'email') +
    field('exam_date', 'Exam date', s.exam_date, 'date') +
    field('attendance_pct', 'Attendance %', s.attendance_pct ?? 100, 'number', 'min="0" max="100" required') +
    field('study_hours_per_week', 'Study hours / week', s.study_hours_per_week ?? 2, 'number', 'min="0" max="168" step=".5" required') +
    field('past_failures', 'Past failures', s.past_failures ?? 0, 'number', 'min="0" max="3" required') +
    '</div><button class="primary wide">Save learner</button></form>');
  on('#studentForm', 'submit', async e => {
    e.preventDefault();
    await api('/api/students' + (s.id ? '/' + s.id : ''), s.id ? 'PUT' : 'POST', formdata(e.target));
    $('#modal').close();
    toast('Learner saved');
    navigate('students');
  });
}

function assessmentForm(studentId, r = {}) {
  if ($('#modal').open) $('#modal').close();
  dialog('<h2>' + (r.id ? 'Edit assessment' : 'Log assessment') + '</h2><form id="assessmentForm"><div class="fieldgrid">' +
    field('subject', 'Subject', r.subject, 'text', 'required') +
    field('topic', 'Topic', r.topic, 'text', 'required') +
    field('score', 'Score', r.score, 'number', 'min="0" step=".01" required') +
    field('max_score', 'Out of', r.max_score ?? 20, 'number', 'min=".01" step=".01" required') +
    field('assessment_date', 'Date', r.assessment_date ?? data.date, 'date', 'required') +
    field('study_minutes', 'Study minutes', r.study_minutes ?? 30, 'number', 'min="0" max="1440" required') +
    '<label>Type<select name="assessment_type">' + ['Quiz', 'Assignment', 'Midterm', 'Practice'].map(t => '<option ' + (r.assessment_type === t ? 'selected' : '') + '>' + t + '</option>').join('') + '</select></label></div>' +
    '<button class="primary wide">Save assessment</button></form>');
  on('#assessmentForm', 'submit', async e => {
    e.preventDefault();
    const res = await api('/api/assessments' + (r.id ? '/' + r.id : ''), r.id ? 'PUT' : 'POST', { ...formdata(e.target), student_id: studentId });
    $('#modal').close();
    toast(res.predicted_score != null ? 'Assessment saved · Updated forecast: ' + fmt(res.predicted_score) + '%' : 'Assessment saved');
    navigate('students');
  });
}

async function download(path, name) {
  const r = await api(path, 'GET', null, true);
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function profile(id) {
  if ($('#modal').open) $('#modal').close();
  const r = await api('/api/students/' + id);
  const s = r.student;
  const addAssessment = publicDemo ? '' : '<button id="addAssessment" class="primary">+ Assessment</button>';
  const rows = r.assessments.map(a => {
    const actions = publicDemo ? '' : '<td><button data-editass="' + a.id + '">Edit</button> <button data-delass="' + a.id + '" class="danger">Delete</button></td>';
    return '<tr><td>' + E(a.subject) + ' / ' + E(a.topic) + '</td><td>' + a.score + '/' + a.max_score + '</td>' + actions + '</tr>';
  }).join('');
  const topics = r.weak.slice(0, 6).map(w => bar(w.subject + ' · ' + w.topic, w.mastery)).join('') || '<p>No assessments</p>';
  dialog('<h2>' + E(s.name) + '</h2><p class="muted">' + E(s.program) + ' · Semester ' + E(s.semester) + '</p>' +
    '<div class="actions">' + tag(s.risk) + ' ' + tag(s.cluster_label || 'Unclustered') +
    (s.predicted_score != null ? '<span class="tag">Forecast ' + fmt(s.predicted_score) + '%</span>' : '') + '</div>' +
    '<div class="actions" style="margin-top:12px">' + addAssessment + '<button id="pdf">PDF report</button></div>' +
    '<h3>Priority topics</h3>' + topics + '<h3>Assessments</h3><div class="tablewrap"><table><tbody>' + rows + '</tbody></table></div>');
  on('#addAssessment', 'click', () => assessmentForm(id));
  on('#pdf', 'click', () => download('/api/report/' + id + '.pdf', 'student-report.pdf'));
  $$('[data-editass]').forEach(b => { b.onclick = safe(() => assessmentForm(id, r.assessments.find(a => a.id === +b.dataset.editass))); });
  $$('[data-delass]').forEach(b => {
    b.onclick = safe(async () => {
      if (confirm('Delete this assessment?')) {
        await api('/api/assessments/' + b.dataset.delass, 'DELETE');
        await profile(id);
      }
    });
  });
}

function studentsPage() {
  const mentor = session.user.role === 'mentor';
  const canEdit = mentor && !publicDemo;
  const mentorActions = canEdit ? '<button id="add" class="primary">+ Add learner</button><button id="bulk">Import CSV</button>' : '';
  const exportButton = mentor ? '<button id="csv">Export CSV</button>' : '';
  const batchButton = canEdit ? '<button id="batch">Batch estimates</button>' : '';
  content.innerHTML = '<section class="card"><div class="actions"><h3 style="margin:0">Learner directory</h3>' + mentorActions + exportButton + batchButton +
    '</div><div class="toolbar"><input id="search" placeholder="Search by name or program"><select id="filter"><option>All</option><option>On track</option><option>Building</option><option>Needs support</option><option>No marks</option></select><select id="sort"><option value="name">Name</option><option value="score">Score</option></select></div>' +
    '<div class="tablewrap"><table><thead><tr><th>Name</th><th>Program</th><th>Semester</th><th>Mean</th><th>Predicted</th><th>Cluster</th><th>Status</th>' + (canEdit ? '<th>Actions</th>' : '') + '</tr></thead><tbody id="roster"></tbody></table></div></section>';

  function render() {
    const search = $('#search').value.toLowerCase();
    const filter = $('#filter').value;
    const rows = data.students
      .filter(s => (s.name + ' ' + s.program).toLowerCase().includes(search) && (filter === 'All' || s.risk === filter))
      .sort((a, b) => $('#sort').value === 'name' ? a.name.localeCompare(b.name) : (b.score ?? -1) - (a.score ?? -1));
    $('#roster').innerHTML = rows.map(s => {
      const actions = canEdit ? '<td><button data-edit="' + s.id + '">Edit</button> <button data-delete="' + s.id + '" class="danger">Delete</button></td>' : '';
      return '<tr><td><button data-open="' + s.id + '">' + E(s.name) + '</button></td><td>' + E(s.program) + '</td><td>' + E(s.semester) + '</td><td>' + fmt(s.score) +
        '</td><td>' + (s.predicted_score == null ? '—' : fmt(s.predicted_score) + '%') + '</td><td>' + tag(s.cluster_label || 'Pending') + '</td><td>' + tag(s.risk) + '</td>' + actions + '</tr>';
    }).join('') || '<tr><td colspan="' + (canEdit ? 8 : 7) + '">No matching learners</td></tr>';
    $$('[data-open]').forEach(b => { b.onclick = safe(() => profile(+b.dataset.open)); });
    $$('[data-edit]').forEach(b => { b.onclick = safe(() => studentForm(data.students.find(s => s.id === +b.dataset.edit))); });
    $$('[data-delete]').forEach(b => {
      b.onclick = safe(async () => {
        if (confirm('Delete learner and related assessments?')) {
          await api('/api/students/' + b.dataset.delete, 'DELETE');
          navigate('students');
        }
      });
    });
  }
  render();
  on('#search', 'input', render);
  on('#filter', 'change', render);
  on('#sort', 'change', render);
  on('#add', 'click', () => studentForm());
  on('#csv', 'click', () => download('/api/export.csv', 'cohort.csv'));
  on('#bulk', 'click', bulk);
  on('#batch', 'click', async () => {
    const j = await api('/api/batch', 'POST', {});
    dialog('<h2>Batch exploratory estimates</h2><p>Uses recent grades, attendance, study hours and failures. Logs a cohort risk summary email when done.</p><div id="batchStatus"></div>');
    while ($('#modal').open) {
      const r = await api('/api/jobs/' + j.id);
      $('#batchStatus').innerHTML = '<progress max="' + Math.max(1, r.total) + '" value="' + r.processed + '"></progress><p>' + E(r.status) + ' · ' + r.processed + '/' + r.total + '</p><p>' + E(JSON.parse(r.summary_json || '{}').message || '') + '</p>';
      if (r.status !== 'running') break;
      await new Promise(res => setTimeout(res, 600));
    }
  });
}

function parseCSV(s) {
  const rows = [];
  let row = [];
  let v = '';
  let q = false;
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (c === '"') {
      if (q && s[i + 1] === '"') { v += '"'; i++; } else q = !q;
    } else if (c === ',' && !q) {
      row.push(v); v = '';
    } else if (c === '\n' && !q) {
      row.push(v.replace(/\r$/, '')); rows.push(row); row = []; v = '';
    } else v += c;
  }
  if (v || row.length) { row.push(v); rows.push(row); }
  if (q) throw Error('Unclosed CSV quote');
  const h = rows.shift().map(x => x.trim().toLowerCase());
  return rows.filter(r => r.some(Boolean)).map(r => Object.fromEntries(h.map((k, i) => [k, r[i] ?? ''])));
}

function bulk() {
  dialog('<h2>Bulk learner import</h2><p class="muted">CSV headers: name, program, semester. Optional exam_date, email, attendance_pct, study_hours_per_week, past_failures.</p><input id="csvFile" type="file" accept=".csv"><button id="previewCSV">Validate rows</button><div id="csvPreview"></div>');
  let rows;
  on('#previewCSV', 'click', async () => {
    const f = $('#csvFile').files[0];
    if (!f) throw Error('Choose CSV');
    rows = parseCSV(await f.text());
    const p = await api('/api/import', 'POST', { rows });
    $('#csvPreview').innerHTML = '<p>' + p.valid + ' valid rows</p><pre>' + E(JSON.stringify(p.preview, null, 2)) + '</pre><button id="confirmCSV" class="primary">Confirm import</button>';
    on('#confirmCSV', 'click', async () => {
      const r = await api('/api/import', 'POST', { rows, confirm: true });
      $('#modal').close();
      toast(r.imported + ' learners imported');
      navigate('students');
    });
  });
}

async function roadmap() {
  const planTitle = publicDemo ? 'Sample 7-day study plan' : 'Personal 7-day study plan';
  const generateButton = publicDemo ? '' : '<button id="makePlan" class="primary">Generate / refresh 7-day plan</button>';
  content.innerHTML =
    '<div class="grid">' +
    card(planTitle, '<div class="actions">' + studentSelect() + generateButton + '</div><div id="tasks"></div>') +
    card('Weak subjects & activity', '<div id="activity"></div>') +
    '</div>' +
    card('Explainable resource recommendations', '<div id="matchedRecs" class="grid"></div>') +
    card('Full resource library (40 references)', '<div class="toolbar"><input id="resourceSearch" placeholder="Search subjects or topics"></div><div id="resources" class="grid"></div>');

  const all = await api('/api/resources');
  if (page !== 'roadmap') return;
  function renderResources() {
    const q = $('#resourceSearch').value.toLowerCase();
    $('#resources').innerHTML = all
      .filter(r => (r.subject + ' ' + r.title + ' ' + r.difficulty).toLowerCase().includes(q))
      .map(r => '<section class="card resource"><small>' + E(r.subject) + ' · ' + E(r.difficulty) + ' · ' + r.duration_mins + ' min</small><h3>' + E(r.title) + '</h3><a href="' + E(r.url) + '" target="_blank" rel="noopener noreferrer">Open reference ↗</a></section>')
      .join('') || '<p>No matches</p>';
  }
  renderResources();
  on('#resourceSearch', 'input', renderResources);

  async function tasks(method = 'GET') {
    if (!sid) {
      $('#tasks').textContent = publicDemo ? 'No sample learners available' : 'Add a learner first';
      return;
    }
    const [plan, prof, rec] = await Promise.all([
      api('/api/tasks/' + sid, method),
      api('/api/students/' + sid),
      api('/api/recommend/' + sid),
    ]);
    if (page !== 'roadmap') return;
    const progress = publicDemo ? '' : '<p class="muted">' + plan.filter(t => t.is_completed).length + ' / ' + plan.length + ' completed</p>';
    $('#tasks').innerHTML = progress + (plan.map(task => {
      const item = '<div><b>' + E(task.title) + '</b><small> · ' + E(task.scheduled_date) + (task.duration_mins ? ' · ' + task.duration_mins + 'm' : '') + '</small>' +
        (task.description ? '<br><small>' + E(task.description) + '</small>' : '') + '</div>';
      if (publicDemo) return '<div class="task">' + item + '</div>';
      return '<label class="task ' + (task.is_completed ? 'done' : '') + '"><input type="checkbox" data-task="' + task.id + '" ' + (task.is_completed ? 'checked' : '') + '>' + item + '</label>';
    }).join('') || '<p class="muted">Click Generate to build a personalized 7-day plan from weak topics.</p>');

    $$('[data-task]').forEach(b => {
      b.onchange = safe(async () => {
        await api('/api/task/' + b.dataset.task, 'PATCH', { completed: b.checked });
        toast(b.checked ? 'Task completed ✓' : 'Task reopened');
        await tasks();
      });
    });

    const dates = new Set(prof.assessments.map(a => a.assessment_date));
    const now = new Date(data.date + 'T12:00:00Z');
    const heat = Array.from({ length: 42 }, (_, i) => {
      const d = new Date(now);
      d.setUTCDate(d.getUTCDate() - 41 + i);
      const iso = d.toISOString().slice(0, 10);
      return '<span class="' + (dates.has(iso) ? 'on' : '') + '" title="' + iso + '"></span>';
    }).join('');

    const weakHtml = rec.weak_topics.slice(0, 8).map(w =>
      '<div style="margin:10px 0">' + bar(w.subject + ' · ' + w.topic, w.mastery) +
      '<small>' + tag(w.priority) + ' · Urgency ' + fmt(w.urgency) +
      (w.trend ? ' · Trend ' + (w.trend > 0 ? '+' : '') + fmt(w.trend) + '%' : '') + ' · ' + E(w.recommended_action) + '</small></div>'
    ).join('') || '<p class="muted">No assessments recorded yet.</p>';
    $('#activity').innerHTML = '<div class="heat">' + heat + '</div><p class="muted">42-day assessment activity</p>' + weakHtml;

    $('#matchedRecs').innerHTML = rec.resources.slice(0, 6).map(r =>
      '<section class="card resource"><div class="actions"><small>' + E(r.subject) + ' · ' + E(r.type) + ' · ' + r.duration_mins + ' min</small><span class="tag safe">' + r.match_score + '% match</span></div>' +
      '<h3>' + E(r.title) + '</h3><small>' + E(r.match_reason) + '</small><a href="' + E(r.url) + '" target="_blank" rel="noopener noreferrer">Open reference ↗</a></section>'
    ).join('') || '<p class="muted">Add assessments to generate targeted recommendations.</p>';
  }
  on('#studentSelect', 'change', async e => { sid = +e.target.value; await tasks(); });
  on('#makePlan', 'click', () => tasks('POST'));
  return tasks();
}

function scatter(points, cluster = false) {
  if (!points.length) return '';
  const xs = points.map(p => cluster ? p.x : p.actual);
  const ys = points.map(p => cluster ? p.y : p.predicted);
  const x0 = cluster ? Math.min(...xs) : 0;
  const x1 = cluster ? Math.max(...xs) : 20;
  const y0 = cluster ? Math.min(...ys) : 0;
  const y1 = cluster ? Math.max(...ys) : 20;
  const X = x => 28 + (x - x0) / (x1 - x0 || 1) * 300;
  const Y = y => 162 - (y - y0) / (y1 - y0 || 1) * 140;
  return '<svg class="chart" viewBox="0 0 350 188" role="img" aria-label="' + (cluster ? 'PCA cluster scatter' : 'Actual versus predicted grade') + '"><path d="M28 12 V162 H330" fill="none" stroke="var(--line)" stroke-width="2"/>' +
    (!cluster ? '<path d="M28 162 L328 22" stroke="var(--muted)" stroke-dasharray="4 4"/>' : '') +
    points.map((p, i) => '<circle cx="' + X(xs[i]) + '" cy="' + Y(ys[i]) + '" r="3" opacity=".7" fill="' +
      (cluster ? ['#8c96ff', '#22d3ee', '#34d399', '#fbbf24', '#fb7185'][p.cluster % 5] : 'var(--accent)') +
      '"><title>' + (cluster ? 'Cluster ' + (p.cluster + 1) : 'Actual ' + p.actual + ' | predicted ' + fmt(p.predicted, 2)) + '</title></circle>').join('') + '</svg>';
}

async function models() {
  content.innerHTML =
    '<section class="card"><div class="toolbar"><label>Dataset<select id="modelSubject">' +
    datasetOptions('Kaggle / Custom uploaded') +
    '</select></label><button id="reloadModel">Refresh metrics</button></div><p class="muted">Held-out test metrics, EDA &amp; feature selection. CV selects hyperparameters on training folds only.</p><div id="modelOut"></div></section>' +
    (!publicDemo && session.user.role === 'mentor' && !session.user.demo
      ? card('UCI / Kaggle Education CSV retraining', '<p>Upload any UCI or Kaggle Education CSV (e.g., Students Performance in Exams with math/reading/writing scores, or Student Performance Factors with Attendance &amp; Hours Studied). Columns are auto-mapped without target leakage and isolated under Custom.</p><input id="trainFile" type="file" accept=".csv"><button id="train" class="primary">Train models</button><div id="job"></div>')
      : '');

  async function refresh() {
    const sub = $('#modelSubject').value;
    const [d, eda] = await Promise.all([
      api('/api/model-lab?subject=' + sub),
      api('/api/eda?subject=' + sub).catch(() => null),
    ]);
    if (page !== 'models') return;
    const f = d.models['Random Forest'];
    const edaHtml = eda
      ? '<div class="grid">' +
        card('EDA · Grade distribution & risk balance',
          '<p class="muted">' + E(eda.source_schema) + ' · Missing cells: ' + eda.missing_total +
          (eda.risk_balance ? ' · At-risk (G3 &lt; 10): ' + eda.risk_balance.at_risk_count + ' (' + eda.risk_balance.at_risk_pct + '%)' : '') + '</p>' +
          (eda.grade_distribution?.length
            ? eda.grade_distribution.map(b => bar(b.bucket, b.G3, Math.max(1, eda.rows))).join('')
            : '<p class="muted">Grade buckets computed when training CSV is present.</p>')) +
        card('Feature selection signal',
          (eda.feature_selection || []).map(fs => '<div class="barrow"><span>' + E(fs.feature) + '</span><div class="track"><div class="fill" style="width:' + Math.min(100, fs.score * 100) + '%"></div></div><b>' + fmt(fs.score, 2) + '</b></div>').join('') +
          '<small>Signals: ' + (eda.feature_selection || []).slice(0, 4).map(fs => E(fs.feature + ' (' + fs.signal + ')')).join(' · ') + '</small>') +
        '</div>'
      : '';

    $('#modelOut').innerHTML =
      '<div class="grid kpis">' +
      metric('RECORDS', d.rows, d.train + ' train · ' + d.test + ' test') +
      metric('RF MAE', fmt(f.MAE, 2), 'Marks / 20') +
      metric('RF ACCURACY', fmt(f.accuracy * 100) + '%', 'At-risk classification') +
      metric('G2 BASELINE', fmt(d.baseline_mae, 2), 'Mean absolute error') +
      '</div><div class="tablewrap"><table><thead><tr><th>Model</th><th>MAE</th><th>RMSE</th><th>R²</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>F1</th><th>ROC AUC</th></tr></thead><tbody>' +
      Object.entries(d.models).map(([k, v]) => '<tr><td>' + E(k) + '</td>' + ['MAE', 'RMSE', 'R2', 'accuracy', 'precision', 'recall', 'F1', 'AUC'].map(t => '<td>' + fmt(v[t], 3) + '</td>').join('') + '</tr>').join('') +
      '</tbody></table></div>' + edaHtml + '<div class="grid">' +
      card('Actual vs predicted · Random Forest', scatter(f.points)) +
      card('Confusion matrix · Random Forest', '<div class="matrix">' + f.matrix.flat().map((n, i) => '<div><small>' + ['True negative', 'False positive', 'False negative', 'True positive'][i] + '</small><div class="metric">' + n + '</div></div>').join('') + '</div>') +
      card('K-Means · PCA training profiles', scatter(d.scatter, true) + d.clusters.map(c => '<p><span class="tag">Cluster ' + (c.id + 1) + '</span> ' + E(c.label) + ' · ' + c.count + ' records (mean G2 ' + fmt(c.mean_G2) + ')</p>').join('')) +
      card('Silhouette selection', d.curve.map(c => bar('k = ' + c.k, c.silhouette, 1)).join('') + '<small>Inertia: ' + d.curve.map(c => c.k + ': ' + fmt(c.inertia, 0)).join(' · ') + '</small>') +
      card('Forest feature importance', Object.entries(d.importance).sort((a, b) => b[1] - a[1]).map(([k, v]) => bar(k, v * 100)).join('')) +
      card('Decision Tree rules', '<details><summary>View fitted rules</summary><pre>' + E(d.rules) + '</pre></details><small>Numeric features standardized by training preprocessing.</small>') +
      '</div>';
  }
  refresh().catch(showError);
  on('#modelSubject', 'change', refresh);
  on('#reloadModel', 'click', refresh);
  on('#train', 'click', async () => {
    const f = $('#trainFile').files[0];
    if (!f) throw Error('Choose a CSV');
    const form = new FormData();
    form.append('file', f);
    const j = await api('/api/retrain', 'POST', form);
    const mapNote = j.mapping ? '<p class="muted">Schema: ' + E(j.mapping.source_schema) + ' · ' + j.mapping.clean_rows + ' clean rows</p>' : '';
    while (page === 'models') {
      const r = await api('/api/jobs/' + j.id);
      const msg = JSON.parse(r.summary_json || '{}').message || '';
      $('#job').innerHTML = mapNote + '<p>' + E(r.status) + ' · ' + r.processed + '% ' + E(msg) + '</p><progress max="100" value="' + r.processed + '"></progress>';
      if (r.status !== 'running') {
        if (r.status === 'done') {
          $('#modelSubject').value = 'custom';
          await refresh();
        }
        break;
      }
      await new Promise(res => setTimeout(res, 750));
    }
  });
}

async function emails() {
  const smtp = data.smtp || { mode: 'preview', configured: false };
  const modeTag = smtp.configured
    ? '<span class="tag safe">Live SMTP Active · ' + E(smtp.host) + '</span>'
    : '<span class="tag">Local Preview Mode (set SMTP_* env vars for live delivery)</span>';

  content.innerHTML = card(
    'Automated email intervention center',
    '<p class="muted">' + modeTag + ' · Seven-day per-alert non-spam cooldown enforced.</p>' +
    '<div class="toolbar">' + studentSelect() +
    '<select id="kind">' + ['at_risk', 'weekly_digest', 'post_test', 'reminder', 'batch_summary'].map(k => '<option>' + k + '</option>').join('') + '</select>' +
    '<button id="sendPreview" class="primary">' + (smtp.configured ? 'Send / log alert' : 'Create email preview') + '</button>' +
    '<button id="runScheduled">Run weekly digests &amp; reminders</button></div>' +
    '<label style="margin:10px 0"><input type="checkbox" id="forceSend"> Bypass 7-day cooldown (manual override)</label>' +
    '<div id="mailLog"></div>',
  );

  async function refresh() {
    const logs = await api('/api/emails');
    if (page !== 'emails') return;
    $('#mailLog').innerHTML = logs.map(l =>
      '<details><summary>' + E(l.subject) + ' · ' + E(l.status) + ' · ' + E(String(l.sent_at || '').slice(0, 10)) + '</summary>' +
      '<iframe title="Email preview" sandbox srcdoc="' + E(l.body_html) + '"></iframe></details>'
    ).join('') || '<p>No email activity yet.</p>';
  }
  on('#studentSelect', 'change', e => { sid = +e.target.value; });
  on('#sendPreview', 'click', async () => {
    const r = await api('/api/email/' + sid, 'POST', { kind: $('#kind').value, force: $('#forceSend').checked });
    toast('Email status: ' + r.status);
    refresh();
  });
  on('#runScheduled', 'click', async () => {
    const r = await api('/api/emails/run-scheduled', 'POST', {});
    toast('Scheduled run: ' + r.results.weekly_digest + ' digests, ' + r.results.reminder + ' reminders, ' + r.results.skipped_cooldown + ' cooldown-skipped');
    refresh();
  });
  refresh();
}

function settings() {
  const exitLabel = publicDemo ? 'Exit demo' : 'Sign out';
  const removeSamples = !publicDemo && session.user.role === 'mentor' && data.students.some(s => s.is_demo)
    ? '<button id="clearDemo" class="danger">Remove sample profiles</button>'
    : '';
  const smtp = data.smtp || { mode: 'preview' };
  const statusPills = '<div class="actions" style="margin:12px 0"><span class="tag">DB: ' + E(data.db_engine || 'sqlite') +
    '</span><span class="tag">Email: ' + E(smtp.mode) + '</span><span class="tag">Records: ' + (publicDemo ? 'Read-only demo' : 'Encrypted at rest') + '</span></div>';
  const note = publicDemo
    ? 'This public demo uses fictional learner records. Campus predictions are exploratory transfers of UCI models.'
    : 'StudyFlow Pro supports SQLite (WAL) or PostgreSQL via DATABASE_URL, live SMTP via SMTP_* env vars, encrypted student contact records, and UCI/Kaggle retraining.';
  content.innerHTML = card('Workspace preferences & guardrails', '<div class="actions"><button id="theme2">Toggle dark / light</button><button id="logout2">' + exitLabel + '</button>' + removeSamples + '</div>' + statusPills + '<p class="muted">' + note + '</p>');
  on('#theme2', 'click', toggleTheme);
  on('#logout2', 'click', () => $('#logout').click());
  on('#clearDemo', 'click', async () => {
    if (confirm('Remove sample profiles and their assessments?')) {
      await api('/api/demo-data', 'DELETE');
      navigate('overview');
    }
  });
}
