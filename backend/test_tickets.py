"""Run: python -m pip install pytest httpx; python -m pytest -q"""
import importlib.util
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3

import pytest
from fastapi.testclient import TestClient

@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.delenv('GOOGLE_APPLICATION_CREDENTIALS', raising=False)
    monkeypatch.setenv('NEAM_DB', str(tmp_path / 'tickets.sqlite3'))
    spec = importlib.util.spec_from_file_location('neam_test_app', Path(__file__).with_name('app.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    users = [(u, u, 'it' if u.startswith(('makko', 'it_')) else 'teacher')
             for u in ['teacher_demo', 'teacher_2', 'makko_demo', 'it_2']]
    with module.connect() as db:
        db.executemany('INSERT INTO users VALUES (?,?,?)', users)
    identities = {u[0]: dict(zip(['id', 'name', 'role'], u)) for u in users}
    monkeypatch.setattr(module, 'validate_token', lambda token: identities[token])
    with TestClient(module.app) as client:
        yield client

def h(user):
    return {'Authorization': f'Bearer {user}'}

def new(api):
    result = api.post('/tickets', headers=h('teacher_demo'), json={'room': '204', 'description': 'Не работает проектор'})
    assert result.status_code == 201, result.text
    return result.json()

def test_full_cycle_and_history(api):
    t = new(api)
    assert t['number'] == 'NEAM-000001'
    assert t['status'] == 'new'
    assert api.post(f"/tickets/{t['id']}/claim", headers=h('makko_demo')).status_code == 200
    assert api.post(f"/tickets/{t['id']}/close", headers=h('makko_demo'), json={'resolution': 'Заменён HDMI кабель'}).status_code == 200
    detail = api.get(f"/tickets/{t['id']}", headers=h('teacher_demo')).json()
    assert detail['status'] == 'closed'
    assert detail['assignee_id'] == 'makko_demo'
    assert [e['action'] for e in detail['history']] == ['created', 'claimed', 'closed']
    stats = {s['id']: s for s in api.get('/stats', headers=h('makko_demo')).json()}
    assert stats['makko_demo']['closed'] == 1
    assert stats['it_2']['closed'] == 0
    with sqlite3.connect(os.environ['NEAM_DB']) as db:
        assert db.execute('SELECT resolution FROM tickets').fetchone()[0] == 'Заменён HDMI кабель'

def test_teacher_access_is_scoped(api):
    t = new(api)
    assert api.get('/tickets', headers=h('teacher_2')).json() == []
    assert api.get(f"/tickets/{t['id']}", headers=h('teacher_2')).status_code == 403
    assert api.post(f"/tickets/{t['id']}/claim", headers=h('teacher_demo')).status_code == 403
    assert api.get('/stats', headers=h('teacher_demo')).status_code == 403
    assert api.get('/tickets').status_code == 401

def test_two_staff_cannot_claim_same_ticket(api):
    t = new(api)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda user: api.post(f"/tickets/{t['id']}/claim", headers=h(user)), ['makko_demo', 'it_2']))
    assert sorted(r.status_code for r in results) == [200, 409]
    detail = api.get(f"/tickets/{t['id']}", headers=h('makko_demo')).json()
    assert sum(e['action'] == 'claimed' for e in detail['history']) == 1

def test_closure_only_owner_and_count_once(api):
    t = new(api)
    api.post(f"/tickets/{t['id']}/claim", headers=h('makko_demo'))
    assert api.post(f"/tickets/{t['id']}/close", headers=h('it_2'), json={'resolution': 'Сделано'}).status_code == 403
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: api.post(f"/tickets/{t['id']}/close", headers=h('makko_demo'), json={'resolution': 'Сделано'}), range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    stats = api.get('/stats', headers=h('makko_demo')).json()
    assert sum(s['closed'] for s in stats) == 1

def test_blank_fields_rejected(api):
    for fields in [{'room': ' ', 'description': 'Есть проблема'}, {'room': '204', 'description': '     '}]:
        assert api.post('/tickets', headers=h('teacher_demo'), json=fields).status_code == 422
    t = new(api)
    api.post(f"/tickets/{t['id']}/claim", headers=h('makko_demo'))
    assert api.post(f"/tickets/{t['id']}/close", headers=h('makko_demo'), json={'resolution': '   '}).status_code == 422

def test_sequential_numbers(api):
    assert new(api)['number'] != new(api)['number']

def test_demo_disabled_even_with_old_environment(api, monkeypatch):
    monkeypatch.setenv('NEAM_DEMO', '1')
    assert api.get('/demo/users').status_code == 404
    assert api.get('/tickets', headers={'X-Demo-User': 'makko_demo'}).status_code == 401
