"""SMTP delivery for accounting reminders. Server settings are deployment-owned."""
import smtplib
import ssl
from email.message import EmailMessage


def send_reminder(settings, recipient, subject, body, delivery_id):
    message = EmailMessage()
    message["From"] = settings.reminder_sender
    message["To"] = recipient
    message["Subject"] = subject
    message["Message-ID"] = f"<erp-reminder-{delivery_id}@{settings.reminder_sender.rsplit('@', 1)[-1]}>"
    message.set_content(body)
    context = ssl.create_default_context()
    endpoint = (settings.reminder_smtp_host, settings.reminder_smtp_port)
    if settings.reminder_smtp_tls == "implicit":
        connection = smtplib.SMTP_SSL(*endpoint, timeout=10, context=context)
    else:
        connection = smtplib.SMTP(*endpoint, timeout=10)
    with connection:
        if settings.reminder_smtp_tls == "starttls":
            connection.starttls(context=context)
        if settings.reminder_smtp_username:
            connection.login(settings.reminder_smtp_username, settings.reminder_smtp_password.get_secret_value())
        connection.send_message(message)
