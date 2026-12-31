"""Automated email intervention service with real SMTP delivery, HTML templates, and 7-day cooldown."""
import os
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape

from services.crypto_service import encrypt_value


SUBJECTS = {
    'onboarding': 'Welcome to StudyFlow — Verify Your Account',
    'at_risk': 'StudyFlow Early-Warning Alert — Learner Needs Support',
    'weekly_digest': 'StudyFlow Weekly Study Digest & Priority Plan',
    'post_test': 'StudyFlow Post-Test Re-Evaluation Update',
    'reminder': 'StudyFlow Upcoming Exam & Study Reminder',
    'batch_summary': 'StudyFlow Mentor Cohort Risk Summary',
}


def smtp_config():
    host = os.getenv('SMTP_HOST', '').strip()
    user = os.getenv('SMTP_USER', '').strip()
    password = os.getenv('SMTP_PASS', '').strip()
    sender = os.getenv('SMTP_FROM', '').strip() or user
    port = int(os.getenv('SMTP_PORT', '587') or '587')
    use_ssl = os.getenv('SMTP_USE_SSL', '').strip().lower() in ('1', 'true', 'yes')
    return {
        'configured': bool(host and sender),
        'host': host,
        'port': port,
        'user': user,
        'password': password,
        'sender': sender,
        'use_ssl': use_ssl,
    }


def smtp_status():
    cfg = smtp_config()
    return {
        'mode': 'smtp' if cfg['configured'] else 'preview',
        'configured': cfg['configured'],
        'host': cfg['host'] if cfg['configured'] else None,
        'sender': cfg['sender'] if cfg['configured'] else None,
    }


def _render_template(kind: str, message: str, context: dict = None) -> str:
    ctx = context or {}
    heading = SUBJECTS.get(kind, kind.replace('_', ' ').title())
    accent = '#be3859' if kind == 'at_risk' else '#087f55' if kind == 'onboarding' else '#4c55ce'
    details = []
    if ctx.get('student_name'):
        details.append(f"<p style='margin:0 0 8px'><strong>Learner:</strong> {escape(str(ctx['student_name']))}</p>")
    if ctx.get('predicted_score') is not None:
        details.append(
            f"<p style='margin:0 0 8px'><strong>Updated Predicted Score:</strong> {escape(str(ctx['predicted_score']))} / 100"
            + (f" ({escape(str(ctx['risk_level']))})" if ctx.get('risk_level') else '')
            + "</p>"
        )
    if ctx.get('verify_url'):
        url = escape(str(ctx['verify_url']))
        details.append(
            f"<p style='margin:14px 0'><a href='{url}' style='display:inline-block;padding:10px 18px;background:#4c55ce;color:#fff;"
            f"border-radius:8px;text-decoration:none;font-weight:bold'>Verify Account</a></p>"
        )
    if ctx.get('bullets'):
        items = ''.join(f"<li style='margin:4px 0'>{escape(str(item))}</li>" for item in ctx['bullets'][:8])
        details.append(f"<ul style='padding-left:20px;margin:10px 0'>{items}</ul>")

    mode_note = 'Delivered via StudyFlow SMTP' if smtp_config()['configured'] else 'Local preview mode · configure SMTP_* env vars for live delivery'
    return (
        f"<article style='padding:24px;background:#f4f6ff;font:15px/1.55 Arial,sans-serif;color:#142039;border-radius:12px;border-left:5px solid {accent}'>"
        f"<h2 style='margin:0 0 10px;color:{accent}'>{escape(heading)}</h2>"
        f"<p style='margin:0 0 12px'>{escape(message)}</p>"
        f"{''.join(details)}"
        f"<hr style='border:0;border-top:1px solid #dce1eb;margin:16px 0'>"
        f"<small style='color:#596781'>StudyFlow Automated Intervention Loop · {escape(mode_note)} · 7-day non-spam cooldown enforced</small>"
        f"</article>"
    )


def _send_via_smtp(recipient: str, subject: str, html_body: str, text_body: str) -> tuple:
    cfg = smtp_config()
    if not cfg['configured'] or '@' not in str(recipient) or str(recipient).endswith(('.local', 'local-preview')):
        return 'preview', None
    msg = MIMEMultipart('alternative')
    msg['Subject'] = subject
    msg['From'] = cfg['sender']
    msg['To'] = recipient
    msg.attach(MIMEText(text_body, 'plain', 'utf-8'))
    msg.attach(MIMEText(html_body, 'html', 'utf-8'))
    try:
        if cfg['use_ssl']:
            with smtplib.SMTP_SSL(cfg['host'], cfg['port'], timeout=12) as server:
                if cfg['user']:
                    server.login(cfg['user'], cfg['password'])
                server.sendmail(cfg['sender'], [recipient], msg.as_string())
        else:
            with smtplib.SMTP(cfg['host'], cfg['port'], timeout=12) as server:
                server.ehlo()
                try:
                    server.starttls()
                except smtplib.SMTPException:
                    pass
                if cfg['user']:
                    server.login(cfg['user'], cfg['password'])
                server.sendmail(cfg['sender'], [recipient], msg.as_string())
        return 'sent', None
    except Exception as exc:
        return 'smtp_error', str(exc)


def preview(db, student, recipient, kind, message, force=False, context=None, secret=None):
    """Send (via SMTP if configured) or preview an intervention email with 7-day cooldown."""
    now = datetime.now(timezone.utc)
    cut = (now - timedelta(days=7)).isoformat()
    recent = None
    if not force:
        recent = db.execute(
            "select 1 from email_logs where student_id is ? and recipient_email=? and email_type=? and status in ('preview','sent') and sent_at>=?",
            (student, recipient, kind, cut),
        ).fetchone()
    subject = SUBJECTS.get(kind, kind.replace('_', ' ').title())
    html = _render_template(kind, message, context=context)
    if recent:
        status = 'skipped_cooldown'
    else:
        status, err = _send_via_smtp(recipient, subject, html, message)
        if err:
            html += f"<p style='color:#be3859;font-size:12px'>SMTP fallback error: {escape(err)}</p>"
    stored_html = encrypt_value(html, secret) if secret else html
    db.execute(
        'insert into email_logs(student_id,recipient_email,email_type,subject,body_html,status,sent_at) values(?,?,?,?,?,?,?)',
        (student, recipient, kind, subject, stored_html, status, now.isoformat()),
    )
    return status
