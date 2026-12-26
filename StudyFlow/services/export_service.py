from io import BytesIO,StringIO
import csv
def csv_report(rows):
    f=StringIO();w=csv.writer(f);w.writerow(['ID','Name','Program','Semester','Average','Assessments'])
    for r in rows:
        def safe(v):
            s=str(v or '') if v is None or isinstance(v,str) else str(v)
            return "'"+s if s.startswith(('=','+','-','@','\t','\r')) else s
        w.writerow([safe(r.get(k)) for k in ('id','name','program','semester','score','assessment_count')])
    return f.getvalue()
def pdf_report(student,weak):
    # A portable, real PDF using the standard PDF text/page format.
    lines=['StudyFlow | Student Improvement Report',student['name']+' | '+student['program'],'Semester: '+str(student['semester']),'Current assessment mean: '+str(student.get('score','Not available')),'Priority topics']+[f"{w['subject']} / {w['topic']}: {w['mastery']:.1f}%" for w in weak[:20]]
    cmds=['0.07 0.13 0.24 rg','BT /F1 22 Tf 48 790 Td']
    for i,line in enumerate(lines):
        s=line.encode('latin-1','replace').decode('latin-1').replace('\\','\\\\').replace('(','\\(').replace(')','\\)').replace('\n',' ')
        if i:cmds.append('0 -26 Td /F1 12 Tf')
        cmds.append('('+s+') Tj')
    cmds.append('ET');stream='\n'.join(cmds).encode('latin-1')
    objs=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream']
    out=bytearray(b'%PDF-1.4\n'); offsets=[0]
    for i,o in enumerate(objs,1):offsets.append(len(out));out.extend(f'{i} 0 obj\n'.encode()+o+b'\nendobj\n')
    start=len(out);out.extend(b'xref\n0 6\n0000000000 65535 f \n')
    for x in offsets[1:]:out.extend(f'{x:010d} 00000 n \n'.encode())
    out.extend(f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF'.encode());return bytes(out)
