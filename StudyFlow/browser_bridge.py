"""Local test bridge for browsers when sockets are unavailable."""
import os,tempfile,shutil,sys,json,base64
from pathlib import Path
with tempfile.TemporaryDirectory() as td:
    p=Path(td)/'test.db';source=Path(__file__).with_name('studyflow.db');
    if source.exists():shutil.copy2(source,p)
    os.environ['STUDYFLOW_DB']=str(p)
    from app import app
    c=app.test_client()
    for line in sys.stdin:
        try:
            d=json.loads(line);r=c.open(d['url'],method=d['method'],headers=d['headers'],data=d.get('body') or '')
            print(json.dumps(dict(status=r.status_code,headers=dict(r.headers),body=base64.b64encode(r.data).decode())),flush=True)
        except Exception as e:print(json.dumps({'error':str(e)}),flush=True)
