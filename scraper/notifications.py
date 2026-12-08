import logging
import os
import re
import smtplib
import ssl
from datetime import datetime, timedelta
from email.message import EmailMessage

import requests

from .database import IST, now


def claim(db, event, channel):
    with db:
        return db.execute('INSERT OR IGNORE INTO notification_history VALUES(?,?,?,?)',
                          (event, channel, now(), 'claimed')).rowcount == 1


def channels():
    token, chat = os.getenv('TELEGRAM_BOT_TOKEN'), os.getenv('TELEGRAM_CHAT_ID')
    if token and chat and re.fullmatch(r'\d+:[A-Za-z0-9_-]+', token):
        def telegram(message):
            response = requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
                                     json={'chat_id': chat, 'text': message}, timeout=15, allow_redirects=False)
            if response.status_code != 200 or not response.json().get('ok'):
                raise RuntimeError('Telegram request rejected')
        yield 'telegram', telegram
    smtp_host, sender, recipient = (os.getenv(k) for k in ('SMTP_HOST', 'EMAIL_FROM', 'EMAIL_TO'))
    if smtp_host and sender and recipient:
        def email(message):
            mail = EmailMessage()
            mail['Subject'] = message.splitlines()[0]
            mail['From'], mail['To'] = sender, recipient
            mail.set_content(message)
            with smtplib.SMTP_SSL(smtp_host, int(os.getenv('SMTP_PORT') or '465'),
                                  context=ssl.create_default_context(), timeout=15) as client:
                if os.getenv('SMTP_USER'):
                    client.login(os.environ['SMTP_USER'], os.environ['SMTP_PASSWORD'])
                client.send_message(mail)
        yield 'email', email


def notify(db, dataset, settings, persist_claims=None):
    available = list(channels())
    if not available:
        return
    names = dict(db.execute('SELECT id,name FROM institutes'))
    today = datetime.now(IST)
    start = today - timedelta(hours=30)
    cutoff = today.date().isoformat()
    until = (today.date() + timedelta(days=settings['reminder_days'])).isoformat()
    filters = set(settings['notify_categories'])
    events, daily = {}, []
    for job in dataset['jobs'] + dataset['notices']:
        if filters and not filters.intersection(job['categories']):
            continue
        label = names.get(job['institute'], job['institute'])
        text = (f"{label} · {job['title']}\n"
                f"Pay level: {job.get('pay_level') or 'Not specified'}\n"
                f"Vacancies: {job.get('vacancies') or 'Not specified'}\n"
                f"Application deadline: {job.get('deadline') or 'Verification required'}\n"
                f"Advertisement: {job['pdf'] or job['url']}")
        if job.get('application'):
            text += '\nApply online: ' + job['application']
        recent_enough = not job.get('deadline') or job['deadline'] >= cutoff
        for version in job['versions']:
            kind = version['kind']
            if datetime.fromisoformat(version['stamp']) < start:
                continue
            if kind == 'New advertisement' and (not recent_enough or job['cancelled'] or
                    not job.get('published') and not job.get('deadline') or
                    job.get('published') and job['published'] < (today.date() - timedelta(days=14)).isoformat()):
                continue
            if kind in ('New advertisement', 'Deadline extension', 'Corrigendum', 'Recruitment cancellation', 'Additional vacancy', 'Eligibility modification'):
                key = job.get('id', job['ad_id']) + ':' + str(version['sequence'])
                events[key] = f'{kind.upper()}\n{text}'
                if kind == 'New advertisement' and version['stamp'][:10] == cutoff:
                    daily.append(f"{label} · {job['title']}")
        if job.get('id') and not job['cancelled'] and job.get('deadline') and cutoff <= job['deadline'] <= until:
            events[f"reminder:{job['id']}:{job['deadline']}"] = 'APPLICATION DEADLINE REMINDER\n' + text
    if daily and today.hour >= settings['daily_summary_hour_ist']:
        events[f'summary:{cutoff}'] = f'DAILY VACANCY SUMMARY · {len(daily)} posts\n' + '\n'.join(daily[:25])
    pending = []
    for key, message in events.items():
        for channel, send in available:
            if claim(db, key, channel):
                pending.append((key, message, channel, send))
    if pending and persist_claims:
        persist_claims()
    failed = 0
    for key, message, channel, send in pending:
        result = 'sent'
        try:
            send(message[:3900])
        except Exception as error:
            result = 'delivery uncertain'
            failed += 1
            logging.warning('%s delivery uncertain (%s)', channel, type(error).__name__)
        with db:
            db.execute('UPDATE notification_history SET status=? WHERE event=? AND channel=?', (result, key, channel))
    if failed:
        raise RuntimeError(f'{failed} notification deliveries could not be confirmed')

