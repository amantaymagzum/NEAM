"""NEAM help desk with Microsoft Entra authentication."""
from contextlib import contextmanager, asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import os
import sqlite3
import time
import json
import base64
from typing import Literal
import migrations
import photos
from photos import PhotoInput
from staff_config import tech_allowed
import push
import web_push

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from auth import validate_token
from body_limit import BodyLimit

DB = Path(os.environ.get('NEAM_DB', str(Path(__file__).with_name('tickets_entra.sqlite3'))))
@asynccontextmanager
async def lifespan(app):
    stop, thread = push.start(connect)
    yield
    stop.set()
    if thread:
        thread.join(timeout=1)

app = FastAPI(title='NEAM — заявки', version='0.6.1', lifespan=lifespan)
app.add_middleware(BodyLimit)

@app.middleware('http')
async def browser_headers(request, call_next):
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response

@contextmanager
def connect():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def now():
    return datetime.now(timezone.utc).isoformat()

migrations.migrate(DB)
with connect() as db:
    db.executescript('''
    CREATE TABLE IF NOT EXISTS users (
      id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('teacher','it','tech')));
    CREATE TABLE IF NOT EXISTS tickets (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      room TEXT NOT NULL, description TEXT NOT NULL,
      department TEXT NOT NULL DEFAULT 'it' CHECK(department IN ('it','tech')),
      requester_id TEXT NOT NULL REFERENCES users(id),
      status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new','in_progress','closed')),
      assignee_id TEXT REFERENCES users(id),
      resolution TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL, claimed_at TEXT, closed_at TEXT,
      CHECK ((status='new' AND assignee_id IS NULL AND claimed_at IS NULL AND closed_at IS NULL)
        OR (status='in_progress' AND assignee_id IS NOT NULL AND claimed_at IS NOT NULL AND closed_at IS NULL)
        OR (status='closed' AND assignee_id IS NOT NULL AND claimed_at IS NOT NULL AND closed_at IS NOT NULL)));
    CREATE TABLE IF NOT EXISTS events (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ticket_id INTEGER NOT NULL REFERENCES tickets(id),
      actor_id TEXT NOT NULL REFERENCES users(id),
      action TEXT NOT NULL, created_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
    CREATE INDEX IF NOT EXISTS tickets_requester ON tickets(requester_id);
    CREATE INDEX IF NOT EXISTS tickets_assignee ON tickets(assignee_id,status);
    ''')
    push.schema(db)
    photos.schema(db)
def actor(authorization: str | None = Header(default=None)):
    scheme, _, token = (authorization or '').partition(' ')
    if scheme.lower() != 'bearer' or not token:
        raise HTTPException(401, 'Войдите через Microsoft', headers={'WWW-Authenticate': 'Bearer'})
    user = validate_token(token)
    with connect() as db:
        db.execute('''INSERT INTO users(id,name,role) VALUES (?,?,?)
            ON CONFLICT(id) DO UPDATE SET name=excluded.name,role=excluded.role''',
            (user['id'], user['name'], user['role']))
    return user

def staff_actor(user=Depends(actor)):
    if user['role'] not in ('it', 'tech'):
        raise HTTPException(403, 'Действие доступно только исполнителю')
    return user

BASE_SELECT = '''SELECT t.*, u.name AS requester_name, a.name AS assignee_name
    FROM tickets t JOIN users u ON u.id=t.requester_id
    LEFT JOIN users a ON a.id=t.assignee_id'''

def ticket(db, ticket_id):
    row = db.execute(BASE_SELECT + ' WHERE t.id=?', (ticket_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Заявка не найдена')
    result = dict(row)
    result['number'] = f"NEAM-{result['id']:06d}"
    result['photos'] = [dict(r) for r in db.execute("SELECT id,created_at FROM photos WHERE ticket_id=? ORDER BY id", (ticket_id,))]
    return result

def manages(item, user):
    return user['role'] in ('it', 'tech') and user['role'] == item['department']

def require_department(item, user):
    if not manages(item, user):
        raise HTTPException(403, 'Заявка другого отдела')

def visible(item, user):
    if not manages(item, user) and item['requester_id'] != user['id']:
        raise HTTPException(403, 'Нет доступа к этой заявке')

class NewTicket(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    department: Literal['it', 'tech'] = 'it'
    photos: list[PhotoInput] = Field(default_factory=list, max_length=5)
    room: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=5, max_length=3000)

class CloseTicket(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    resolution: str = Field(min_length=3, max_length=3000)

@app.get('/health')
def health():
    return {'status': 'ok', 'version': '0.6.1', 'auth': 'microsoft', 'demo': False,
            'push_configured': bool(os.environ.get('GOOGLE_APPLICATION_CREDENTIALS')),
            'web_push_configured': bool(web_push.public_key())}

@app.get('/browser-config')
def browser_config():
    return {'web_push_public_key': web_push.public_key()}

class SubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=100)
    auth: str = Field(min_length=20, max_length=30)

class BrowserSubscription(BaseModel):
    endpoint: str = Field(min_length=20, max_length=2048)
    keys: SubscriptionKeys

@app.post('/devices/web/register')
def register_browser(body: BrowserSubscription, user=Depends(actor)):
    if not web_push.public_key():
        raise HTTPException(503, 'Web Push не настроен на сервере')
    subscription = body.model_dump()
    try:
        token = web_push.validate_subscription(subscription)
    except (ValueError, KeyError):
        raise HTTPException(400, 'Некорректная подписка браузера')
    with connect() as db:
        db.execute('''INSERT INTO devices VALUES (?,?,?) ON CONFLICT(token)
            DO UPDATE SET user_id=excluded.user_id,updated_at=excluded.updated_at''',
            (token, user['id'], time.time()))
        db.execute('''INSERT INTO web_subscriptions VALUES (?,?) ON CONFLICT(token)
            DO UPDATE SET subscription=excluded.subscription''', (token, json.dumps(subscription)))
    return {'ok': True, 'token': token}

class DeviceToken(BaseModel):
    token: str = Field(min_length=20, max_length=4096, pattern=r'^\S+$')

@app.post('/devices/register')
def register_device(body: DeviceToken, user=Depends(actor)):
    if body.token.startswith('web:'):
        raise HTTPException(400, 'Используйте регистрацию подписки браузера')
    with connect() as db:
        db.execute('''INSERT INTO devices VALUES (?,?,?) ON CONFLICT(token)
          DO UPDATE SET user_id=excluded.user_id,updated_at=excluded.updated_at''',
          (body.token, user['id'], time.time()))
    return {'ok': True, 'push_configured': bool(os.environ.get('GOOGLE_APPLICATION_CREDENTIALS'))}

@app.post('/devices/unregister')
def unregister_device(body: DeviceToken, user=Depends(actor)):
    with connect() as db:
        db.execute('''DELETE FROM web_subscriptions WHERE token=? AND EXISTS
            (SELECT 1 FROM devices WHERE token=? AND user_id=?)''', (body.token, body.token, user['id']))
        db.execute('DELETE FROM devices WHERE token=? AND user_id=?', (body.token, user['id']))
    return {'ok': True}

@app.get('/me')
def me(user=Depends(actor)):
    return user

@app.get('/tickets')
def list_tickets(user=Depends(actor)):
    with connect() as db:
        query = 'SELECT id FROM tickets'
        args = ()
        if user['role'] in ('it', 'tech'):
            query += ' WHERE department=? OR requester_id=?'
            args = (user['role'], user['id'])
        else:
            query += ' WHERE requester_id=?'
            args = (user['id'],)
        ids = [r['id'] for r in db.execute(query + ' ORDER BY id DESC', args)]
        return [ticket(db, i) for i in ids]

@app.post('/tickets', status_code=201)
def create_ticket(body: NewTicket, user=Depends(actor)):
    timestamp = now()
    images = [photos.prepare(p) for p in body.photos]
    with connect() as db:
        cur = db.execute('''INSERT INTO tickets(room,description,requester_id,created_at,department)
            VALUES (?,?,?,?,?)''', (body.room, body.description, user['id'], timestamp, body.department))
        ticket_id = cur.lastrowid
        photos.add(db, ticket_id, user['id'], timestamp, images)
        db.execute('INSERT INTO events(ticket_id,actor_id,action,created_at) VALUES (?,?,?,?)',
                   (ticket_id, user['id'], 'created', timestamp))
        push.enqueue(db, ticket_id, 'created')
        return ticket(db, ticket_id)

@app.get('/tickets/{ticket_id}')
def get_ticket(ticket_id: int, user=Depends(actor)):
    with connect() as db:
        item = ticket(db, ticket_id)
        visible(item, user)
        item['history'] = [dict(r) for r in db.execute('''SELECT e.*, u.name AS actor_name
           FROM events e JOIN users u ON u.id=e.actor_id WHERE ticket_id=? ORDER BY e.id''', (ticket_id,))]
        return item

@app.post('/tickets/{ticket_id}/claim')
def claim(ticket_id: int, user=Depends(staff_actor)):
    timestamp = now()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        require_department(ticket(db, ticket_id), user)
        cur = db.execute('''UPDATE tickets SET status='in_progress', assignee_id=?, claimed_at=?
             WHERE id=? AND status='new' AND assignee_id IS NULL''', (user['id'], timestamp, ticket_id))
        if cur.rowcount != 1:
            raise HTTPException(409, 'Заявку уже взял другой сотрудник или она закрыта. Обновите список.')
        db.execute('INSERT INTO events(ticket_id,actor_id,action,created_at) VALUES (?,?,?,?)',
                   (ticket_id, user['id'], 'claimed', timestamp))
        push.enqueue(db, ticket_id, 'claimed', ticket(db, ticket_id)['requester_id'])
        return ticket(db, ticket_id)

@app.post('/tickets/{ticket_id}/close')
def close(ticket_id: int, body: CloseTicket, user=Depends(staff_actor)):
    timestamp = now()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        item = ticket(db, ticket_id)
        require_department(item, user)
        if item['assignee_id'] != user['id']:
            raise HTTPException(403, 'Закрыть заявку может только её исполнитель')
        cur = db.execute('''UPDATE tickets SET status='closed', resolution=?, closed_at=?
             WHERE id=? AND status='in_progress' AND assignee_id=?''',
             (body.resolution, timestamp, ticket_id, user['id']))
        if cur.rowcount != 1:
            raise HTTPException(409, 'Заявка уже закрыта или ещё не взята в работу')
        db.execute('INSERT INTO events(ticket_id,actor_id,action,created_at,note) VALUES (?,?,?,?,?)',
                   (ticket_id, user['id'], 'closed', timestamp, body.resolution))
        push.enqueue(db, ticket_id, 'closed', item['requester_id'])
        return ticket(db, ticket_id)

@app.get('/stats')
def stats(user=Depends(staff_actor)):
    with connect() as db:
        return [dict(r) for r in db.execute('''SELECT u.id,u.name,
          SUM(CASE WHEN t.status='in_progress' THEN 1 ELSE 0 END) AS in_progress,
          SUM(CASE WHEN t.status='closed' THEN 1 ELSE 0 END) AS closed
          FROM users u LEFT JOIN tickets t ON t.assignee_id=u.id AND t.department=u.role
          WHERE u.role=? GROUP BY u.id,u.name ORDER BY closed DESC,u.name''', (user['role'],))
                if user['role'] != 'tech' or tech_allowed(r['id'])]

class ReopenTicket(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    reason: str = Field(min_length=3, max_length=3000)

class TransferTicket(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    assignee_id: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=3, max_length=3000)

class AddPhotos(BaseModel):
    photos: list[PhotoInput] = Field(min_length=1, max_length=5)

@app.get('/staff')
def staff(user=Depends(staff_actor)):
    with connect() as db:
        return [dict(r) for r in db.execute('SELECT id,name FROM users WHERE role=? ORDER BY name', (user['role'],))
                if user['role'] != 'tech' or tech_allowed(r['id'])]

@app.post('/tickets/{ticket_id}/reopen')
def reopen(ticket_id: int, body: ReopenTicket, user=Depends(actor)):
    timestamp = now()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        item = ticket(db, ticket_id)
        visible(item, user)
        if item['status'] != 'closed':
            raise HTTPException(409, 'Повторно открыть можно только закрытую заявку')
        db.execute("""UPDATE tickets SET status='new', assignee_id=NULL,
            claimed_at=NULL, closed_at=NULL, resolution='' WHERE id=?""", (ticket_id,))
        db.execute('INSERT INTO events(ticket_id,actor_id,action,created_at,note) VALUES (?,?,?,?,?)',
                   (ticket_id, user['id'], 'reopened', timestamp, body.reason))
        push.enqueue(db, ticket_id, 'reopened')
        return ticket(db, ticket_id)

@app.post('/tickets/{ticket_id}/transfer')
def transfer(ticket_id: int, body: TransferTicket, user=Depends(staff_actor)):
    timestamp = now()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        item = ticket(db, ticket_id)
        require_department(item, user)
        if item['status'] != 'in_progress':
            raise HTTPException(409, 'Передать можно только заявку в работе')
        if item['assignee_id'] != user['id']:
            raise HTTPException(403, 'Передать заявку может только её исполнитель')
        target = db.execute('SELECT id,name,role FROM users WHERE id=?', (body.assignee_id,)).fetchone()
        if (not target or target['role'] != item['department'] or target['id'] == user['id']
                or (target['role'] == 'tech' and not tech_allowed(target['id']))):
            raise HTTPException(422, 'Выберите другого исполнителя своего отдела')
        db.execute('UPDATE tickets SET assignee_id=?, claimed_at=? WHERE id=?',
                   (target['id'], timestamp, ticket_id))
        note = f"{user['name']} → {target['name']} ({target['id']}). Причина: {body.reason}"
        db.execute('INSERT INTO events(ticket_id,actor_id,action,created_at,note) VALUES (?,?,?,?,?)',
                   (ticket_id, user['id'], 'transferred', timestamp, note))
        for recipient in {target['id'], item['requester_id']}:
            push.enqueue(db, ticket_id, 'transferred', recipient)
        return ticket(db, ticket_id)

@app.post('/tickets/{ticket_id}/photos', status_code=201)
def add_photos(ticket_id: int, body: AddPhotos, user=Depends(actor)):
    with connect() as db:
        visible(ticket(db, ticket_id), user)
    images = [photos.prepare(p) for p in body.photos]
    timestamp = now()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        item = ticket(db, ticket_id)
        visible(item, user)
        if item['status'] == 'closed':
            raise HTTPException(409, 'Сначала повторно откройте заявку')
        photos.add(db, ticket_id, user['id'], timestamp, images)
        db.execute('INSERT INTO events(ticket_id,actor_id,action,created_at,note) VALUES (?,?,?,?,?)',
                   (ticket_id, user['id'], 'photos_added', timestamp, f'Добавлено фото: {len(images)}'))
        return ticket(db, ticket_id)

@app.get('/tickets/{ticket_id}/photos/{photo_id}')
def get_photo(ticket_id: int, photo_id: int, user=Depends(actor)):
    with connect() as db:
        visible(ticket(db, ticket_id), user)
        row = db.execute('SELECT data FROM photos WHERE id=? AND ticket_id=?', (photo_id, ticket_id)).fetchone()
        if not row:
            raise HTTPException(404, 'Фотография не найдена')
        return {'data': base64.b64encode(row['data']).decode('ascii'), 'mime': 'image/jpeg'}

# Mount only compiled public assets, never the backend directory or its database.
WEB_DIR = Path(__file__).with_name('web')
if WEB_DIR.is_dir():
    app.mount('/', StaticFiles(directory=WEB_DIR, html=True), name='browser')
