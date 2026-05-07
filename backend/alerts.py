# backend/alerts.py
import os
import smtplib
from email.message import EmailMessage
from . import db_utils
from typing import Optional

SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() in ("1", "true", "yes")
ALERT_EMAIL_TO = os.getenv("ALERT_EMAIL")

def send_email(subject: str, body: str, to_addr: str):
    if not SMTP_HOST or not to_addr:
        return False
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = SMTP_USER or to_addr
        msg["To"] = to_addr
        msg.set_content(body)
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as smtp:
            if SMTP_USE_TLS:
                smtp.starttls()
            if SMTP_USER and SMTP_PASS:
                smtp.login(SMTP_USER, SMTP_PASS)
            smtp.send_message(msg)
        return True
    except Exception:
        return False

def alert(level: str, message: str, file_path: Optional[str] = None, event_id: Optional[int] = None):
    # Insert into DB alerts table
    db_utils.insert_alert(level, message, file_path, event_id)
    # Try to send an email (best-effort)
    if ALERT_EMAIL_TO:
        subject = f"[FIMS][{level}] {file_path or ''}".strip()
        send_email(subject, message, ALERT_EMAIL_TO)
    # Also print
    print(f"[ALERT] [{level}] {file_path or ''} - {message}")
