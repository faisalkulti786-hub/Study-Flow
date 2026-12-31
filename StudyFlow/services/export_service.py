"""CSV and portable zero-dependency PDF report generation."""
import csv
from io import StringIO


def csv_report(rows):
    f = StringIO()
    w = csv.writer(f)
    w.writerow(['ID', 'Name', 'Program', 'Semester', 'Average', 'Predicted Score', 'Risk', 'Cluster', 'Assessments'])
    for r in rows:
        def safe(v):
            s = str(v or '') if v is None or isinstance(v, str) else str(v)
            return "'" + s if s.startswith(('=', '+', '-', '@', '\t', '\r')) else s
        w.writerow([
            safe(r.get(k))
            for k in ('id', 'name', 'program', 'semester', 'score', 'predicted_score', 'risk', 'cluster_label', 'assessment_count')
        ])
    return f.getvalue()


def pdf_report(student, weak, prediction=None):
    """Generate a portable, single-page PDF 1.4 student improvement report."""
    pred_line = 'Predicted exam score: Not yet estimated (add 2+ assessments in a subject)'
    if prediction and prediction.get('predicted_score') is not None:
        pred_line = (
            f"Predicted exam score: {prediction['predicted_score']:.1f}% | "
            f"Risk: {prediction.get('risk_level', 'Unknown')}"
        )
    cluster_line = 'Learning profile cluster: ' + str(student.get('cluster_label') or 'Not yet clustered')
    lines = [
        'StudyFlow | Student Improvement Report',
        f"{student['name']} | {student['program']} | Semester {student['semester']}",
        f"Current assessment mean: {student.get('score', 'Not available')} | Status: {student.get('risk', 'N/A')}",
        pred_line,
        cluster_line,
        'Priority weak topics:',
    ] + [
        f"{w['subject']} / {w['topic']}: {w['mastery']:.1f}% ({w.get('priority', 'medium')} priority)"
        for w in weak[:18]
    ]
    cmds = ['0.07 0.13 0.24 rg', 'BT /F1 20 Tf 48 796 Td']
    for i, line in enumerate(lines):
        s = (
            line.encode('latin-1', 'replace').decode('latin-1')
            .replace('\\', '\\\\')
            .replace('(', '\\(')
            .replace(')', '\\)')
            .replace('\r', ' ')
            .replace('\n', ' ')
        )
        if i:
            cmds.append('0 -24 Td /F1 11 Tf')
        cmds.append('(' + s + ') Tj')
    cmds.append('ET')
    stream = '\n'.join(cmds).encode('latin-1')
    objs = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream',
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out.extend(f'{i} 0 obj\n'.encode() + o + b'\nendobj\n')
    start = len(out)
    out.extend(b'xref\n0 6\n0000000000 65535 f \n')
    for x in offsets[1:]:
        out.extend(f'{x:010d} 00000 n \n'.encode())
    out.extend(f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF'.encode())
    return bytes(out)
