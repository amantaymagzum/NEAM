"""Durable per-device delivery queue. Run one NEAM process; no external broker."""
import logging
import os
import threading
import time
import json
import web_push
from staff_config import tech_allowed
from datetime import timedelta

log = logging.getLogger('uvicorn.error')
PROJECT_ID = 'neam-4e06c'

def schema(db):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS devices (
        token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), updated_at REAL NOT NULL);
      CREATE TABLE IF NOT EXISTS push_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT NOT NULL, user_id TEXT NOT NULL,
        ticket_id INTEGER NOT NULL, action TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0,
        created_at REAL NOT NULL, state TEXT NOT NULL DEFAULT 'pending');
      CREATE INDEX IF NOT EXISTS push_ready ON push_jobs(state,next_attempt);
    ''')
    web_push.schema(db)

def enqueue(db, ticket_id, action, requester_id=None):
    if action in ('created', 'reopened'):
        department = db.execute('SELECT department FROM tickets WHERE id=?', (ticket_id,)).fetchone()[0]
        devices = list(db.execute("SELECT d.token,d.user_id FROM devices d JOIN users u ON u.id=d.user_id WHERE u.role=?", (department,)))
        if department == 'tech':
            devices = [d for d in devices if tech_allowed(d['user_id'])]
        if action == 'reopened':
            owner = db.execute('SELECT requester_id FROM tickets WHERE id=?', (ticket_id,)).fetchone()[0]
            known = {d['token'] for d in devices}
            devices += [d for d in db.execute('SELECT token,user_id FROM devices WHERE user_id=?', (owner,)) if d['token'] not in known]
    else:
        devices = db.execute('SELECT token,user_id FROM devices WHERE user_id=?', (requester_id,))
    rows = [(d['token'], d['user_id'], ticket_id, action, time.time()) for d in devices]
    db.executemany('INSERT INTO push_jobs(token,user_id,ticket_id,action,created_at) VALUES (?,?,?,?,?)', rows)

def send(job):
    if job['token'].startswith('web:'):
        return web_push.send(job, job.get('subscription'))
    import firebase_admin
    from firebase_admin import messaging
    try:
        app = firebase_admin.get_app('neam')
    except ValueError:
        app = firebase_admin.initialize_app(options={'projectId': PROJECT_ID, 'httpTimeout': 15}, name='neam')
    titles = {'created': 'Новая заявка в NEAM', 'claimed': 'Заявка взята в работу', 'closed': 'Заявка закрыта', 'reopened': 'Заявка открыта повторно', 'transferred': 'Заявка передана другому исполнителю'}
    # Lock-screen payload deliberately excludes room, names and problem descriptions.
    message = messaging.Message(token=job['token'],
        notification=messaging.Notification(title=titles[job['action']], body=f"Заявка NEAM-{job['ticket_id']:06d}. Откройте NEAM для просмотра."),
        data={'ticket_id': str(job['ticket_id']), 'recipient_id': job['user_id'], 'event_id': str(job['id'])},
        android=messaging.AndroidConfig(priority='high', ttl=timedelta(hours=1),
          notification=messaging.AndroidNotification(channel_id='neam_tickets',
            icon='ic_notification', sound='default', tag=f"neam-{job['id']}")))
    messaging.send(message, app=app)

def dispatch_one(connect, sender=send):
    now = time.time()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT * FROM push_jobs WHERE state='pending' AND next_attempt<=? ORDER BY id LIMIT 1", (now,)).fetchone()
        if not row:
            return False
        job = dict(row)
        if job['token'].startswith('web:'):
            subscription = db.execute('SELECT subscription FROM web_subscriptions WHERE token=?',
                                      (job['token'],)).fetchone()
            job['subscription'] = json.loads(subscription[0]) if subscription else None
        device = db.execute('SELECT d.user_id,u.role FROM devices d JOIN users u ON u.id=d.user_id WHERE token=?', (job['token'],)).fetchone()
        item = db.execute('SELECT department,requester_id FROM tickets WHERE id=?', (job['ticket_id'],)).fetchone()
        permitted = bool(item and device and (device['user_id'] == item['requester_id'] or
            (device['role'] == item['department'] and
             (device['role'] != 'tech' or tech_allowed(device['user_id'])))))
        if (not device or device['user_id'] != job['user_id'] or now-job['created_at'] > 3600 or not permitted):
            db.execute("UPDATE push_jobs SET state='cancelled' WHERE id=?", (job['id'],))
            return True
        # Reserve for 60s. A server crash leaves a retryable job.
        db.execute('UPDATE push_jobs SET attempts=attempts+1,next_attempt=? WHERE id=?', (now+60, job['id']))
    try:
        sender(job)
    except Exception as error:
        code = getattr(error, 'code', '')
        invalid = type(error).__name__ == 'UnregisteredError'
        with connect() as db:
            if invalid:
                db.execute('DELETE FROM devices WHERE token=? AND user_id=?', (job['token'], job['user_id']))
            state = 'failed' if invalid or job['attempts'] >= 7 else 'pending'
            db.execute('UPDATE push_jobs SET state=?,next_attempt=? WHERE id=?',
                       (state, now + min(900, 30 * 2**job['attempts']), job['id']))
        log.warning('NEAM push job %s failed (%s %s); ticket is saved', job['id'], type(error).__name__, code)
    else:
        with connect() as db:
            db.execute("UPDATE push_jobs SET state='sent' WHERE id=?", (job['id'],))
    return True

def start(connect):
    stop = threading.Event()
    if not os.environ.get('GOOGLE_APPLICATION_CREDENTIALS') and not web_push.public_key():
        log.warning('NEAM push disabled: set GOOGLE_APPLICATION_CREDENTIALS and restart server')
        return stop, None
    def run():
        while not stop.is_set():
            try:
                worked = dispatch_one(connect)
            except Exception:
                log.exception('NEAM push worker error')
                worked = False
            stop.wait(0.1 if worked else 2)
    thread = threading.Thread(target=run, name='neam-push', daemon=True)
    thread.start()
    return stop, thread
