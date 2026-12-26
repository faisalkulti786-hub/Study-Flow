"""Reusable persisted job tracking helpers."""
import json
def update(conn,job_id,status,processed,message=''):
    conn.execute('update batch_jobs set status=?,processed=?,summary_json=? where id=?',(status,processed,json.dumps({'message':message}),job_id))
    conn.commit()
