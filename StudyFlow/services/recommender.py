from datetime import date,timedelta
CATALOG={
'Data Structures':['Arrays','Trees','Graphs','Sorting','Hash tables'],
'DBMS':['SQL Joins','Normalization','Transactions','Indexes','SQL basics'],
'Python':['Loops','Functions','Lists','Dictionaries','Exceptions'],
'Java':['OOP','Collections','Inheritance','Interfaces','Exceptions'],
'OS':['Processes','Threads','Scheduling','Memory','Deadlocks'],
'Networks':['HTTP','TCP','IP','DNS','Routing'],
'Web':['HTML','CSS','JavaScript','Accessibility','REST'],
'Mathematics':['Fractions','Linear equations','Quadratics','Probability','Statistics']}
SOURCES={'Data Structures':'https://visualgo.net/en','DBMS':'https://www.postgresql.org/docs/current/tutorial.html','Python':'https://docs.python.org/3/tutorial/','Java':'https://dev.java/learn/','OS':'https://pages.cs.wisc.edu/~remzi/OSTEP/','Networks':'https://www.cloudflare.com/learning/network-layer/','Web':'https://developer.mozilla.org/en-US/docs/Learn_web_development','Mathematics':'https://www.khanacademy.org/math'}
def seed(db):
    for subject,topics in CATALOG.items():
        for topic in topics:
            db.execute('insert or ignore into learning_resources(subject,topic,title,type,difficulty,duration_mins,url) values(?,?,?,?,?,?,?)',(subject,topic,topic+' · study reference','Article','Beginner',25,SOURCES[subject]))
def ranked(db,student):
    rows=db.execute('select subject,topic,avg(100.0*score/max_score) as mastery from assessments where student_id=? and max_score>0 group by subject,topic order by mastery',(student,)).fetchall()
    resources=[dict(r) for r in db.execute('select * from learning_resources')]
    weak=[dict(r) for r in rows]
    def rank(r):return max((100-w['mastery']+(25 if r['topic'].lower()==w['topic'].lower() else 0) for w in weak if r['subject'].lower()==w['subject'].lower()),default=-1)
    return weak,sorted(resources,key=rank,reverse=True)
def generate(db,student,today):
    weak,resources=ranked(db,student)
    if not weak:return []
    matching=[r for r in resources if any(r['subject'].lower()==w['subject'].lower() for w in weak)]
    tasks=[]
    for i,action in enumerate(['Read the reference and write three key ideas','Solve two practice questions','Review mistakes and explain the concept','Try an example without notes','Take a short quiz','Revise missed questions','Retest and record your new score']):
        w=weak[i%len(weak)];r=next((r for r in matching if r['subject'].lower()==w['subject'].lower() and r['topic'].lower()==w['topic'].lower()),next((r for r in matching if r['subject'].lower()==w['subject'].lower()),None))
        tasks.append((student,w['subject'],w['topic'],r['id'] if r else None,action+' · '+w['topic'],action,(today+timedelta(days=i)).isoformat(),25,1 if w['mastery']<60 else 2))
    return tasks
