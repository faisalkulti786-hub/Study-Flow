"""StudyFlow local learning dashboard. Run python app.py."""
import os,sqlite3,datetime as dt,secrets,math,csv,io,json,threading,uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo
from flask import Flask,g,request,jsonify,render_template,send_from_directory,Response
from werkzeug.security import generate_password_hash,check_password_hash
from services.auth_service import token,authenticate
from services.recommender import seed,ranked,generate
from services.email_service import preview
from services.export_service import csv_report,pdf_report
from ml.predict import predict,load
BASE=Path(__file__).resolve().parent
PUBLIC_DEMO = os.environ.get('STUDYFLOW_PUBLIC_DEMO') == '1'
app = Flask(__name__, static_folder=str(BASE/'static'), template_folder=str(BASE))
if PUBLIC_DEMO:
    demo_directory = TemporaryDirectory(prefix='studyflow-')
    database_path = str(Path(demo_directory.name) / 'demo.db')
else:
    database_path = os.getenv('STUDYFLOW_DB', str(BASE/'studyflow.db'))
app.config.update(MAX_CONTENT_LENGTH=5*1024*1024, DB=database_path)

PUBLIC_DEMO_ROLES = {'Bearer public-student': 'student', 'Bearer public-mentor': 'mentor'}
PUBLIC_DEMO_ENDPOINTS = {
    ('GET', 'health'), ('POST', 'demo'), ('GET', 'overview'),
    ('GET', 'student_detail'), ('GET', 'model_lab'), ('GET', 'resources'),
    ('GET', 'tasks'), ('GET', 'export_csv'), ('GET', 'export_pdf'),
    ('POST', 'prediction'), ('POST', 'campus'),
}
def private_key():
    p=Path(app.config['DB']+'.secret')
    if not p.exists():
        p.write_text(secrets.token_hex(32))
        try:p.chmod(0o600)
        except OSError:pass
    return p.read_text().strip()
SECRET = None if PUBLIC_DEMO else private_key()
def today():return dt.datetime.now(ZoneInfo('Asia/Kolkata')).date()
def connect(*, initializing=False):
    path = app.config['DB']
    if PUBLIC_DEMO and not initializing:
        connection = sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True, timeout=15)
    else:
        connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute('pragma foreign_keys=ON')
    return connection
def db():
    if 'db' not in g:g.db=connect()
    return g.db
@app.teardown_appcontext
def close(_):
    if 'db' in g:g.db.close()
def migrate():
    fresh=not Path(app.config['DB']).exists()
    c=connect(initializing=True)
    c.executescript("""
    create table if not exists students(id integer primary key,name text,program text,semester text,exam_date text,is_demo integer default 0);
    create table if not exists assessments(id integer primary key,student_id integer references students(id) on delete cascade,subject text,topic text,score real,max_score real,study_minutes real,assessment_date text);
    create table if not exists users(id integer primary key,email text unique, password_hash text,full_name text,role text,is_verified integer default 0,verification_token text,created_at text default current_timestamp,is_demo integer default 0);
    create table if not exists learning_resources(id integer primary key,subject text,topic text,title text,type text,difficulty text,duration_mins integer,url text, unique(subject,topic));
    create table if not exists study_tasks(id integer primary key,student_id integer references students(id) on delete cascade,subject text,topic text,resource_id integer references learning_resources(id),title text,description text,scheduled_date text,duration_mins integer,priority integer,is_completed integer default 0,completed_at text,unique(student_id,scheduled_date));
    create table if not exists predictions(id integer primary key,student_id integer references students(id) on delete cascade,model_name text,predicted_score real,risk_probability real,risk_level text,cluster_id integer,top_factors_json text,created_at text default current_timestamp);
    create table if not exists email_logs(id integer primary key,student_id integer references students(id) on delete cascade,recipient_email text,email_type text,subject text,body_html text,status text,sent_at text);
    create table if not exists batch_jobs(id text primary key,job_type text,status text,processed integer,total integer,summary_json text,created_at text default current_timestamp,owner integer);
    """)
    for table,fields in {'students':{'user_id':'integer','email':'text','attendance_pct':'real','study_hours_per_week':'real','past_failures':'integer','cluster_label':'text'},'assessments':{'assessment_type':"text default 'Quiz'"}}.items():
        existing={r[1] for r in c.execute('pragma table_info('+table+')')}
        for name,typ in fields.items():
            if name not in existing:c.execute(f'alter table {table} add column {name} {typ}')
    for role in ('mentor','student'):
        if c.execute('select 1 from users where email=?',(role+'@demo.local',)).fetchone():continue
        password_hash = '!' if PUBLIC_DEMO else generate_password_hash(secrets.token_hex(16), method='pbkdf2:sha256:600000')
        c.execute('insert or ignore into users(email,password_hash,full_name,role,is_verified,is_demo) values(?,?,?,?,1,1)',(role+'@demo.local',password_hash,role.title()+' Demo',role))
    if fresh:
        # Only create fictional demo profiles for a new database.
        sample_marks = [('Python','Loops',8),('DBMS','SQL Joins',9)]
        if PUBLIC_DEMO:
            sample_marks.append(('Python','Functions',9))
        for i,(name,program,semester,marks) in enumerate([
            ('Riya Sharma','B.Tech CSE','3',sample_marks),
            ('Aman Verma','B.Tech CSE','3',[('Data Structures','Arrays',5),('Python','Loops',6)]),
            ('Neha Gupta','B.Tech CSE','5',[('Java','OOP',8),('DBMS','Transactions',5)])]):
            ident=c.execute('insert into students(name,program,semester,exam_date,is_demo,attendance_pct,study_hours_per_week,past_failures) values(?,?,?,?,1,?,?,?)',(name,program,semester,(today()+dt.timedelta(days=30+i*7)).isoformat(),85,4,0)).lastrowid
            for j,(subject,topic,score) in enumerate(marks):
                c.execute('insert into assessments(student_id,subject,topic,score,max_score,study_minutes,assessment_date) values(?,?,?,?,?,?,?)',(ident,subject,topic,score,10,30,(today()-dt.timedelta(days=2-j)).isoformat()))
    student=c.execute("select id from users where email='student@demo.local'").fetchone()[0]
    c.execute('update students set user_id=? where id=(select min(id) from students where is_demo=1) and user_id is null',(student,))
    seed(c);c.commit();c.close()
migrate()
def body():
    d=request.get_json(silent=True)
    if not isinstance(d,dict):raise ValueError('Expected JSON object')
    return d
def required(d,k):
    v=d.get(k)
    if not isinstance(v,str) or not v.strip() or len(v)>200:raise ValueError(k+' required (max 200 characters)')
    return v.strip()
def number(d,k,lo,hi,default=None):
    v=d.get(k,default)
    if isinstance(v,bool):raise ValueError(k+' invalid')
    try:v=float(v)
    except (ValueError,TypeError):raise ValueError(k+' required')
    if not math.isfinite(v) or not lo<=v<=hi:raise ValueError(k+' outside range')
    return v
def dateval(d,k,default=None):
    v=d.get(k) or default
    return dt.date.fromisoformat(v).isoformat() if v else None
@app.errorhandler(ValueError)
def invalid(e):return jsonify(error=str(e)),400
@app.errorhandler(413)
def large(e):return jsonify(error='Upload too large'),413
@app.before_request
def protect():
    if PUBLIC_DEMO and request.path.startswith('/api/'):
        method = 'GET' if request.method == 'HEAD' else request.method
        if (method, request.endpoint) not in PUBLIC_DEMO_ENDPOINTS:
            return jsonify(error='This action is unavailable in the public demo.'),403
        if request.endpoint in ('health', 'demo'):
            return
        # These public selectors only grant access to seeded, read-only demo data.
        role = PUBLIC_DEMO_ROLES.get(request.headers.get('Authorization'))
        g.user = db().execute('select * from users where role=? and is_demo=1', (role,)).fetchone()
        if not g.user:
            return jsonify(error='Open a student or mentor demo first.'),401
        return
    if not request.path.startswith('/api/') or request.path in ('/api/login','/api/register','/api/demo','/api/verify','/api/health','/api/openapi.json'):return
    g.user=authenticate(SECRET,db())
    if not g.user or not g.user['is_verified']:return jsonify(error='Sign in with a verified account'),401
def mentor():
    if g.user['role']!='mentor':raise ValueError('Mentor role required')
def scope():
    if g.user['role']=='student':return 'user_id=?',(g.user['id'],)
    if g.user['is_demo']:return 'is_demo=1',()
    return '1=1',()
def roster():
    q,p=scope();return [dict(r) for r in db().execute('select * from students where '+q+' order by id',p)]
def student(sid):
    q,p=scope();r=db().execute('select * from students where id=? and '+q,(sid,*p)).fetchone()
    if not r:raise ValueError('Student not found or outside your account')
    return dict(r)
def assessments(sid):
    student(sid);return [dict(r) for r in db().execute('select * from assessments where student_id=? order by assessment_date,id',(sid,))]
def user_result(u):
    session_token = 'public-' + u['role'] if PUBLIC_DEMO else token(u, SECRET)
    return dict(token=session_token,user=dict(id=u['id'],name=u['full_name'],role=u['role'],demo=bool(u['is_demo'])))
@app.get('/')
def index():return render_template('index.html', public_demo=PUBLIC_DEMO)
@app.get('/api/health')
def health():return jsonify(status='ok',date=today().isoformat())
@app.post('/api/demo')
def demo():
    role=body().get('role')
    if role not in ('student','mentor'):raise ValueError('Choose a role')
    return jsonify(user_result(db().execute('select * from users where email=?',(role+'@demo.local',)).fetchone()))
@app.post('/api/register')
def register():
    d=body();email=required(d,'email').lower();name=required(d,'name');pw=required(d,'password');role=d.get('role','student')
    if '@' not in email or len(pw)<8 or role not in ('student','mentor'):raise ValueError('Valid email, role and 8+ character password required')
    if role=='mentor' and not secrets.compare_digest(str(d.get('setup_code','')),SECRET[:16]):raise ValueError('Mentor setup code is printed in the local terminal')
    vt=secrets.token_urlsafe(24)
    try:uid=db().execute('insert into users(email,password_hash,full_name,role,verification_token) values(?,?,?,?,?)',(email,generate_password_hash(pw,method='pbkdf2:sha256:600000'),name,role,vt)).lastrowid
    except sqlite3.IntegrityError:raise ValueError('Email already registered')
    if role=='student':db().execute("insert into students(user_id,name,email,program,semester,is_demo) values(?,?,?,'Undeclared','1',0)",(uid,name,email))
    preview(db(),None,email,'onboarding','Local verification code: '+vt)
    db().commit();return jsonify(message='Account created. Local preview verification code shown below; SMTP not configured.',verification_token=vt)
@app.post('/api/verify')
def verify():
    d=body();r=db().execute('update users set is_verified=1,verification_token=null where verification_token=?',(d.get('token'),))
    if not r.rowcount:raise ValueError('Invalid verification code')
    db().commit();return jsonify(ok=True)
@app.post('/api/login')
def login():
    d=body();u=db().execute('select * from users where email=?',(str(d.get('email','')).lower(),)).fetchone()
    if not u or not check_password_hash(u['password_hash'],str(d.get('password',''))) or not u['is_verified']:return jsonify(error='Invalid credentials or unverified account'),401
    return jsonify(user_result(u))
def summarize(s):
    rows=assessments(s['id']);groups={}
    for r in rows:
        if r['max_score']>0:groups.setdefault(r['subject'],[]).append(100*r['score']/r['max_score'])
    vals=[v for a in groups.values() for v in a];score=sum(vals)/len(vals) if vals else None
    return {**s,'assessment_count':len(rows),'score':round(score,1) if score is not None else None,'subject_scores':[dict(subject=k,score=round(sum(v)/len(v),1)) for k,v in groups.items()],'risk':'No marks' if score is None else 'Needs support' if score<60 else 'Building' if score<75 else 'On track'}
@app.get('/api/overview')
def overview():
    rows=[summarize(s) for s in roster()];scores=[s['score'] for s in rows if s['score'] is not None]
    return jsonify(students=rows,summary=dict(student_count=len(rows),assessment_count=sum(s['assessment_count'] for s in rows),average_score=round(sum(scores)/len(scores),1) if scores else None,at_risk_count=sum(s['risk']=='Needs support' for s in rows)),date=today().isoformat(),scope='Assessment summaries, not ML forecasts')
@app.post('/api/campus/<int:sid>')
def campus(sid):
    s=student(sid);rows=assessments(sid)
    if len(rows)<2:raise ValueError('Add at least two assessments to estimate')
    # Explicit exploratory transfer: use only recent grades from the SAME subject.
    name=body().get('subject')
    rows=[r for r in rows if r['subject']==name]
    if len(rows)<2:raise ValueError('Need two assessments in the selected subject')
    hours=s['study_hours_per_week']
    if hours is None or s['past_failures'] is None:raise ValueError('Set study hours and past failures in student profile')
    values=dict(G1=20*rows[-2]['score']/rows[-2]['max_score'],G2=20*rows[-1]['score']/rows[-1]['max_score'],studytime=1 if hours<2 else 2 if hours<5 else 3 if hours<=10 else 4,failures=s['past_failures'])
    result=predict('mat',values);result['expected_score']*=5;result['scope']='Exploratory UCI transfer; not validated for campus courses. Other features use UCI training defaults.'
    if not PUBLIC_DEMO and body().get('save') is True:
        db().execute('insert into predictions(student_id,model_name,predicted_score,risk_probability,risk_level,cluster_id,top_factors_json) values(?,?,?,?,?,?,?)',(sid,'UCI exploratory transfer',result['expected_score'],result['risk_probability'],'Needs support' if result['at_risk'] else 'On track',result['cluster'],json.dumps(result['factors'])));db().commit()
    return jsonify(result)
def student_fields(d):
    return (required(d,'name'),required(d,'program'),required(d,'semester'),dateval(d,'exam_date'),str(d.get('email',''))[:200],number(d,'attendance_pct',0,100,100),number(d,'study_hours_per_week',0,168,2),int(number(d,'past_failures',0,3,0)))
@app.post('/api/students')
def add_student():
    mentor();v=student_fields(body());sid=db().execute('insert into students(name,program,semester,exam_date,email,attendance_pct,study_hours_per_week,past_failures,is_demo) values(?,?,?,?,?,?,?,?,?)',(*v,g.user['is_demo'])).lastrowid
    db().commit();return jsonify(id=sid),201
@app.route('/api/students/<int:sid>',methods=['GET','PUT','DELETE'])
def student_detail(sid):
    s=student(sid)
    if request.method in ('GET', 'HEAD'):
        weak,rs=ranked(db(),sid);return jsonify(student=summarize(s),assessments=assessments(sid),weak=weak,resources=rs[:7])
    mentor()
    if request.method=='PUT':db().execute('update students set name=?,program=?,semester=?,exam_date=?,email=?,attendance_pct=?,study_hours_per_week=?,past_failures=? where id=?',(*student_fields(body()),sid))
    else:
        for table in ('assessments','study_tasks','predictions','email_logs'):db().execute('delete from '+table+' where student_id=?',(sid,))
        db().execute('delete from students where id=?',(sid,))
    db().commit();return jsonify(ok=True)
def assessment_fields(d):
    sid=int(number(d,'student_id',1,100000000));student(sid);mx=number(d,'max_score',.001,100000);score=number(d,'score',0,mx)
    typ=d.get('assessment_type','Quiz')
    if typ not in ('Quiz','Assignment','Midterm','Practice'):raise ValueError('Unknown assessment type')
    return sid,required(d,'subject'),required(d,'topic'),score,mx,number(d,'study_minutes',0,1440,0),dateval(d,'assessment_date',today().isoformat()),typ
@app.post('/api/assessments')
def add_assessment():
    v=assessment_fields(body());before=summarize(student(v[0]))['score'];ident=db().execute('insert into assessments(student_id,subject,topic,score,max_score,study_minutes,assessment_date,assessment_type) values(?,?,?,?,?,?,?,?)',v).lastrowid
    s=student(v[0]);after=summarize(s)['score'];preview(db(),s['id'],s.get('email') or 'local-preview','post_test',f'Assessment mean: {before} → {after}. Review priority topics.')
    if after is not None and after<60:preview(db(),s['id'],'mentor@local-preview','at_risk','Recent assessment mean below 60%. Review the learner with care.')
    db().commit();return jsonify(id=ident),201
@app.route('/api/assessments/<int:aid>',methods=['PUT','DELETE'])
def edit_assessment(aid):
    r=db().execute('select student_id from assessments where id=?',(aid,)).fetchone()
    if not r:raise ValueError('Unknown assessment')
    student(r[0])
    if request.method=='PUT':db().execute('update assessments set student_id=?,subject=?,topic=?,score=?,max_score=?,study_minutes=?,assessment_date=?,assessment_type=? where id=?',(*assessment_fields(body()),aid))
    else:db().execute('delete from assessments where id=?',(aid,))
    db().commit();return jsonify(ok=True)
@app.delete('/api/demo-data')
def clear_demo():
    mentor()
    for s in roster():
        if s['is_demo']:
            for t in ('assessments','study_tasks','predictions','email_logs'):db().execute('delete from '+t+' where student_id=?',(s['id'],))
            db().execute('delete from students where id=?',(s['id'],))
    db().commit();return jsonify(ok=True)
@app.post('/api/predict')
def prediction():
    d=body();sub=d.get('subject','mat')
    if sub=='custom' and (g.user['is_demo'] or g.user['role']!='mentor'):raise ValueError('Custom model is available to verified local mentors')
    r=predict(sub,d,d.get('model','Random Forest'))
    if sub in ('mat','por'):
        lessons=json.loads((BASE/'ml'/'lessons.json').read_text())
        level=0 if r['at_risk'] or r['inputs']['G2']<10 else 1 if r['inputs']['G2']<15 else 2
        r['lesson']=dict(zip(['topic','explanation','question','answer','solution','retry','retry_answer'],lessons[sub][level]))
    return jsonify(r)
@app.get('/api/model-lab')
def model_lab():
    sub=request.args.get('subject','mat')
    if sub=='custom' and (g.user['is_demo'] or g.user['role']!='mentor'):raise ValueError('Custom model is available to verified local mentors')
    return jsonify(load(sub)['report'])
@app.get('/api/resources')
def resources():return jsonify([dict(r) for r in db().execute('select * from learning_resources order by subject,topic')])
@app.route('/api/tasks/<int:sid>',methods=['GET','POST'])
def tasks(sid):
    student(sid)
    if PUBLIC_DEMO:
        return jsonify([
            dict(id=index, title=task[4], scheduled_date=task[6], is_completed=False)
            for index, task in enumerate(generate(db(), sid, today()), start=1)
        ])
    if request.method=='POST':
        for t in generate(db(),sid,today()):db().execute('insert or ignore into study_tasks(student_id,subject,topic,resource_id,title,description,scheduled_date,duration_mins,priority) values(?,?,?,?,?,?,?,?,?)',t)
        db().commit()
    return jsonify([dict(r) for r in db().execute('select * from study_tasks where student_id=? order by scheduled_date',(sid,))])
@app.patch('/api/task/<int:tid>')
def complete(tid):
    r=db().execute('select student_id from study_tasks where id=?',(tid,)).fetchone()
    if not r:raise ValueError('Unknown task')
    student(r[0]);v=body().get('completed')
    if type(v)!=bool:raise ValueError('Expected boolean')
    db().execute('update study_tasks set is_completed=?,completed_at=? where id=?',(int(v),dt.datetime.now(dt.timezone.utc).isoformat() if v else None,tid));db().commit();return jsonify(ok=True)
@app.get('/api/export.csv')
def export_csv():
    mentor();return Response(csv_report([summarize(s) for s in roster()]),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=cohort.csv'})
@app.get('/api/report/<int:sid>.pdf')
def export_pdf(sid):
    s=summarize(student(sid));weak,_=ranked(db(),sid);return Response(pdf_report(s,weak),mimetype='application/pdf',headers={'Content-Disposition':'attachment; filename=student-report.pdf'})
@app.route('/api/email/<int:sid>',methods=['POST'])
def email(sid):
    mentor();s=student(sid);kind=body().get('kind')
    if kind not in ('at_risk','weekly_digest','post_test','reminder','batch_summary'):raise ValueError('Invalid alert')
    weak,_=ranked(db(),sid);msg='Review: '+(', '.join(w['topic'] for w in weak[:3]) or 'No assessments recorded')+'. Exam: '+str(s['exam_date'] or 'Not scheduled')
    status=preview(db(),sid,s.get('email') or 'local-preview',kind,msg);db().commit();return jsonify(status=status)
@app.get('/api/emails')
def emails():
    mentor();ids=[s['id'] for s in roster()]
    return jsonify([dict(r) for r in db().execute('select * from email_logs order by id desc') if r['student_id'] in ids])
@app.post('/api/import')
def bulk():
    mentor();d=body();rows=d.get('rows')
    if not isinstance(rows,list) or not 1<=len(rows)<=1000:raise ValueError('Provide 1–1000 rows')
    vals=[student_fields(r) for r in rows]
    if not d.get('confirm'):return jsonify(valid=len(vals),preview=rows[:10])
    db().executemany('insert into students(name,program,semester,exam_date,email,attendance_pct,study_hours_per_week,past_failures,is_demo) values(?,?,?,?,?,?,?,?,?)',[(*v,g.user['is_demo']) for v in vals]);db().commit();return jsonify(imported=len(vals))
JOB_LOCK=threading.Lock()
@app.post('/api/retrain')
def retrain():
    mentor()
    if g.user['is_demo']:raise ValueError('Use a verified local mentor account for retraining')
    f=request.files.get('file')
    if not f:raise ValueError('CSV required')
    from ml.preprocessing import read_data
    from ml.train import train
    path=BASE/'ml'/'data'/('upload-'+uuid.uuid4().hex+'.csv');f.save(path)
    try:read_data(path)
    except Exception as e:path.unlink();raise ValueError(str(e))
    if not JOB_LOCK.acquire(False):path.unlink();raise ValueError('Training already running')
    jid=uuid.uuid4().hex;db().execute('insert into batch_jobs(id,job_type,status,processed,total,owner) values(?,?,?,?,?,?)',(jid,'train','running',0,100,g.user['id']));db().commit()
    def work():
        c=connect()
        def setjob(status,p,msg=''):
            c.execute('update batch_jobs set status=?,processed=?,summary_json=? where id=?',(status,p,json.dumps({'message':msg}),jid));c.commit()
        try:train('custom',path,progress=lambda p:setjob('running',p));setjob('done',100)
        except Exception as e:setjob('failed',0,str(e))
        finally:path.unlink(missing_ok=True);c.close();JOB_LOCK.release()
    threading.Thread(target=work,daemon=True).start();return jsonify(id=jid),202
@app.post('/api/batch')
def batch():
    mentor();ids=[s['id'] for s in roster()]
    jid=uuid.uuid4().hex
    db().execute('insert into batch_jobs(id,job_type,status,processed,total,owner) values(?,?,?,?,?,?)',(jid,'batch','running',0,len(ids),g.user['id']));db().commit()
    def work():
        from services.jobs import update
        c=connect();count=0;skipped=0
        try:
            for i,sid in enumerate(ids,1):
                s=c.execute('select * from students where id=?',(sid,)).fetchone()
                if s:
                    rows=c.execute('select * from assessments where student_id=? and max_score>0 order by assessment_date,id',(sid,)).fetchall()
                    groups={}
                    for r in rows:groups.setdefault(r['subject'],[]).append(r)
                    for name,rs in groups.items():
                        if len(rs)<2 or s['study_hours_per_week'] is None or s['past_failures'] is None:continue
                        h=s['study_hours_per_week']
                        v=dict(G1=20*rs[-2]['score']/rs[-2]['max_score'],G2=20*rs[-1]['score']/rs[-1]['max_score'],studytime=1 if h<2 else 2 if h<5 else 3 if h<=10 else 4,failures=s['past_failures'])
                        result=predict('mat',v)
                        c.execute('insert into predictions(student_id,model_name,predicted_score,risk_probability,risk_level,cluster_id,top_factors_json) values(?,?,?,?,?,?,?)',(sid,'UCI exploratory transfer: '+name,result['expected_score']*5,result['risk_probability'],'Needs support' if result['at_risk'] else 'On track',result['cluster'],json.dumps(result['factors'])));count+=1
                    if not any(len(rs)>=2 for rs in groups.values()) or s['study_hours_per_week'] is None or s['past_failures'] is None:skipped+=1
                update(c,jid,'running',i)
            update(c,jid,'done',len(ids),f'{count} exploratory subject estimates saved; {skipped} learners skipped for insufficient inputs.')
        except Exception as e:update(c,jid,'failed',0,str(e))
        finally:c.close()
    threading.Thread(target=work,daemon=True).start();return jsonify(id=jid),202
@app.get('/api/jobs/<jid>')
def job(jid):
    r=db().execute('select * from batch_jobs where id=? and owner=?',(jid,g.user['id'])).fetchone()
    if not r:raise ValueError('Job not found')
    return jsonify(dict(r))
@app.get('/api/openapi.json')
def openapi():
    import re
    paths={}
    public={'/api/demo','/api/login','/api/register','/api/verify','/api/health','/api/openapi.json'}
    examples={'/api/demo':{'role':'mentor'},'/api/login':{'email':'you@example.com','password':'your-password'},'/api/register':{'name':'Your name','email':'you@example.com','password':'your-password','role':'student'},'/api/verify':{'token':'verification-token'},'/api/predict':{'subject':'mat','model':'Random Forest','G1':8,'G2':7,'studytime':2,'failures':1,'absences':4,'higher':'yes','internet':'yes'},'/api/students':{'name':'Example','program':'CSE','semester':'7'},'/api/assessments':{'student_id':1,'subject':'Python','topic':'Loops','score':7,'max_score':10}}
    for r in app.url_map.iter_rules():
        if not r.rule.startswith('/api/'):continue
        args=re.findall(r'<(?:int:)?([^>]+)>',r.rule);path=re.sub(r'<(?:int:)?([^>]+)>',r'{\1}',r.rule);item=paths.setdefault(path,{})
        for m in sorted(r.methods-{'HEAD','OPTIONS'}):
            op={'responses':{'200':{'description':'Success'},'400':{'description':'Validation error'},'401':{'description':'Authentication required'}},'security':[] if path in public else [{'bearerAuth':[]}],'parameters':[{'name':a,'in':'path','required':True,'schema':{'type':'string' if a=='jid' else 'integer'}} for a in args]}
            if m in ('POST','PUT','PATCH'):
                if path=='/api/retrain':op['requestBody']={'content':{'multipart/form-data':{'schema':{'type':'object','properties':{'file':{'type':'string','format':'binary'}}}}}}
                else:op['requestBody']={'content':{'application/json':{'schema':{'type':'object'},'example':examples.get(path,{})}}}
            item[m.lower()]=op
    return jsonify(openapi='3.0.3',info={'title':'StudyFlow','version':'2.0'},paths=paths,components={'securitySchemes':{'bearerAuth':{'type':'http','scheme':'bearer','bearerFormat':'JWT'}}})
@app.get('/apidocs')
def docs():
    if PUBLIC_DEMO:
        return '',404
    return send_from_directory(BASE,'swagger.html')
if __name__=='__main__':
    setup = '' if PUBLIC_DEMO else ' | Local mentor setup code: ' + SECRET[:16]
    print('StudyFlow: http://127.0.0.1:8765' + setup,flush=True)
    if os.getenv('AUTO_OPEN_BROWSER')=='1':
        import webbrowser;threading.Timer(.8,lambda:webbrowser.open('http://127.0.0.1:8765')).start()
    app.run(host='127.0.0.1',port=int(os.getenv('PORT','8765')),debug=False,use_reloader=False)
