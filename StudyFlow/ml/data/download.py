"""Fetch the original public UCI dataset on demand. Local CSVs are bundled."""
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
from io import BytesIO
URL='https://archive.ics.uci.edu/static/public/320/student+performance.zip'
if __name__=='__main__':
    with urlopen(URL,timeout=60) as r:z=ZipFile(BytesIO(r.read()))
    if 'student.zip' in z.namelist():z=ZipFile(BytesIO(z.read('student.zip')))
    for name in ('student-mat.csv','student-por.csv'):
        (Path(__file__).parent/name).write_bytes(z.read(name))
    print('Downloaded original UCI files')
