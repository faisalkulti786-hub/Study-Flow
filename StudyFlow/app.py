"""StudyFlow learning intelligence dashboard. Run: python StudyFlow/app.py."""
import datetime as dt
import json
import math
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from flask import Flask, Response, g, jsonify, render_template, request, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash

from ml.predict import get_eda, load, predict
from services.auth_service import authenticate, token
from services.crypto_service import decrypt_value, derive_setup_code, encrypt_value
from services.db_service import connect_db, is_postgres_active, migrate_schema
from services.email_service import preview, smtp_status
from services.export_service import csv_report, pdf_report
from services.jobs import update as update_job
from services.recommender import generate, ranked, recommend_bundle, seed

BASE = Path(__file__).resolve().parent
PUBLIC_DEMO = os.environ.get('STUDYFLOW_PUBLIC_DEMO') == '1'
app = Flask(__name__, static_folder=str(BASE / 'static'), template_folder=str(BASE))

if PUBLIC_DEMO:
    demo_directory = TemporaryDirectory(prefix='studyflow-')
    database_path = str(Path(demo_directory.name) / 'demo.db')
else:
    database_path = os.getenv('STUDYFLOW_DB', str(BASE / 'studyflow.db'))

app.config.update(MAX_CONTENT_LENGTH=5 * 1024 * 1024, DB=database_path)

PUBLIC_DEMO_ROLES = {'Bearer public-student': 'student', 'Bearer public-mentor': 'mentor'}
PUBLIC_DEMO_ENDPOINTS = {
    ('GET', 'health'), ('POST', 'demo'), ('GET', 'overview'),
    ('GET', 'student_detail'), ('GET', 'model_lab'), ('GET', 'eda_report'),
    ('GET', 'resources'), ('GET', 'tasks'), ('GET', 'recommend_student'),
    ('GET', 'export_csv'), ('GET', 'export_pdf'),
    ('POST', 'prediction'), ('POST', 'campus'),
}


class ForbiddenError(Exception):
    pass


class NotFoundError(Exception):
    pass


def private_key():
    env_secret = os.getenv('STUDYFLOW_SECRET', '').strip()
    if env_secret and len(env_secret) >= 32:
        return env_secret
    p = Path(app.config['DB'] + '.secret')
    if not p.exists():
        p.write_text(secrets.token_hex(32))
        try:
            p.chmod(0o600)
        except OSError:
            pass
    return p.read_text().strip()


SECRET = None if PUBLIC_DEMO else private_key()
MENTOR_SETUP_CODE = None if PUBLIC_DEMO else (
    os.getenv('MENTOR_SETUP_CODE', '').strip() or derive_setup_code(SECRET)
)


def today():
    tz_name = os.getenv('STUDYFLOW_TZ', 'Asia/Kolkata')
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = dt.timezone.utc
    return dt.datetime.now(tz).date()


def connect(*, initializing=False):
    return connect_db(app.config['DB'], public_demo=PUBLIC_DEMO, initializing=initializing)


def db():
    if 'db' not in g:
        g.db = connect()
    return g.db


@app.teardown_appcontext
def close(_):
    if 'db' in g:
        g.db.close()


def migrate():
    pg = is_postgres_active(PUBLIC_DEMO)
    fresh = (not pg) and (not Path(app.config['DB']).exists())
    c = connect(initializing=True)
    migrate_schema(c, is_postgres=pg)
    for role in ('mentor', 'student'):
        if c.execute('select 1 from users where email=?', (role + '@demo.local',)).fetchone():
            continue
        password_hash = '!' if PUBLIC_DEMO else generate_password_hash(secrets.token_hex(16), method='pbkdf2:sha256:600000')
        c.execute(
            'insert or ignore into users(email,password_hash,full_name,role,is_verified,is_demo) values(?,?,?,?,1,1)',
            (role + '@demo.local', password_hash, role.title() + ' Demo', role),
        )
    has_students = c.execute('select 1 from students limit 1').fetchone()
    if fresh or (pg and not has_students):
        sample_marks = [('Python', 'Loops', 8), ('DBMS', 'SQL Joins', 9)]
        if PUBLIC_DEMO:
            sample_marks.append(('Python', 'Functions', 9))
        for i, (name, program, semester, marks, att, hrs, fails) in enumerate([
            ('Riya Sharma', 'B.Tech CSE', '3', sample_marks, 92, 6, 0),
            ('Aman Verma', 'B.Tech CSE', '3', [('Data Structures', 'Arrays', 5), ('Python', 'Loops', 6), ('Data Structures', 'Trees', 4)], 74, 2, 1),
            ('Neha Gupta', 'B.Tech CSE', '5', [('Java', 'OOP', 8), ('DBMS', 'Transactions', 5), ('DBMS', 'SQL Joins', 6)], 85, 4, 0),
        ]):
            ident = c.execute(
                'insert into students(name,program,semester,exam_date,is_demo,attendance_pct,study_hours_per_week,past_failures) values(?,?,?,?,1,?,?,?)',
                (name, program, semester, (today() + dt.timedelta(days=18 + i * 9)).isoformat(), att, hrs, fails),
            ).lastrowid
            for j, (subject, topic, score) in enumerate(marks):
                c.execute(
                    'insert into assessments(student_id,subject,topic,score,max_score,study_minutes,assessment_date) values(?,?,?,?,?,?,?)',
                    (ident, subject, topic, score, 10, 30, (today() - dt.timedelta(days=3 - j)).isoformat()),
                )
    student_user = c.execute("select id from users where email='student@demo.local'").fetchone()[0]
    c.execute('update students set user_id=? where id=(select min(id) from students where is_demo=1) and user_id is null', (student_user,))
    seed(c)
    c.commit()
    c.close()


migrate()


def body():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        raise ValueError('Expected JSON object')
    return d


def required(d, k):
    v = d.get(k)
    if not isinstance(v, str) or not v.strip() or len(v) > 200:
        raise ValueError(k + ' required (max 200 characters)')
    return v.strip()


def number(d, k, lo, hi, default=None):
    v = d.get(k, default)
    if v in (None, ''):
        v = default
    if isinstance(v, bool):
        raise ValueError(k + ' invalid')
    try:
        v = float(v)
    except (ValueError, TypeError):
        raise ValueError(k + ' required')
    if not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(k + ' outside range')
    return v


def dateval(d, k, default=None):
    v = d.get(k) or default
    return dt.date.fromisoformat(v).isoformat() if v else None


@app.errorhandler(ValueError)
def invalid(e):
    return jsonify(error=str(e)), 400


@app.errorhandler(ForbiddenError)
def forbidden(e):
    return jsonify(error=str(e)), 403


@app.errorhandler(NotFoundError)
def not_found(e):
    return jsonify(error=str(e)), 404


@app.errorhandler(413)
def large(_):
    return jsonify(error='Upload too large'), 413


@app.before_request
def protect():
    if PUBLIC_DEMO and request.path.startswith('/api/'):
        method = 'GET' if request.method == 'HEAD' else request.method
        if (method, request.endpoint) not in PUBLIC_DEMO_ENDPOINTS:
            return jsonify(error='This action is unavailable in the public demo.'), 403
        if request.endpoint in ('health', 'demo'):
            return
        role = PUBLIC_DEMO_ROLES.get(request.headers.get('Authorization'))
        g.user = db().execute('select * from users where role=? and is_demo=1', (role,)).fetchone()
        if not g.user:
            return jsonify(error='Open a student or mentor demo first.'), 401
        return
    if not request.path.startswith('/api/') or request.path in (
        '/api/login', '/api/register', '/api/demo', '/api/verify', '/api/health', '/api/openapi.json',
    ):
        return
    g.user = authenticate(SECRET, db())
    if not g.user or not g.user['is_verified']:
        return jsonify(error='Sign in with a verified account'), 401


def mentor():
    if g.user['role'] != 'mentor':
        raise ForbiddenError('Mentor role required')


def scope():
    if g.user['role'] == 'student':
        return 'user_id=?', (g.user['id'],)
    if g.user['is_demo']:
        return 'is_demo=1', ()
    return '1=1', ()


def _decrypt_student(row):
    d = dict(row)
    if d.get('email'):
        d['email'] = decrypt_value(d['email'], SECRET)
    return d


def roster():
    q, p = scope()
    return [_decrypt_student(r) for r in db().execute('select * from students where ' + q + ' order by id', p)]


def student(sid):
    q, p = scope()
    r = db().execute('select * from students where id=? and ' + q, (sid, *p)).fetchone()
    if not r:
        raise NotFoundError('Student not found or outside your account')
    return _decrypt_student(r)


def assessments(sid):
    student(sid)
    return [dict(r) for r in db().execute('select * from assessments where student_id=? order by assessment_date,id', (sid,))]


def user_result(u):
    session_token = 'public-' + u['role'] if PUBLIC_DEMO else token(u, SECRET)
    return dict(token=session_token, user=dict(id=u['id'], name=u['full_name'], role=u['role'], demo=bool(u['is_demo'])))


def _campus_features(s, rows):
    hours = s.get('study_hours_per_week')
    failures = s.get('past_failures')
    if hours is None or failures is None:
        return None
    valid = [r for r in rows if (r.get('max_score') or 0) > 0]
    if len(valid) < 2:
        return None
    values = dict(
        G1=max(0.0, min(20.0, 20.0 * valid[-2]['score'] / valid[-2]['max_score'])),
        G2=max(0.0, min(20.0, 20.0 * valid[-1]['score'] / valid[-1]['max_score'])),
        studytime=1 if hours < 2 else 2 if hours < 5 else 3 if hours <= 10 else 4,
        failures=max(0, min(3, int(failures))),
    )
    att = s.get('attendance_pct')
    if att is not None:
        values['absences'] = max(0.0, min(93.0, round((100.0 - float(att)) * 0.35, 1)))
    return values


def _estimate_student_subject(s, rows, subject_name=None, model='Random Forest'):
    valid = [r for r in rows if (r.get('max_score') or 0) > 0]
    if subject_name:
        valid = [r for r in valid if r['subject'] == subject_name]
    else:
        groups = {}
        for r in valid:
            groups.setdefault(r['subject'], []).append(r)
        eligible = [(sub, rs) for sub, rs in groups.items() if len(rs) >= 2]
        if not eligible:
            return None, None
        subject_name, valid = max(eligible, key=lambda x: (x[1][-1]['assessment_date'], len(x[1])))
    vals = _campus_features(s, valid)
    if not vals:
        return None, None
    res = predict('mat', vals, model=model)
    res['expected_score'] = round(res['expected_score'] * 5.0, 1)
    res['subject'] = subject_name
    res['scope'] = (
        'Exploratory UCI transfer using two recent grades in the selected subject, study hours, '
        'past failures, and attendance-derived absences. Not independently validated for campus grading.'
    )
    return res, subject_name


def _latest_prediction(sid):
    row = db().execute(
        'select * from predictions where student_id=? order by id desc limit 1', (sid,)
    ).fetchone()
    return dict(row) if row else None


@app.get('/')
def index():
    return render_template('index.html', public_demo=PUBLIC_DEMO)


@app.get('/api/health')
def health():
    return jsonify(
        status='ok',
        date=today().isoformat(),
        db_engine='postgresql' if is_postgres_active(PUBLIC_DEMO) else 'sqlite',
        smtp=smtp_status(),
        encryption='enc:v1' if SECRET else 'public-demo',
    )


@app.post('/api/demo')
def demo():
    role = body().get('role')
    if role not in ('student', 'mentor'):
        raise ValueError('Choose a role')
    return jsonify(user_result(db().execute('select * from users where email=?', (role + '@demo.local',)).fetchone()))


@app.post('/api/register')
def register():
    d = body()
    email = required(d, 'email').lower()
    name = required(d, 'name')
    pw = required(d, 'password')
    role = d.get('role', 'student')
    if '@' not in email or len(pw) < 8 or role not in ('student', 'mentor'):
        raise ValueError('Valid email, role and 8+ character password required')
    if role == 'mentor' and not secrets.compare_digest(str(d.get('setup_code', '')), MENTOR_SETUP_CODE):
        raise ValueError('Mentor setup code is printed in the local terminal')
    vt = secrets.token_urlsafe(24)
    try:
        uid = db().execute(
            'insert into users(email,password_hash,full_name,role,verification_token) values(?,?,?,?,?)',
            (email, generate_password_hash(pw, method='pbkdf2:sha256:600000'), name, role, vt),
        ).lastrowid
    except Exception as exc:
        if 'unique' in str(exc).lower() or isinstance(exc, sqlite3.IntegrityError):
            raise ValueError('Email already registered')
        raise
    sid = None
    if role == 'student':
        program = (str(d.get('program', '')).strip() or 'Undeclared')[:200]
        semester = (str(d.get('semester', '')).strip() or '1')[:200]
        exam_date = dateval(d, 'exam_date')
        attendance = number(d, 'attendance_pct', 0, 100, 90)
        hours = number(d, 'study_hours_per_week', 0, 168, 4)
        failures = int(number(d, 'past_failures', 0, 3, 0))
        sid = db().execute(
            'insert into students(user_id,name,email,program,semester,exam_date,attendance_pct,study_hours_per_week,past_failures,is_demo) values(?,?,?,?,?,?,?,?,?,0)',
            (uid, name, encrypt_value(email, SECRET), program, semester, exam_date, attendance, hours, failures),
        ).lastrowid
    base_url = os.getenv('APP_BASE_URL', request.host_url.rstrip('/'))
    verify_url = f'{base_url}/api/verify?token={vt}'
    mail_status = preview(
        db(), sid, email, 'onboarding',
        f'Welcome {name}! Verify your StudyFlow account to start tracking assessments and personalized study plans.',
        context={'student_name': name, 'verify_url': verify_url, 'bullets': [f'Verification code: {vt}']},
        secret=SECRET,
    )
    db().commit()
    msg = (
        'Account created and verification email sent via SMTP.'
        if mail_status == 'sent'
        else 'Account created. Local preview verification code shown below; configure SMTP_* env vars for live delivery.'
    )
    return jsonify(message=msg, verification_token=vt, email_status=mail_status)


@app.route('/api/verify', methods=['GET', 'POST'])
def verify():
    tok = request.args.get('token') if request.method == 'GET' else body().get('token')
    if not tok:
        raise ValueError('Verification code required')
    r = db().execute('update users set is_verified=1,verification_token=null where verification_token=?', (tok,))
    if not r.rowcount:
        raise ValueError('Invalid verification code')
    db().commit()
    if request.method == 'GET':
        return Response(
            '<!doctype html><html><body style="font:16px sans-serif;padding:40px;background:#080b14;color:#f2f4ff">'
            '<h2>Account verified</h2><p>Your StudyFlow account is active. You can now <a href="/" style="color:#8c96ff">sign in</a>.</p></body></html>',
            mimetype='text/html',
        )
    return jsonify(ok=True)


@app.post('/api/login')
def login():
    d = body()
    u = db().execute('select * from users where email=?', (str(d.get('email', '')).lower(),)).fetchone()
    if not u or not check_password_hash(u['password_hash'], str(d.get('password', ''))) or not u['is_verified']:
        return jsonify(error='Invalid credentials or unverified account'), 401
    return jsonify(user_result(u))


def summarize(s, *, include_live_estimate=False):
    rows = assessments(s['id'])
    groups = {}
    for r in rows:
        if r['max_score'] > 0:
            groups.setdefault(r['subject'], []).append(100 * r['score'] / r['max_score'])
    vals = [v for a in groups.values() for v in a]
    score = sum(vals) / len(vals) if vals else None
    latest_pred = _latest_prediction(s['id'])
    predicted_score = round(float(latest_pred['predicted_score']), 1) if latest_pred and latest_pred.get('predicted_score') is not None else None
    risk_prob = round(float(latest_pred['risk_probability']), 3) if latest_pred and latest_pred.get('risk_probability') is not None else None
    cluster_label = s.get('cluster_label')

    if predicted_score is None and include_live_estimate:
        try:
            est, _ = _estimate_student_subject(s, rows)
            if est:
                predicted_score = est['expected_score']
                risk_prob = round(est['risk_probability'], 3)
                cluster_label = cluster_label or est['profile']
        except Exception:
            pass

    return {
        **s,
        'cluster_label': cluster_label,
        'assessment_count': len(rows),
        'score': round(score, 1) if score is not None else None,
        'predicted_score': predicted_score,
        'risk_probability': risk_prob,
        'subject_scores': [dict(subject=k, score=round(sum(v) / len(v), 1)) for k, v in groups.items()],
        'risk': 'No marks' if score is None else 'Needs support' if score < 60 else 'Building' if score < 75 else 'On track',
    }


@app.get('/api/overview')
def overview():
    rows = [summarize(s, include_live_estimate=True) for s in roster()]
    scores = [s['score'] for s in rows if s['score'] is not None]
    cluster_counts = {}
    for s in rows:
        lbl = s.get('cluster_label') or 'Unclustered'
        cluster_counts[lbl] = cluster_counts.get(lbl, 0) + 1
    return jsonify(
        students=rows,
        summary=dict(
            student_count=len(rows),
            assessment_count=sum(s['assessment_count'] for s in rows),
            average_score=round(sum(scores) / len(scores), 1) if scores else None,
            at_risk_count=sum(s['risk'] == 'Needs support' for s in rows),
        ),
        cluster_summary=[{'label': k, 'count': v} for k, v in sorted(cluster_counts.items(), key=lambda x: -x[1])],
        smtp=smtp_status(),
        db_engine='postgresql' if is_postgres_active(PUBLIC_DEMO) else 'sqlite',
        date=today().isoformat(),
        scope='Assessment summaries with exploratory UCI predictions where eligible',
    )


@app.post('/api/campus/<int:sid>')
def campus(sid):
    s = student(sid)
    rows = [r for r in assessments(sid) if r['max_score'] > 0]
    if len(rows) < 2:
        raise ValueError('Add at least two assessments to estimate')
    d = body()
    name = d.get('subject')
    sub_rows = [r for r in rows if r['subject'] == name]
    if len(sub_rows) < 2:
        raise ValueError('Need two assessments in the selected subject')
    if s['study_hours_per_week'] is None or s['past_failures'] is None:
        raise ValueError('Set study hours and past failures in student profile')
    model = d.get('model', 'Random Forest')
    result, _ = _estimate_student_subject(s, sub_rows, subject_name=name, model=model)
    if not result:
        raise ValueError('Insufficient valid assessment inputs for estimate')
    if not PUBLIC_DEMO and d.get('save') is True:
        risk_lbl = 'Needs support' if result['at_risk'] else 'On track'
        db().execute(
            'insert into predictions(student_id,model_name,predicted_score,risk_probability,risk_level,cluster_id,top_factors_json) values(?,?,?,?,?,?,?)',
            (sid, f'UCI exploratory transfer ({model})', result['expected_score'], result['risk_probability'], risk_lbl, result['cluster'], json.dumps(result['factors'])),
        )
        db().execute('update students set cluster_label=? where id=?', (result['profile'], sid))
        db().commit()
    return jsonify(result)


def student_fields(d):
    return (
        required(d, 'name'),
        required(d, 'program'),
        required(d, 'semester'),
        dateval(d, 'exam_date'),
        encrypt_value(str(d.get('email', '')).strip()[:200], SECRET),
        number(d, 'attendance_pct', 0, 100, 100),
        number(d, 'study_hours_per_week', 0, 168, 2),
        int(number(d, 'past_failures', 0, 3, 0)),
    )


@app.post('/api/students')
def add_student():
    mentor()
    v = student_fields(body())
    sid = db().execute(
        'insert into students(name,program,semester,exam_date,email,attendance_pct,study_hours_per_week,past_failures,is_demo) values(?,?,?,?,?,?,?,?,?)',
        (*v, g.user['is_demo']),
    ).lastrowid
    db().commit()
    return jsonify(id=sid), 201


@app.route('/api/students/<int:sid>', methods=['GET', 'PUT', 'DELETE'])
def student_detail(sid):
    s = student(sid)
    if request.method in ('GET', 'HEAD'):
        weak, rs = ranked(db(), sid, today=today())
        return jsonify(
            student=summarize(s, include_live_estimate=True),
            assessments=assessments(sid),
            weak=weak,
            resources=rs[:8],
            latest_prediction=_latest_prediction(sid),
        )
    mentor()
    if request.method == 'PUT':
        db().execute(
            'update students set name=?,program=?,semester=?,exam_date=?,email=?,attendance_pct=?,study_hours_per_week=?,past_failures=? where id=?',
            (*student_fields(body()), sid),
        )
    else:
        for table in ('assessments', 'study_tasks', 'predictions', 'email_logs'):
            db().execute('delete from ' + table + ' where student_id=?', (sid,))
        db().execute('delete from students where id=?', (sid,))
    db().commit()
    return jsonify(ok=True)


def assessment_fields(d):
    sid = int(number(d, 'student_id', 1, 100000000))
    student(sid)
    mx = number(d, 'max_score', .001, 100000)
    score = number(d, 'score', 0, mx)
    typ = d.get('assessment_type', 'Quiz')
    if typ not in ('Quiz', 'Assignment', 'Midterm', 'Practice'):
        raise ValueError('Unknown assessment type')
    return (
        sid,
        required(d, 'subject'),
        required(d, 'topic'),
        score,
        mx,
        number(d, 'study_minutes', 0, 1440, 0),
        dateval(d, 'assessment_date', today().isoformat()),
        typ,
    )


def _mentor_recipient():
    row = db().execute("select email from users where role='mentor' and is_demo=0 order by id limit 1").fetchone()
    return row['email'] if row and row['email'] else 'mentor@local-preview'


@app.post('/api/assessments')
def add_assessment():
    v = assessment_fields(body())
    before = summarize(student(v[0]))['score']
    ident = db().execute(
        'insert into assessments(student_id,subject,topic,score,max_score,study_minutes,assessment_date,assessment_type) values(?,?,?,?,?,?,?,?)',
        v,
    ).lastrowid
    s = student(v[0])
    all_rows = assessments(s['id'])
    after = summarize(s)['score']

    # Automatic Post-Test Re-evaluation (Slide 7): update prediction & cluster when >=2 marks exist in subject
    pred_score = None
    risk_level = None
    is_ml_risk = False
    try:
        est, _ = _estimate_student_subject(s, all_rows, subject_name=v[1])
        if est:
            pred_score = est['expected_score']
            is_ml_risk = bool(est['at_risk'])
            risk_level = 'Needs support' if is_ml_risk else 'On track'
            db().execute(
                'insert into predictions(student_id,model_name,predicted_score,risk_probability,risk_level,cluster_id,top_factors_json) values(?,?,?,?,?,?,?)',
                (s['id'], f'Post-test auto: {v[1]}', pred_score, est['risk_probability'], risk_level, est['cluster'], json.dumps(est['factors'])),
            )
            db().execute('update students set cluster_label=? where id=?', (est['profile'], s['id']))
    except Exception:
        pass

    weak, _ = ranked(db(), s['id'], today=today())
    weak_bullets = [f"{w['subject']} · {w['topic']}: {w['mastery']}% ({w['priority']} priority)" for w in weak[:3]]
    preview(
        db(), s['id'], s.get('email') or 'local-preview', 'post_test',
        f"New {v[1]} ({v[2]}) assessment recorded. Overall mean: {before} → {after}%.",
        context={'student_name': s['name'], 'predicted_score': pred_score, 'risk_level': risk_level, 'bullets': weak_bullets},
        secret=SECRET,
    )
    if (after is not None and after < 60) or is_ml_risk:
        preview(
            db(), s['id'], _mentor_recipient(), 'at_risk',
            f"{s['name']} has been flagged for early-warning mentor support (mean: {after}%).",
            context={'student_name': s['name'], 'predicted_score': pred_score, 'risk_level': risk_level or 'Needs support', 'bullets': weak_bullets},
            secret=SECRET,
        )
    db().commit()
    return jsonify(id=ident, predicted_score=pred_score, risk_level=risk_level), 201


@app.route('/api/assessments/<int:aid>', methods=['PUT', 'DELETE'])
def edit_assessment(aid):
    r = db().execute('select student_id from assessments where id=?', (aid,)).fetchone()
    if not r:
        raise NotFoundError('Unknown assessment')
    student(r[0])
    if request.method == 'PUT':
        db().execute(
            'update assessments set student_id=?,subject=?,topic=?,score=?,max_score=?,study_minutes=?,assessment_date=?,assessment_type=? where id=?',
            (*assessment_fields(body()), aid),
        )
    else:
        db().execute('delete from assessments where id=?', (aid,))
    db().commit()
    return jsonify(ok=True)


@app.delete('/api/demo-data')
def clear_demo():
    mentor()
    for s in roster():
        if s['is_demo']:
            for t in ('assessments', 'study_tasks', 'predictions', 'email_logs'):
                db().execute('delete from ' + t + ' where student_id=?', (s['id'],))
            db().execute('delete from students where id=?', (s['id'],))
    db().commit()
    return jsonify(ok=True)


@app.post('/api/predict')
def prediction():
    d = body()
    sub = d.get('subject', 'mat')
    if sub == 'custom' and (g.user['is_demo'] or g.user['role'] != 'mentor'):
        raise ForbiddenError('Custom model is available to verified local mentors')
    r = predict(sub, d, d.get('model', 'Random Forest'))
    if sub in ('mat', 'por'):
        lessons = json.loads((BASE / 'ml' / 'lessons.json').read_text())
        level = 0 if r['at_risk'] or r['inputs']['G2'] < 10 else 1 if r['inputs']['G2'] < 15 else 2
        r['lesson'] = dict(zip(['topic', 'explanation', 'question', 'answer', 'solution', 'retry', 'retry_answer'], lessons[sub][level]))
    return jsonify(r)


@app.get('/api/model-lab')
def model_lab():
    sub = request.args.get('subject', 'mat')
    if sub == 'custom' and (g.user['is_demo'] or g.user['role'] != 'mentor'):
        raise ForbiddenError('Custom model is available to verified local mentors')
    return jsonify(load(sub)['report'])


@app.get('/api/eda')
def eda_report():
    sub = request.args.get('subject', 'mat')
    if sub == 'custom' and (g.user['is_demo'] or g.user['role'] != 'mentor'):
        raise ForbiddenError('Custom EDA is available to verified local mentors')
    return jsonify(get_eda(sub))


@app.get('/api/recommend/<int:sid>')
def recommend_student(sid):
    s = student(sid)
    bundle = recommend_bundle(db(), sid, today())
    return jsonify(student_id=sid, student_name=s['name'], **bundle)


@app.post('/api/recommend')
def recommend_adhoc():
    d = body()
    if d.get('student_id') is not None:
        sid = int(number(d, 'student_id', 1, 100000000))
        return recommend_student(sid)
    rows = roster()
    if not rows:
        raise NotFoundError('No student available for recommendation')
    return recommend_student(rows[0]['id'])


@app.get('/api/resources')
def resources():
    return jsonify([dict(r) for r in db().execute('select * from learning_resources order by subject,topic')])


@app.route('/api/tasks/<int:sid>', methods=['GET', 'POST'])
def tasks(sid):
    student(sid)
    if PUBLIC_DEMO:
        plan = generate(db(), sid, today())
        return jsonify([
            dict(id=index, subject=t[1], topic=t[2], title=t[4], description=t[5], scheduled_date=t[6], duration_mins=t[7], priority=t[8], is_completed=False)
            for index, t in enumerate(plan, start=1)
        ])
    if request.method == 'POST':
        plan = generate(db(), sid, today())
        dates = [t[6] for t in plan]
        if dates:
            placeholders = ','.join('?' for _ in dates)
            db().execute(
                f'delete from study_tasks where student_id=? and is_completed=0 and scheduled_date in ({placeholders})',
                (sid, *dates),
            )
        for t in plan:
            db().execute(
                'insert or ignore into study_tasks(student_id,subject,topic,resource_id,title,description,scheduled_date,duration_mins,priority) values(?,?,?,?,?,?,?,?,?)',
                t,
            )
        db().commit()
    return jsonify([dict(r) for r in db().execute('select * from study_tasks where student_id=? order by scheduled_date', (sid,))])


@app.patch('/api/task/<int:tid>')
def complete(tid):
    r = db().execute('select student_id from study_tasks where id=?', (tid,)).fetchone()
    if not r:
        raise NotFoundError('Unknown task')
    student(r[0])
    v = body().get('completed')
    if type(v) is not bool:
        raise ValueError('Expected boolean')
    db().execute(
        'update study_tasks set is_completed=?,completed_at=? where id=?',
        (int(v), dt.datetime.now(dt.timezone.utc).isoformat() if v else None, tid),
    )
    db().commit()
    return jsonify(ok=True)


@app.get('/api/export.csv')
def export_csv():
    mentor()
    return Response(
        csv_report([summarize(s, include_live_estimate=True) for s in roster()]),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=cohort.csv'},
    )


@app.get('/api/report/<int:sid>.pdf')
def export_pdf(sid):
    s = summarize(student(sid), include_live_estimate=True)
    weak, _ = ranked(db(), sid, today=today())
    pred = _latest_prediction(sid) or ({'predicted_score': s['predicted_score'], 'risk_level': s['risk']} if s.get('predicted_score') is not None else None)
    return Response(
        pdf_report(s, weak, prediction=pred),
        mimetype='application/pdf',
        headers={'Content-Disposition': 'attachment; filename=student-report.pdf'},
    )


def _send_student_email(conn, s, kind, *, force=False):
    weak, _ = ranked(conn, s['id'], today=today())
    plan = generate(conn, s['id'], today())
    pred = conn.execute('select * from predictions where student_id=? order by id desc limit 1', (s['id'],)).fetchone()
    pred_score = round(float(pred['predicted_score']), 1) if pred and pred['predicted_score'] is not None else None
    risk_level = pred['risk_level'] if pred else None
    recipient = _mentor_recipient() if kind in ('at_risk', 'batch_summary') else (s.get('email') or 'local-preview')
    bullets = []
    if kind == 'weekly_digest':
        bullets = [f"Weak topic: {w['subject']} · {w['topic']} ({w['mastery']}%)" for w in weak[:3]] + [
            f"Day {i + 1} ({t[6]}): {t[4]} ({t[7]} min)" for i, t in enumerate(plan[:4])
        ]
        msg = f"Weekly learning digest for {s['name']}. Focus on priority topics and stay consistent with your 7-day plan."
    elif kind == 'reminder':
        pending = [dict(r) for r in conn.execute('select title,scheduled_date from study_tasks where student_id=? and is_completed=0 order by scheduled_date limit 5', (s['id'],))]
        bullets = [f"{t['scheduled_date']}: {t['title']}" for t in pending] or [f"Priority topic: {w['subject']} · {w['topic']}" for w in weak[:3]]
        msg = f"Upcoming exam date: {s.get('exam_date') or 'Not scheduled'}. Complete your scheduled study tasks to stay on track."
    elif kind == 'at_risk':
        bullets = [f"{w['subject']} · {w['topic']}: {w['mastery']}% ({w['recommended_action']})" for w in weak[:4]]
        msg = f"Early-warning alert: {s['name']} requires mentor follow-up."
    else:
        bullets = [f"{w['subject']} · {w['topic']}: {w['mastery']}%" for w in weak[:3]]
        msg = f"Review summary for {s['name']}. Exam date: {s.get('exam_date') or 'Not scheduled'}."
    return preview(
        conn, s['id'], recipient, kind, msg, force=force,
        context={'student_name': s['name'], 'predicted_score': pred_score, 'risk_level': risk_level, 'bullets': bullets},
        secret=SECRET,
    )


@app.route('/api/email/<int:sid>', methods=['POST'])
def email(sid):
    mentor()
    s = student(sid)
    d = body()
    kind = d.get('kind')
    if kind not in ('at_risk', 'weekly_digest', 'post_test', 'reminder', 'batch_summary'):
        raise ValueError('Invalid alert')
    status = _send_student_email(db(), s, kind, force=bool(d.get('force', False)))
    db().commit()
    return jsonify(status=status)


@app.post('/api/emails/run-scheduled')
def run_scheduled_emails():
    """Run automated weekly digest + upcoming exam reminder pass (respects 7-day cooldown)."""
    mentor()
    sent_counts = {'weekly_digest': 0, 'reminder': 0, 'skipped_cooldown': 0}
    today_date = today()
    for s in roster():
        st = _send_student_email(db(), s, 'weekly_digest')
        if st == 'skipped_cooldown':
            sent_counts['skipped_cooldown'] += 1
        else:
            sent_counts['weekly_digest'] += 1
        if s.get('exam_date'):
            try:
                days_left = (dt.date.fromisoformat(str(s['exam_date'])[:10]) - today_date).days
                if 0 <= days_left <= 21:
                    rst = _send_student_email(db(), s, 'reminder')
                    if rst == 'skipped_cooldown':
                        sent_counts['skipped_cooldown'] += 1
                    else:
                        sent_counts['reminder'] += 1
            except ValueError:
                pass
    db().commit()
    return jsonify(ok=True, results=sent_counts, smtp=smtp_status())


@app.get('/api/emails')
def emails():
    mentor()
    ids = [s['id'] for s in roster()]
    if not ids:
        return jsonify([])
    placeholders = ','.join('?' for _ in ids)
    rows = db().execute(
        f"select * from email_logs where student_id in ({placeholders}) or (student_id is null and email_type='batch_summary' and recipient_email=?) order by id desc limit 100",
        (*ids, g.user['email']),
    ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item['body_html'] = decrypt_value(item.get('body_html'), SECRET)
        out.append(item)
    return jsonify(out)


@app.post('/api/import')
def bulk():
    mentor()
    d = body()
    rows = d.get('rows')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError('Provide 1–1000 rows')
    vals = [student_fields(r) for r in rows]
    if not d.get('confirm'):
        return jsonify(valid=len(vals), preview=rows[:10])
    db().executemany(
        'insert into students(name,program,semester,exam_date,email,attendance_pct,study_hours_per_week,past_failures,is_demo) values(?,?,?,?,?,?,?,?,?)',
        [(*v, g.user['is_demo']) for v in vals],
    )
    db().commit()
    return jsonify(imported=len(vals))


JOB_LOCK = threading.Lock()
BATCH_LOCK = threading.Lock()


@app.post('/api/retrain')
def retrain():
    mentor()
    if g.user['is_demo']:
        raise ForbiddenError('Use a verified local mentor account for retraining')
    f = request.files.get('file')
    if not f:
        raise ValueError('CSV required')
    from ml.preprocessing import read_data_with_meta
    from ml.train import train
    path = BASE / 'ml' / 'data' / ('upload-' + uuid.uuid4().hex + '.csv')
    f.save(path)
    try:
        _, meta = read_data_with_meta(path)
    except Exception as e:
        path.unlink(missing_ok=True)
        raise ValueError(str(e))
    if not JOB_LOCK.acquire(False):
        path.unlink(missing_ok=True)
        raise ValueError('Training already running')
    jid = uuid.uuid4().hex
    db().execute('insert into batch_jobs(id,job_type,status,processed,total,owner) values(?,?,?,?,?,?)', (jid, 'train', 'running', 0, 100, g.user['id']))
    db().commit()

    def work():
        c = connect()
        try:
            train('custom', path, progress=lambda p: update_job(c, jid, 'running', p))
            update_job(c, jid, 'done', 100, f"Trained on {meta['clean_rows']} rows ({meta['source_schema']}).")
        except Exception as e:
            update_job(c, jid, 'failed', 0, str(e))
        finally:
            path.unlink(missing_ok=True)
            c.close()
            JOB_LOCK.release()

    threading.Thread(target=work, daemon=True).start()
    return jsonify(id=jid, mapping=meta), 202


@app.post('/api/batch')
def batch():
    mentor()
    if not BATCH_LOCK.acquire(False):
        raise ValueError('A batch prediction job is already running')
    ids = [s['id'] for s in roster()]
    mentor_email = g.user['email']
    jid = uuid.uuid4().hex
    db().execute('insert into batch_jobs(id,job_type,status,processed,total,owner) values(?,?,?,?,?,?)', (jid, 'batch', 'running', 0, len(ids), g.user['id']))
    db().commit()

    def work():
        c = connect()
        count = 0
        skipped = 0
        flagged = []
        try:
            for i, sid in enumerate(ids, 1):
                row = c.execute('select * from students where id=?', (sid,)).fetchone()
                if row:
                    s = dict(row)
                    rows = [dict(r) for r in c.execute('select * from assessments where student_id=? and max_score>0 order by assessment_date,id', (sid,))]
                    groups = {}
                    for r in rows:
                        groups.setdefault(r['subject'], []).append(r)
                    ran_any = False
                    for name, rs in groups.items():
                        if len(rs) < 2:
                            continue
                        vals = _campus_features(s, rs)
                        if not vals:
                            continue
                        result = predict('mat', vals)
                        score_100 = round(result['expected_score'] * 5.0, 1)
                        risk_lbl = 'Needs support' if result['at_risk'] else 'On track'
                        c.execute(
                            'insert into predictions(student_id,model_name,predicted_score,risk_probability,risk_level,cluster_id,top_factors_json) values(?,?,?,?,?,?,?)',
                            (sid, 'UCI exploratory transfer: ' + name, score_100, result['risk_probability'], risk_lbl, result['cluster'], json.dumps(result['factors'])),
                        )
                        c.execute('update students set cluster_label=? where id=?', (result['profile'], sid))
                        count += 1
                        ran_any = True
                        if result['at_risk']:
                            flagged.append(f"{s['name']} ({name}): predicted {score_100}% · {result['profile']}")
                    if not ran_any:
                        skipped += 1
                update_job(c, jid, 'running', i)
            summary_msg = f'{count} exploratory subject estimates saved; {skipped} learners skipped for insufficient inputs; {len(flagged)} flagged at risk.'
            preview(
                c, None, mentor_email, 'batch_summary', summary_msg, force=True,
                context={'bullets': flagged[:8] or ['No learners crossed the high-risk threshold in this batch.']},
                secret=SECRET,
            )
            c.commit()
            update_job(c, jid, 'done', len(ids), summary_msg)
        except Exception as e:
            update_job(c, jid, 'failed', 0, str(e))
        finally:
            c.close()
            BATCH_LOCK.release()

    threading.Thread(target=work, daemon=True).start()
    return jsonify(id=jid), 202


@app.get('/api/jobs/<jid>')
def job(jid):
    r = db().execute('select * from batch_jobs where id=? and owner=?', (jid, g.user['id'])).fetchone()
    if not r:
        raise NotFoundError('Job not found')
    return jsonify(dict(r))


@app.get('/api/openapi.json')
def openapi():
    paths = {}
    public = {'/api/demo', '/api/login', '/api/register', '/api/verify', '/api/health', '/api/openapi.json'}
    examples = {
        '/api/demo': {'role': 'mentor'},
        '/api/login': {'email': 'you@example.com', 'password': 'your-password'},
        '/api/register': {'name': 'Your name', 'email': 'you@example.com', 'password': 'your-password', 'role': 'student', 'program': 'B.Tech CSE', 'semester': '5'},
        '/api/verify': {'token': 'verification-token'},
        '/api/predict': {'subject': 'mat', 'model': 'Random Forest', 'G1': 8, 'G2': 7, 'studytime': 2, 'failures': 1, 'absences': 4, 'higher': 'yes', 'internet': 'yes'},
        '/api/recommend': {'student_id': 1},
        '/api/students': {'name': 'Example', 'program': 'CSE', 'semester': '7'},
        '/api/assessments': {'student_id': 1, 'subject': 'Python', 'topic': 'Loops', 'score': 7, 'max_score': 10},
        '/api/campus/{sid}': {'subject': 'Python', 'model': 'Random Forest', 'save': True},
    }
    for r in app.url_map.iter_rules():
        if not r.rule.startswith('/api/'):
            continue
        args = re.findall(r'<(?:int:)?([^>]+)>', r.rule)
        path = re.sub(r'<(?:int:)?([^>]+)>', r'{\1}', r.rule)
        item = paths.setdefault(path, {})
        for m in sorted(r.methods - {'HEAD', 'OPTIONS'}):
            op = {
                'responses': {
                    '200': {'description': 'Success'},
                    '400': {'description': 'Validation error'},
                    '401': {'description': 'Authentication required'},
                    '403': {'description': 'Forbidden'},
                    '404': {'description': 'Not found'},
                },
                'security': [] if path in public else [{'bearerAuth': []}],
                'parameters': [{'name': a, 'in': 'path', 'required': True, 'schema': {'type': 'string' if a == 'jid' else 'integer'}} for a in args],
            }
            if m in ('POST', 'PUT', 'PATCH'):
                if path == '/api/retrain':
                    op['requestBody'] = {'content': {'multipart/form-data': {'schema': {'type': 'object', 'properties': {'file': {'type': 'string', 'format': 'binary'}}}}}}
                else:
                    op['requestBody'] = {'content': {'application/json': {'schema': {'type': 'object'}, 'example': examples.get(path, {})}}}
            item[m.lower()] = op
    return jsonify(
        openapi='3.0.3',
        info={'title': 'StudyFlow Pro', 'version': '2.1'},
        paths=paths,
        components={'securitySchemes': {'bearerAuth': {'type': 'http', 'scheme': 'bearer', 'bearerFormat': 'JWT'}}},
    )


@app.get('/apidocs')
def docs():
    if PUBLIC_DEMO:
        return '', 404
    return send_from_directory(BASE, 'swagger.html')


def _start_email_scheduler():
    if PUBLIC_DEMO or os.getenv('ENABLE_EMAIL_SCHEDULER') != '1':
        return
    def loop():
        while True:
            time.sleep(86400)
            c = connect()
            try:
                rows = [_decrypt_student(r) for r in c.execute('select * from students where is_demo=0')]
                for s in rows:
                    _send_student_email(c, s, 'weekly_digest')
                c.commit()
            except Exception:
                pass
            finally:
                c.close()
    threading.Thread(target=loop, daemon=True).start()


if __name__ == '__main__':
    _start_email_scheduler()
    port = int(os.getenv('PORT', '8765'))
    setup = '' if PUBLIC_DEMO else ' | Local mentor setup code: ' + MENTOR_SETUP_CODE
    print(f'StudyFlow: http://127.0.0.1:{port}' + setup, flush=True)
    if os.getenv('AUTO_OPEN_BROWSER') == '1':
        import webbrowser
        threading.Timer(.8, lambda: webbrowser.open(f'http://127.0.0.1:{port}')).start()
    app.run(host='127.0.0.1', port=port, debug=False, use_reloader=False)
