import base64
import importlib.util
import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
import auth
import migrations
import staff_config
from test_auth import signer

TECH = '33333333-3333-4333-8333-333333333333'
TECH2 = '44444444-4444-4444-8444-444444444444'

@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.delenv('GOOGLE_APPLICATION_CREDENTIALS', raising=False)
    monkeypatch.delenv('NEAM_WEB_PUSH_KEY', raising=False)
    monkeypatch.setenv('NEAM_DB', str(tmp_path / 'tickets.sqlite3'))
    monkeypatch.setattr(staff_config, 'tech_ids', lambda: {TECH, TECH2})
    spec = importlib.util.spec_from_file_location('updated_app', Path(__file__).with_name('app.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    identities = {name: {'id': name, 'name': name, 'role': role} for name, role in
                  [('teacher','teacher'), ('other','teacher'), ('it1','it'), ('it2','it'), (TECH,'tech'), (TECH2,'tech')]}
    with module.connect() as db:
        db.executemany('INSERT INTO users VALUES (?,?,?)', [(u['id'],u['name'],u['role']) for u in identities.values()])
    monkeypatch.setattr(module, 'validate_token', lambda value: identities[value])
    with TestClient(module.app) as client:
        yield client, module

def h(user):
    return {'Authorization': 'Bearer '+user}

def create(client, department='it', photos=None):
    response = client.post('/tickets', headers=h('teacher'), json={
        'room':'204', 'description':'Нужна помощь', 'department': department, 'photos': photos or []})
    assert response.status_code == 201, response.text
    return response.json()['id']

def png():
    buffer = io.BytesIO()
    Image.new('RGB', (30,20), 'yellow').save(buffer, 'PNG')
    return {'data': base64.b64encode(buffer.getvalue()).decode()}

def test_departments_and_push_isolation(desk):
    c,m=desk
    for u in ['teacher','it1',TECH]:
        c.post('/devices/register', headers=h(u), json={'token':u+'x'*40})
    tid=create(c,'tech')
    assert c.get('/tickets', headers=h('it1')).json() == []
    assert c.get(f'/tickets/{tid}', headers=h('it1')).status_code == 403
    assert c.post(f'/tickets/{tid}/claim', headers=h('it1')).status_code == 403
    assert c.post(f'/tickets/{tid}/claim', headers=h(TECH)).status_code == 200
    assert c.post(f'/tickets/{tid}/close', headers=h(TECH), json={'resolution':'Готово'}).status_code == 200
    assert c.get('/stats', headers=h(TECH)).json()[0]['closed'] == 1
    with m.connect() as db:
        assert {r[0] for r in db.execute("SELECT user_id FROM push_jobs WHERE action='created'")} == {TECH}
    assert {u['id'] for u in c.get('/staff', headers=h('it1')).json()} == {'it1','it2'}
    assert c.get('/staff', headers=h('teacher')).status_code == 403

def test_reopen_keeps_history_photos_and_unique_number(desk):
    c,m=desk;tid=create(c,photos=[png()])
    c.post(f'/tickets/{tid}/claim', headers=h('it1'))
    c.post(f'/tickets/{tid}/close', headers=h('it1'),json={'resolution':'Первое решение'})
    assert c.post(f'/tickets/{tid}/reopen',headers=h('other'),json={'reason':'Ещё сломано'}).status_code==403
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:c.post(f'/tickets/{tid}/reopen',headers=h('teacher'),json={'reason':'Снова не работает'}), range(2)))
    assert sorted(r.status_code for r in results)==[200,409]
    t=c.get(f'/tickets/{tid}',headers=h('teacher')).json()
    assert t['status']=='new' and t['assignee_id'] is None and t['closed_at'] is None
    assert t['number']=='NEAM-000001' and len(t['photos'])==1
    assert [e['action'] for e in t['history']]==['created','claimed','closed','reopened']
    assert t['history'][2]['note']=='Первое решение'
    assert sum(s['closed'] for s in c.get('/stats',headers=h('it1')).json())==0
    c.post(f'/tickets/{tid}/claim',headers=h('it2'))
    c.post(f'/tickets/{tid}/close',headers=h('it2'),json={'resolution':'Доделано'})
    assert sum(s['closed'] for s in c.get('/stats',headers=h('it1')).json())==1

def test_transfer_owner_target_department_and_concurrency(desk):
    c,m=desk;tid=create(c)
    c.post(f'/tickets/{tid}/claim',headers=h('it1'))
    for target in ['teacher',TECH,'it1','missing']:
        assert c.post(f'/tickets/{tid}/transfer',headers=h('it1'),json={'assignee_id':target,'reason':'Нет возможности'}).status_code==422
    assert c.post(f'/tickets/{tid}/transfer',headers=h('it2'),json={'assignee_id':'it1','reason':'Нет возможности'}).status_code==403
    with ThreadPoolExecutor(2) as pool:
        rs=list(pool.map(lambda _:c.post(f'/tickets/{tid}/transfer',headers=h('it1'),json={'assignee_id':'it2','reason':'Нет возможности'}),range(2)))
    assert sorted(r.status_code for r in rs)==[200,403]
    assert c.post(f'/tickets/{tid}/close',headers=h('it1'),json={'resolution':'Готово'}).status_code==403
    assert c.post(f'/tickets/{tid}/close',headers=h('it2'),json={'resolution':'Готово'}).status_code==200
    t=c.get(f'/tickets/{tid}',headers=h('teacher')).json()
    assert t['assignee_id']=='it2' and 'it1 → it2' in t['history'][2]['note']

def test_photos_validation_access_and_atomic_creation(desk):
    c,m=desk;tid=create(c,photos=[png()]);pid=c.get(f'/tickets/{tid}',headers=h('teacher')).json()['photos'][0]['id']
    url=f'/tickets/{tid}/photos/{pid}'
    for user in ['other',TECH]:
        assert c.get(url,headers=h(user)).status_code==403
    assert c.get(url).status_code==401
    data=c.get(url,headers=h('teacher')).json()
    assert data['mime']=='image/jpeg' and base64.b64decode(data['data']).startswith(b'\xff\xd8')
    assert c.get(f'/tickets/{tid}/photos/999',headers=h('it1')).status_code==404
    invalid={'room':'1','description':'Не работает','photos':[{'data':base64.b64encode(b'<svg/>').decode()}]}
    assert c.post('/tickets',headers=h('teacher'),json=invalid).status_code==422
    assert len(c.get('/tickets',headers=h('teacher')).json())==1
    assert c.post(f'/tickets/{tid}/photos',headers=h('other'),json={'photos':[png()]}).status_code==403
    assert c.post(f'/tickets/{tid}/photos',headers=h('it1'),json={'photos':[png()]*4}).status_code==201
    assert c.post(f'/tickets/{tid}/photos',headers=h('teacher'),json={'photos':[png()]}).status_code==409
    assert c.post('/tickets',headers=h('teacher'),json={**invalid,'photos':[png()]*6}).status_code==422
    c.post(f'/tickets/{tid}/claim',headers=h('it1'))
    c.post(f'/tickets/{tid}/close',headers=h('it1'),json={'resolution':'Готово'})
    assert c.post(f'/tickets/{tid}/photos',headers=h('teacher'),json={'photos':[png()]}).status_code==409

def test_old_database_migration_keeps_relations_and_counter(tmp_path):
    path=tmp_path/'old.sqlite3'
    with sqlite3.connect(path) as db:
        db.executescript("""
        CREATE TABLE users(id TEXT PRIMARY KEY,name TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('teacher','it')));
        CREATE TABLE tickets(id INTEGER PRIMARY KEY AUTOINCREMENT,requester_id TEXT REFERENCES users(id),assignee_id TEXT REFERENCES users(id));
        CREATE TABLE events(id INTEGER PRIMARY KEY,ticket_id INTEGER REFERENCES tickets(id),actor_id TEXT REFERENCES users(id));
        CREATE TABLE devices(token TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id));
        INSERT INTO users VALUES ('t','Учитель','teacher'),('i','IT','it');
        INSERT INTO tickets VALUES (77,'t','i');
        INSERT INTO events VALUES (1,77,'i');
        INSERT INTO devices VALUES ('token','t');
        """)
    migrations.migrate(path);migrations.migrate(path)
    with sqlite3.connect(path) as db:
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert db.execute('SELECT department FROM tickets').fetchone()[0]=='it'
        db.execute("INSERT INTO users VALUES ('tech','Техперсонал','tech')")
        assert db.execute("INSERT INTO tickets(requester_id) VALUES ('t')").lastrowid==78
        assert db.execute('SELECT actor_id FROM events').fetchone()[0]=='i'
        assert db.execute('SELECT user_id FROM devices').fetchone()[0]=='t'

def test_tech_requires_signed_role_and_allowlist(signer, monkeypatch):
    monkeypatch.setattr(staff_config,'tech_ids',lambda:{TECH})
    assert auth.validate_token(signer(oid=TECH,roles=['Teacher']))['role']=='tech'
    assert auth.validate_token(signer(oid=TECH,roles=['IT','Teacher']))['role']=='it'
    assert auth.validate_token(signer(oid=TECH2,roles=['Teacher']))['role']=='tech'
    from fastapi import HTTPException
    with pytest.raises(HTTPException): auth.validate_token(signer(oid=TECH2,roles=['Tech']))

def test_max_three_admins(tmp_path,monkeypatch):
    path=tmp_path/'staff.json';monkeypatch.setenv('NEAM_STAFF_CONFIG',str(path))
    path.write_text(json.dumps({'tech_admin_object_ids':[TECH,TECH2]}))
    assert len(staff_config.tech_ids())==2
    path.write_text(json.dumps({'tech_admin_object_ids':[TECH]*4}))
    with pytest.raises(ValueError):staff_config.tech_ids()


def test_photo_limit_is_atomic(desk):
    c,m=desk;tid=create(c,photos=[png()]*4)
    with ThreadPoolExecutor(2) as pool:
        rs=list(pool.map(lambda _:c.post(f'/tickets/{tid}/photos',headers=h('teacher'),json={'photos':[png()]}),range(2)))
    assert sorted(r.status_code for r in rs)==[201,409]
    assert len(c.get(f'/tickets/{tid}',headers=h('teacher')).json()['photos'])==5

def test_upload_body_bound_before_json_parse(desk):
    c,m=desk
    response=c.post('/tickets',headers={**h('teacher'),'Content-Type':'application/json'},content=b'x'*(29*1024*1024+1))
    assert response.status_code==413
