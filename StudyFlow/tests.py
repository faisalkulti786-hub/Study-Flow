"""Regression checks on a disposable database copied from the migrated project."""
import os,shutil,tempfile,io,time,sqlite3
from pathlib import Path
with tempfile.TemporaryDirectory() as td:
    p=Path(td)/'test.db';source=Path(__file__).with_name('studyflow.db');
    if source.exists():shutil.copy2(source,p)
    os.environ['STUDYFLOW_DB']=str(p)
    from app import app,SECRET
    from ml.predict import load,predict
    c=app.test_client()
    assert c.get('/').status_code==200
    assert c.get('/apidocs').status_code==200
    assert c.get('/api/overview').status_code==401
    assert c.get('/api/openapi.json').status_code==200
    def call(path,method='GET',data=None,code=200,headers=None,**kw):
        r=c.open(path,method=method,json=data,headers=headers or H,**kw)
        assert r.status_code==code,(path,r.status_code,r.data[:500])
        return r
    H={}
    mentor=call('/api/demo','POST',{'role':'mentor'}).json
    H={'Authorization':'Bearer '+mentor['token']}
    assert all(x['is_demo'] for x in call('/api/overview').json['students'])
    studenttoken=call('/api/demo','POST',{'role':'student'}).json['token']
    ST={'Authorization':'Bearer '+studenttoken}
    assert len(call('/api/overview',headers=ST).json['students'])<=1
    call('/api/students','POST',{'name':'x','program':'CS','semester':'1'},400,headers=ST)
    for sub,n in [('mat',79),('por',130)]:
        for model in ('Random Forest','Decision Tree','XGBoost'):
            r=call('/api/predict','POST',{'subject':sub,'model':model,'G1':8,'G2':7,'studytime':2,'failures':1,'absences':4,'higher':'yes','internet':'yes'}).json
            assert 0<=r['expected_score']<=20 and 0<=r['risk_probability']<=1 and len(r['factors'])==7
            assert len(load(sub)['report']['models'][model]['points'])==n
        call('/api/model-lab?subject='+sub)
    print('Model predictions and held-out metrics verified')
    call('/api/predict','POST',{'G1':21},400)
    sid=call('/api/students','POST',{'name':'Integration test','program':'CSE','semester':'7','study_hours_per_week':4},201).json['id']
    call('/api/students/'+str(sid),'PUT',{'name':'Updated test','program':'CSE','semester':'7','study_hours_per_week':4})
    a={'student_id':sid,'subject':'Python','topic':'Loops','score':5,'max_score':10}
    aid=call('/api/assessments','POST',a,201).json['id']
    call('/api/assessments','POST',{**a,'score':11},400)
    call('/api/assessments','POST',{**a,'student_id':999999},400)
    call('/api/assessments','POST',{**a,'assessment_date':'invalid'},400)
    call('/api/assessments/'+str(aid),'PUT',{**a,'score':6})
    aid2=call('/api/assessments','POST',{**a,'score':7},201).json['id']
    call('/api/campus/'+str(sid),'POST',{'subject':'Python'})
    task=call('/api/tasks/'+str(sid),'POST',{}).json
    assert len(task)==7
    call('/api/task/'+str(task[0]['id']),'PATCH',{'completed':True})
    assert call('/api/tasks/'+str(sid)).json[0]['is_completed']==1
    assert len(call('/api/resources').json)==40
    assert call('/api/report/'+str(sid)+'.pdf').data.startswith(b'%PDF')
    assert b'Updated test' in call('/api/export.csv').data
    assert call('/api/email/'+str(sid),'POST',{'kind':'weekly_digest'}).json['status']=='preview'
    assert call('/api/email/'+str(sid),'POST',{'kind':'weekly_digest'}).json['status']=='skipped_cooldown'
    call('/api/emails')
    rows=[{'name':'CSV learner','program':'CSE','semester':'7'}]
    assert call('/api/import','POST',{'rows':rows}).json['valid']==1
    assert call('/api/import','POST',{'rows':rows,'confirm':True}).json['imported']==1
    j=call('/api/batch','POST',{},202).json['id']
    for _ in range(40):
        t=call('/api/jobs/'+j).json
        if t['status']!='running':break
        time.sleep(.1)
    assert t['status']=='done',t
    call('/api/assessments/'+str(aid2),'DELETE')
    call('/api/students/'+str(sid),'DELETE')
    print('CRUD, tasks, validation, exports, CSV, email cooldown passed')
    d={'email':'owner@test.local','name':'Owner','password':'test-pass-123','role':'mentor','setup_code':SECRET[:16]}
    vt=call('/api/register','POST',d).json['verification_token']
    call('/api/verify','POST',{'token':vt})
    H={'Authorization':'Bearer '+call('/api/login','POST',d).json['token']}
    assert call('/api/overview').status_code==200
    if source.exists():
        before=sqlite3.connect(source).execute('select id,name from students where is_demo=0').fetchall()
        after=[(s['id'],s['name']) for s in call('/api/overview').json['students'] if not s['is_demo']]
        assert all(row in after for row in before)
    assert call('/api/openapi.json').json['openapi']=='3.0.3'
    # Actual retraining job in isolated custom artifacts (no change to UCI models).
    with open(Path(__file__).parent/'ml/data/student-mat.csv','rb') as f:
        r=c.post('/api/retrain',data={'file':(io.BytesIO(f.read()),'training.csv')},headers=H)
    assert r.status_code==202,r.data
    jid=r.json['id']
    for _ in range(120):
        j=call('/api/jobs/'+jid).json
        if j['status']!='running':break
        time.sleep(.5)
    assert j['status']=='done',j
    assert call('/api/model-lab?subject=custom').json['rows']==395
    print('Registration, verification, owner record migration, live retraining job passed')
