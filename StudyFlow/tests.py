"""Regression & blueprint feature tests on a disposable database."""
import io
import os
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

with tempfile.TemporaryDirectory() as td:
    p = Path(td) / 'test.db'
    source = Path(__file__).with_name('studyflow.db')
    if source.exists():
        shutil.copy2(source, p)
    os.environ['STUDYFLOW_DB'] = str(p)
    from app import MENTOR_SETUP_CODE, SECRET, app
    from ml.predict import load

    assert MENTOR_SETUP_CODE != SECRET[:16], 'Mentor setup code must not leak JWT secret prefix'
    c = app.test_client()
    assert c.get('/').status_code == 200
    assert c.get('/apidocs').status_code == 200
    assert c.get('/api/overview').status_code == 401
    assert c.get('/api/openapi.json').status_code == 200
    health = c.get('/api/health').json
    assert health['status'] == 'ok' and health['encryption'] == 'enc:v1'

    def call(path, method='GET', data=None, code=200, headers=None, **kw):
        r = c.open(path, method=method, json=data, headers=headers or H, **kw)
        assert r.status_code == code, (path, r.status_code, r.data[:500])
        return r

    H = {}
    mentor = call('/api/demo', 'POST', {'role': 'mentor'}).json
    H = {'Authorization': 'Bearer ' + mentor['token']}
    ov = call('/api/overview').json
    assert all(x['is_demo'] for x in ov['students'])
    assert 'cluster_summary' in ov and 'smtp' in ov

    studenttoken = call('/api/demo', 'POST', {'role': 'student'}).json['token']
    ST = {'Authorization': 'Bearer ' + studenttoken}
    assert len(call('/api/overview', headers=ST).json['students']) <= 1
    call('/api/students', 'POST', {'name': 'x', 'program': 'CS', 'semester': '1'}, 403, headers=ST)

    for sub, n in [('mat', 79), ('por', 130)]:
        for model in ('Random Forest', 'Decision Tree', 'XGBoost'):
            r = call('/api/predict', 'POST', {
                'subject': sub, 'model': model, 'G1': 8, 'G2': 7,
                'studytime': 2, 'failures': 1, 'absences': 4, 'higher': 'yes', 'internet': 'yes',
            }).json
            assert 0 <= r['expected_score'] <= 20 and 0 <= r['risk_probability'] <= 1 and len(r['factors']) == 7
            assert len(load(sub)['report']['models'][model]['points']) == n
        call('/api/model-lab?subject=' + sub)
        eda = call('/api/eda?subject=' + sub).json
        assert eda['rows'] > 0 and len(eda['feature_selection']) >= 7
    print('Model predictions, EDA, and held-out metrics verified')

    call('/api/predict', 'POST', {'G1': 21}, 400)
    sid = call('/api/students', 'POST', {
        'name': 'Integration test', 'program': 'CSE', 'semester': '7',
        'email': 'secret.learner@example.com', 'attendance_pct': 82, 'study_hours_per_week': 4,
    }, 201).json['id']
    # Verify PII encryption at rest in SQLite
    raw_email = sqlite3.connect(p).execute('select email from students where id=?', (sid,)).fetchone()[0]
    assert raw_email.startswith('enc:v1:'), raw_email
    assert call('/api/students/' + str(sid)).json['student']['email'] == 'secret.learner@example.com'

    call('/api/students/' + str(sid), 'PUT', {'name': 'Updated test', 'program': 'CSE', 'semester': '7', 'study_hours_per_week': 4, 'attendance_pct': 82})
    a = {'student_id': sid, 'subject': 'Python', 'topic': 'Loops', 'score': 5, 'max_score': 10}
    aid = call('/api/assessments', 'POST', a, 201).json['id']
    call('/api/assessments', 'POST', {**a, 'score': 11}, 400)
    call('/api/assessments', 'POST', {**a, 'student_id': 999999}, 404)
    call('/api/assessments', 'POST', {**a, 'assessment_date': 'invalid'}, 400)
    call('/api/assessments/' + str(aid), 'PUT', {**a, 'score': 6})
    aid2_resp = call('/api/assessments', 'POST', {**a, 'score': 7}, 201).json
    aid2 = aid2_resp['id']
    assert aid2_resp['predicted_score'] is not None  # Post-test auto re-evaluation

    call('/api/campus/' + str(sid), 'POST', {'subject': 'Python', 'model': 'XGBoost', 'save': True})
    rec = call('/api/recommend/' + str(sid)).json
    assert rec['weak_subjects'] and rec['resources'] and 'match_reason' in rec['resources'][0]
    assert call('/api/recommend', 'POST', {'student_id': sid}).json['student_id'] == sid

    task = call('/api/tasks/' + str(sid), 'POST', {}).json
    assert len(task) == 7
    call('/api/task/' + str(task[0]['id']), 'PATCH', {'completed': True})
    assert call('/api/tasks/' + str(sid)).json[0]['is_completed'] == 1
    # Regenerate refreshes uncompleted tasks while preserving completed task
    refreshed = call('/api/tasks/' + str(sid), 'POST', {}).json
    assert len(refreshed) == 7 and refreshed[0]['is_completed'] == 1

    assert len(call('/api/resources').json) == 40
    assert call('/api/report/' + str(sid) + '.pdf').data.startswith(b'%PDF')
    assert b'Updated test' in call('/api/export.csv').data
    assert call('/api/email/' + str(sid), 'POST', {'kind': 'weekly_digest'}).json['status'] == 'preview'
    assert call('/api/email/' + str(sid), 'POST', {'kind': 'weekly_digest'}).json['status'] == 'skipped_cooldown'
    assert call('/api/email/' + str(sid), 'POST', {'kind': 'weekly_digest', 'force': True}).json['status'] == 'preview'
    assert call('/api/emails/run-scheduled', 'POST', {}).json['ok'] is True
    logs = call('/api/emails').json
    assert len(logs) >= 1 and '<article' in logs[0]['body_html']

    rows = [{'name': 'CSV learner', 'program': 'CSE', 'semester': '7'}]
    assert call('/api/import', 'POST', {'rows': rows}).json['valid'] == 1
    assert call('/api/import', 'POST', {'rows': rows, 'confirm': True}).json['imported'] == 1

    j = call('/api/batch', 'POST', {}, 202).json['id']
    for _ in range(40):
        t = call('/api/jobs/' + j).json
        if t['status'] != 'running':
            break
        time.sleep(.1)
    assert t['status'] == 'done', t
    # Confirm batch summary email was logged
    assert any(l['email_type'] == 'batch_summary' for l in call('/api/emails').json)

    call('/api/assessments/' + str(aid2), 'DELETE')
    call('/api/students/' + str(sid), 'DELETE')
    print('CRUD, encryption, recommendations, tasks, exports, CSV, email loop passed')

    d = {
        'email': 'owner@test.local', 'name': 'Owner', 'password': 'test-pass-123',
        'role': 'mentor', 'setup_code': MENTOR_SETUP_CODE,
    }
    vt = call('/api/register', 'POST', d).json['verification_token']
    assert c.get('/api/verify?token=' + vt).status_code == 200
    H = {'Authorization': 'Bearer ' + call('/api/login', 'POST', d).json['token']}
    assert call('/api/overview').status_code == 200

    # Student registration with academic profile fields
    sd = {
        'email': 'learner@test.local', 'name': 'Ada', 'password': 'test-pass-123',
        'role': 'student', 'program': 'AI & ML', 'semester': '6',
        'attendance_pct': 88, 'study_hours_per_week': 7, 'past_failures': 0,
    }
    svt = call('/api/register', 'POST', sd).json['verification_token']
    call('/api/verify', 'POST', {'token': svt})

    if source.exists():
        before = sqlite3.connect(source).execute('select id,name from students where is_demo=0').fetchall()
        after = [(s['id'], s['name']) for s in call('/api/overview').json['students'] if not s['is_demo']]
        assert all(row in after for row in before)
    assert call('/api/openapi.json').json['openapi'] == '3.0.3'

    # Test Kaggle Education CSV auto-mapping + retraining job
    kaggle_lines = ['gender,test preparation course,math score,reading score,writing score']
    for i in range(100):
        score = 35 + (i % 60)
        prep = 'completed' if i % 2 == 0 else 'none'
        kaggle_lines.append(f'female,{prep},{score},{max(0, score - 2)},{min(100, score + 1)}')
    kaggle_bytes = '\n'.join(kaggle_lines).encode('utf-8')
    r = c.post('/api/retrain', data={'file': (io.BytesIO(kaggle_bytes), 'kaggle_exams.csv')}, headers=H)
    assert r.status_code == 202, r.data
    assert 'Kaggle' in r.json['mapping']['source_schema']
    jid = r.json['id']
    for _ in range(120):
        j = call('/api/jobs/' + jid).json
        if j['status'] != 'running':
            break
        time.sleep(.5)
    assert j['status'] == 'done', j
    assert call('/api/model-lab?subject=custom').json['rows'] == 100
    assert call('/api/eda?subject=custom').json['rows'] == 100
    print('Registration, GET verify, Kaggle CSV auto-mapping & retraining job passed')
