"""Weak-subject detection, explainable resource ranking, and 7-day study plan generator."""
from datetime import date, timedelta

CATALOG = {
    'Data Structures': [
        ('Arrays', 'Interactive Lab', 'Beginner', 25),
        ('Trees', 'Interactive Lab', 'Intermediate', 35),
        ('Graphs', 'Interactive Lab', 'Advanced', 40),
        ('Sorting', 'Practice Guide', 'Beginner', 30),
        ('Hash tables', 'Article', 'Intermediate', 30),
    ],
    'DBMS': [
        ('SQL Joins', 'Practice Guide', 'Beginner', 30),
        ('Normalization', 'Article', 'Intermediate', 35),
        ('Transactions', 'Article', 'Advanced', 40),
        ('Indexes', 'Article', 'Intermediate', 30),
        ('SQL basics', 'Practice Guide', 'Beginner', 25),
    ],
    'Python': [
        ('Loops', 'Practice Guide', 'Beginner', 25),
        ('Functions', 'Article', 'Beginner', 25),
        ('Lists', 'Practice Guide', 'Beginner', 25),
        ('Dictionaries', 'Practice Guide', 'Intermediate', 30),
        ('Exceptions', 'Article', 'Intermediate', 30),
    ],
    'Java': [
        ('OOP', 'Article', 'Beginner', 30),
        ('Collections', 'Practice Guide', 'Intermediate', 35),
        ('Inheritance', 'Article', 'Beginner', 30),
        ('Interfaces', 'Article', 'Intermediate', 30),
        ('Exceptions', 'Practice Guide', 'Intermediate', 30),
    ],
    'OS': [
        ('Processes', 'Article', 'Beginner', 30),
        ('Threads', 'Article', 'Intermediate', 35),
        ('Scheduling', 'Practice Guide', 'Intermediate', 35),
        ('Memory', 'Article', 'Advanced', 40),
        ('Deadlocks', 'Article', 'Advanced', 40),
    ],
    'Networks': [
        ('HTTP', 'Article', 'Beginner', 25),
        ('TCP', 'Article', 'Intermediate', 35),
        ('IP', 'Article', 'Beginner', 30),
        ('DNS', 'Article', 'Beginner', 25),
        ('Routing', 'Article', 'Advanced', 40),
    ],
    'Web': [
        ('HTML', 'Practice Guide', 'Beginner', 25),
        ('CSS', 'Practice Guide', 'Beginner', 25),
        ('JavaScript', 'Interactive Lab', 'Intermediate', 35),
        ('Accessibility', 'Article', 'Intermediate', 30),
        ('REST', 'Article', 'Intermediate', 30),
    ],
    'Mathematics': [
        ('Fractions', 'Practice Guide', 'Beginner', 25),
        ('Linear equations', 'Practice Guide', 'Beginner', 30),
        ('Quadratics', 'Practice Guide', 'Intermediate', 35),
        ('Probability', 'Article', 'Intermediate', 35),
        ('Statistics', 'Article', 'Intermediate', 35),
    ],
}

SOURCES = {
    'Data Structures': 'https://visualgo.net/en',
    'DBMS': 'https://www.postgresql.org/docs/current/tutorial.html',
    'Python': 'https://docs.python.org/3/tutorial/',
    'Java': 'https://dev.java/learn/',
    'OS': 'https://pages.cs.wisc.edu/~remzi/OSTEP/',
    'Networks': 'https://www.cloudflare.com/learning/network-layer/',
    'Web': 'https://developer.mozilla.org/en-US/docs/Learn_web_development',
    'Mathematics': 'https://www.khanacademy.org/math',
}

DAY_THEMES = [
    ('Foundation Reset', 'Read the reference and write three key ideas'),
    ('Active Practice', 'Solve two worked examples and practice questions'),
    ('Deep Dive Lab', 'Review mistakes and explain the concept aloud'),
    ('Spaced Recall', 'Try a problem without notes and check gaps'),
    ('Speed & Accuracy', 'Complete a short timed practice quiz'),
    ('Error Clinic', 'Revise missed questions and edge cases'),
    ('Mock Assessment', 'Retest yourself and record your new score'),
]


def seed(db):
    for subject, items in CATALOG.items():
        for topic, rtype, difficulty, duration in items:
            db.execute(
                'insert or ignore into learning_resources(subject,topic,title,type,difficulty,duration_mins,url) values(?,?,?,?,?,?,?)',
                (subject, topic, f'{topic} · study reference', rtype, difficulty, duration, SOURCES[subject]),
            )


def _action_for_score(topic: str, score: float) -> str:
    if score < 50:
        return f'Rebuild core foundations in {topic} with guided walkthroughs and 5 solved examples.'
    if score < 68:
        return f'Review key patterns in {topic}, note common pitfalls, and complete a 10-question drill.'
    if score < 75:
        return f'Run a timed revision sprint on {topic} and retake a mini-quiz to push mastery above 80%.'
    return f'Maintain mastery in {topic} with a short spaced-recall check.'


def detect_weak_areas(assessments, exam_date=None, today=None):
    """Analyze topic & subject mastery, score trend, and exam-date urgency."""
    if not assessments:
        return []
    ref_day = today or date.today()
    days_to_exam = 30
    if exam_date:
        try:
            d = date.fromisoformat(str(exam_date)[:10])
            days_to_exam = max(1, (d - ref_day).days)
        except ValueError:
            days_to_exam = 30

    topic_map = {}
    for a in assessments:
        mx = float(a.get('max_score') or 0)
        if mx <= 0:
            continue
        sc = float(a.get('score') or 0)
        pct = 100.0 * sc / mx
        topic_map.setdefault((a['subject'], a['topic']), []).append({
            'pct': pct,
            'date': str(a.get('assessment_date') or ''),
        })

    areas = []
    exam_boost = 1.25 if days_to_exam <= 14 else 1.1 if days_to_exam <= 30 else 1.0
    for (subject, topic), rows in topic_map.items():
        rows_sorted = sorted(rows, key=lambda r: r['date'])
        avg_pct = sum(r['pct'] for r in rows_sorted) / len(rows_sorted)
        latest_pct = rows_sorted[-1]['pct']
        trend = (rows_sorted[-1]['pct'] - rows_sorted[0]['pct']) if len(rows_sorted) > 1 else 0.0
        blended = 0.65 * latest_pct + 0.35 * avg_pct
        gap = max(0.0, 80.0 - blended)
        urgency = round(gap * exam_boost + max(0.0, -trend) * 0.3, 1)
        is_weak = latest_pct < 75.0 or avg_pct < 72.0
        priority = 'high' if latest_pct < 55.0 else 'medium' if latest_pct < 68.0 else 'low'
        areas.append({
            'subject': subject,
            'topic': topic,
            'mastery': round(avg_pct, 1),
            'latest_score': round(latest_pct, 1),
            'trend': round(trend, 1),
            'attempts': len(rows_sorted),
            'is_weak': is_weak,
            'priority': priority,
            'urgency': urgency,
            'days_to_exam': days_to_exam,
            'recommended_action': _action_for_score(topic, latest_pct),
            'duration_mins': 45 if priority == 'high' else 35 if priority == 'medium' else 25,
        })

    areas.sort(key=lambda x: (-int(x['is_weak']), -x['urgency'], x['mastery']))
    return areas


def match_resources(areas, catalog, limit=8):
    """Rank resources with explainable match scores and reasons."""
    if not catalog:
        return []
    targets = [a for a in areas if a.get('is_weak')] or areas
    if not targets:
        return [{**r, 'match_score': 70, 'match_reason': 'Recommended core foundation resource'} for r in catalog[:limit]]

    scored = []
    for res in catalog:
        res_sub = str(res.get('subject', '')).lower()
        res_top = str(res.get('topic', '')).lower()
        res_title = str(res.get('title', '')).lower()
        best_score = 0.0
        best_reason = 'Core curriculum reference'

        for wa in targets:
            wa_sub = wa['subject'].lower()
            wa_top = wa['topic'].lower()
            pts = 0.0
            if wa_sub == res_sub or wa_sub in res_sub or res_sub in wa_sub:
                pts += 45.0
            elif set(wa_sub.replace('-', ' ').split()) & set(res_sub.split()):
                pts += 25.0

            top_tokens = [t for t in wa_top.replace('-', ' ').split() if len(t) > 2]
            if wa_top == res_top or wa_top in res_top or res_top in wa_top:
                pts += 40.0
            elif any(tok in res_top or tok in res_title for tok in top_tokens):
                pts += 25.0

            diff = str(res.get('difficulty', '')).lower()
            if wa['latest_score'] < 55 and diff == 'beginner':
                pts += 10.0
            elif 55 <= wa['latest_score'] < 75 and diff == 'intermediate':
                pts += 8.0
            elif wa['latest_score'] >= 75 and diff == 'advanced':
                pts += 6.0

            pts += min(12.0, wa.get('urgency', 0) * 0.2)
            if pts > best_score:
                best_score = pts
                status_word = 'weak topic' if wa.get('is_weak') else 'active topic'
                best_reason = f"Targets {status_word}: {wa['subject']} · {wa['topic']} ({wa['mastery']}% · {wa['priority']} priority)"

        scored.append({
            **res,
            'match_score': min(99, max(10, int(round(best_score)))),
            'match_reason': best_reason,
        })

    scored.sort(key=lambda x: (-x['match_score'], x.get('duration_mins', 30)))
    return scored[:limit] if limit else scored


def ranked(db, student_id, today=None):
    s = db.execute('select exam_date from students where id=?', (student_id,)).fetchone()
    exam_date = s['exam_date'] if s else None
    rows = [
        dict(r) for r in db.execute(
            'select subject,topic,score,max_score,assessment_date from assessments where student_id=? and max_score>0 order by assessment_date,id',
            (student_id,),
        )
    ]
    resources = [dict(r) for r in db.execute('select * from learning_resources')]
    areas = detect_weak_areas(rows, exam_date=exam_date, today=today)
    return areas, match_resources(areas, resources, limit=None)


def generate(db, student_id, today):
    areas, resources = ranked(db, student_id, today=today)
    targets = [a for a in areas if a.get('is_weak')] or areas
    if not targets:
        return []
    matching = [r for r in resources if any(r['subject'].lower() == w['subject'].lower() for w in targets)]
    tasks = []
    for i, (theme, action) in enumerate(DAY_THEMES):
        w = targets[i % len(targets)]
        r = next(
            (r for r in matching if r['subject'].lower() == w['subject'].lower() and r['topic'].lower() == w['topic'].lower()),
            next((r for r in matching if r['subject'].lower() == w['subject'].lower()), None),
        )
        prio_num = 1 if w['priority'] == 'high' else 2 if w['priority'] == 'medium' else 3
        tasks.append((
            student_id,
            w['subject'],
            w['topic'],
            r['id'] if r else None,
            f"{theme}: {w['subject']} · {w['topic']}",
            f"{action}. {w['recommended_action']}",
            (today + timedelta(days=i)).isoformat(),
            w['duration_mins'] if i < 6 else 45,
            prio_num,
        ))
    return tasks


def recommend_bundle(db, student_id, today):
    """Build full /api/recommend payload: weak subjects, weak topics, explainable resources, and 7-day plan."""
    areas, resources = ranked(db, student_id, today=today)
    subject_groups = {}
    for a in areas:
        subject_groups.setdefault(a['subject'], []).append(a)
    weak_subjects = []
    for sub, items in subject_groups.items():
        avg = round(sum(x['mastery'] for x in items) / len(items), 1)
        weak_subjects.append({
            'subject': sub,
            'average_mastery': avg,
            'is_weak': avg < 75.0 or any(x['is_weak'] for x in items),
            'weak_topic_count': sum(1 for x in items if x['is_weak']),
            'topics': [x['topic'] for x in items],
            'priority': 'high' if avg < 55 else 'medium' if avg < 70 else 'low',
        })
    weak_subjects.sort(key=lambda x: (not x['is_weak'], x['average_mastery']))
    tasks = generate(db, student_id, today)
    res_by_id = {r['id']: r for r in resources}
    plan_preview = [
        {
            'day': idx,
            'subject': t[1],
            'topic': t[2],
            'title': t[4],
            'description': t[5],
            'scheduled_date': t[6],
            'duration_mins': t[7],
            'priority': t[8],
            'resource_url': res_by_id[t[3]]['url'] if t[3] in res_by_id else None,
            'resource_title': res_by_id[t[3]]['title'] if t[3] in res_by_id else None,
        }
        for idx, t in enumerate(tasks, start=1)
    ]
    return {
        'weak_subjects': weak_subjects,
        'weak_topics': areas,
        'resources': resources[:8],
        'plan_preview': plan_preview,
    }
