"""Dual-backend database adapter supporting SQLite (default) and PostgreSQL (DATABASE_URL).

Provides a consistent sqlite3-like interface (execute, executemany, commit, close,
row['col'] & row[0] indexing, cursor.lastrowid) across both SQLite and PostgreSQL.
"""
import os
import re
import sqlite3
from pathlib import Path

DATABASE_URL = os.getenv('DATABASE_URL', '').strip()
IS_POSTGRES = DATABASE_URL.startswith(('postgres://', 'postgresql://'))

SERIAL_TABLES = {
    'students', 'assessments', 'users', 'learning_resources',
    'study_tasks', 'predictions', 'email_logs',
}


def _translate_sql_to_postgres(sql: str):
    """Translate lightweight SQLite idioms used by StudyFlow to PostgreSQL syntax."""
    q = sql.strip()
    is_insert_ignore = bool(re.match(r'^insert\s+or\s+ignore\s+into\b', q, re.I))
    if is_insert_ignore:
        q = re.sub(r'^insert\s+or\s+ignore\s+into\b', 'INSERT INTO', q, count=1, flags=re.I)
        if 'on conflict' not in q.lower():
            q = q.rstrip(';') + ' ON CONFLICT DO NOTHING'
    q = re.sub(r'\bis\s+\?', 'IS NOT DISTINCT FROM %s', q, flags=re.I)
    q = q.replace('?', '%s')
    return q


class _PgCursorProxy:
    def __init__(self, cursor, lastrowid=None):
        self._cur = cursor
        self.lastrowid = lastrowid
        self.rowcount = cursor.rowcount

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    def __iter__(self):
        return iter(self._cur.fetchall())


class PgConnectionWrapper:
    """Wraps a psycopg2 connection to match StudyFlow's sqlite3 connection interface."""

    def __init__(self, dsn: str):
        try:
            import psycopg2
            from psycopg2.extras import DictCursor
        except ImportError as exc:
            raise RuntimeError(
                'DATABASE_URL is set to PostgreSQL, but psycopg2-binary is not installed. '
                'Install psycopg2-binary or unset DATABASE_URL to use SQLite.'
            ) from exc
        if dsn.startswith('postgres://'):
            dsn = 'postgresql://' + dsn[len('postgres://'):]
        self._conn = psycopg2.connect(dsn, cursor_factory=DictCursor)
        self.is_postgres = True

    def execute(self, sql: str, params=()):
        q = _translate_sql_to_postgres(sql)
        cur = self._conn.cursor()
        match = re.match(r'^insert\s+into\s+([a-z_]+)\b', q, re.I)
        table = match.group(1).lower() if match else None
        wants_id = bool(table in SERIAL_TABLES and 'returning ' not in q.lower())
        if wants_id:
            if 'on conflict do nothing' in q.lower():
                cur.execute(q + ' RETURNING id', params)
                row = cur.fetchone()
                return _PgCursorProxy(cur, row[0] if row else None)
            cur.execute(q + ' RETURNING id', params)
            row = cur.fetchone()
            return _PgCursorProxy(cur, row[0] if row else None)
        cur.execute(q, params)
        return _PgCursorProxy(cur)

    def executemany(self, sql: str, seq_of_params):
        q = _translate_sql_to_postgres(sql)
        cur = self._conn.cursor()
        cur.executemany(q, seq_of_params)
        return _PgCursorProxy(cur)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def is_postgres_active(public_demo: bool = False) -> bool:
    if public_demo:
        return False
    url = os.getenv('DATABASE_URL', '').strip()
    return url.startswith(('postgres://', 'postgresql://'))


def connect_db(db_path: str, *, public_demo: bool = False, initializing: bool = False):
    """Open a SQLite or PostgreSQL connection depending on DATABASE_URL and mode."""
    if is_postgres_active(public_demo):
        return PgConnectionWrapper(os.getenv('DATABASE_URL', '').strip())
    if public_demo and not initializing:
        conn = sqlite3.connect(Path(db_path).as_uri() + '?mode=ro', uri=True, timeout=15)
    else:
        conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute('pragma foreign_keys=ON')
    if not public_demo:
        try:
            conn.execute('pragma journal_mode=WAL')
            conn.execute('pragma synchronous=NORMAL')
        except sqlite3.OperationalError:
            pass
    return conn


def migrate_schema(conn, *, is_postgres: bool = False):
    """Create tables and apply idempotent column migrations for SQLite or PostgreSQL."""
    if is_postgres:
        ddl_statements = [
            """CREATE TABLE IF NOT EXISTS students(
                id SERIAL PRIMARY KEY, name TEXT, program TEXT, semester TEXT,
                exam_date TEXT, is_demo INTEGER DEFAULT 0, user_id INTEGER,
                email TEXT, attendance_pct DOUBLE PRECISION,
                study_hours_per_week DOUBLE PRECISION, past_failures INTEGER,
                cluster_label TEXT
            )""",
            """CREATE TABLE IF NOT EXISTS assessments(
                id SERIAL PRIMARY KEY,
                student_id INTEGER REFERENCES students(id) ON DELETE CASCADE,
                subject TEXT, topic TEXT, score DOUBLE PRECISION,
                max_score DOUBLE PRECISION, study_minutes DOUBLE PRECISION,
                assessment_date TEXT, assessment_type TEXT DEFAULT 'Quiz'
            )""",
            """CREATE TABLE IF NOT EXISTS users(
                id SERIAL PRIMARY KEY, email TEXT UNIQUE, password_hash TEXT,
                full_name TEXT, role TEXT, is_verified INTEGER DEFAULT 0,
                verification_token TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_demo INTEGER DEFAULT 0
            )""",
            """CREATE TABLE IF NOT EXISTS learning_resources(
                id SERIAL PRIMARY KEY, subject TEXT, topic TEXT, title TEXT,
                type TEXT, difficulty TEXT, duration_mins INTEGER, url TEXT,
                UNIQUE(subject, topic)
            )""",
            """CREATE TABLE IF NOT EXISTS study_tasks(
                id SERIAL PRIMARY KEY,
                student_id INTEGER REFERENCES students(id) ON DELETE CASCADE,
                subject TEXT, topic TEXT,
                resource_id INTEGER REFERENCES learning_resources(id),
                title TEXT, description TEXT, scheduled_date TEXT,
                duration_mins INTEGER, priority INTEGER,
                is_completed INTEGER DEFAULT 0, completed_at TEXT,
                UNIQUE(student_id, scheduled_date)
            )""",
            """CREATE TABLE IF NOT EXISTS predictions(
                id SERIAL PRIMARY KEY,
                student_id INTEGER REFERENCES students(id) ON DELETE CASCADE,
                model_name TEXT, predicted_score DOUBLE PRECISION,
                risk_probability DOUBLE PRECISION, risk_level TEXT,
                cluster_id INTEGER, top_factors_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS email_logs(
                id SERIAL PRIMARY KEY,
                student_id INTEGER REFERENCES students(id) ON DELETE CASCADE,
                recipient_email TEXT, email_type TEXT, subject TEXT,
                body_html TEXT, status TEXT, sent_at TEXT
            )""",
            """CREATE TABLE IF NOT EXISTS batch_jobs(
                id TEXT PRIMARY KEY, job_type TEXT, status TEXT,
                processed INTEGER, total INTEGER, summary_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, owner INTEGER
            )""",
        ]
        for stmt in ddl_statements:
            conn.execute(stmt)
        return

    conn.executescript("""
    create table if not exists students(id integer primary key,name text,program text,semester text,exam_date text,is_demo integer default 0);
    create table if not exists assessments(id integer primary key,student_id integer references students(id) on delete cascade,subject text,topic text,score real,max_score real,study_minutes real,assessment_date text);
    create table if not exists users(id integer primary key,email text unique, password_hash text,full_name text,role text,is_verified integer default 0,verification_token text,created_at text default current_timestamp,is_demo integer default 0);
    create table if not exists learning_resources(id integer primary key,subject text,topic text,title text,type text,difficulty text,duration_mins integer,url text, unique(subject,topic));
    create table if not exists study_tasks(id integer primary key,student_id integer references students(id) on delete cascade,subject text,topic text,resource_id integer references learning_resources(id),title text,description text,scheduled_date text,duration_mins integer,priority integer,is_completed integer default 0,completed_at text,unique(student_id,scheduled_date));
    create table if not exists predictions(id integer primary key,student_id integer references students(id) on delete cascade,model_name text,predicted_score real,risk_probability real,risk_level text,cluster_id integer,top_factors_json text,created_at text default current_timestamp);
    create table if not exists email_logs(id integer primary key,student_id integer references students(id) on delete cascade,recipient_email text,email_type text,subject text,body_html text,status text,sent_at text);
    create table if not exists batch_jobs(id text primary key,job_type text,status text,processed integer,total integer,summary_json text,created_at text default current_timestamp,owner integer);
    """)
    for table, fields in {
        'students': {
            'user_id': 'integer',
            'email': 'text',
            'attendance_pct': 'real',
            'study_hours_per_week': 'real',
            'past_failures': 'integer',
            'cluster_label': 'text',
        },
        'assessments': {'assessment_type': "text default 'Quiz'"},
    }.items():
        existing = {r[1] for r in conn.execute('pragma table_info(' + table + ')')}
        for name, typ in fields.items():
            if name not in existing:
                conn.execute(f'alter table {table} add column {name} {typ}')
