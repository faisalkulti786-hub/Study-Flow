from datetime import datetime,timedelta,timezone
from html import escape
def preview(db,student,recipient,kind,message,force=False):
    now=datetime.now(timezone.utc);cut=(now-timedelta(days=7)).isoformat()
    recent=db.execute("select 1 from email_logs where student_id is ? and recipient_email=? and email_type=? and status='preview' and sent_at>=?",(student,recipient,kind,cut)).fetchone()
    status='skipped_cooldown' if recent else 'preview'
    html='<article style="padding:24px;background:#eef2ff;font:16px Arial;color:#172554"><h2>StudyFlow · '+escape(kind.replace('_',' ').title())+'</h2><p>'+escape(message)+'</p><small>StudyFlow learning support · preview only</small></article>'
    db.execute('insert into email_logs(student_id,recipient_email,email_type,subject,body_html,status,sent_at) values(?,?,?,?,?,?,?)',(student,recipient,kind,kind.replace('_',' ').title(),html,status,now.isoformat()))
    return status
