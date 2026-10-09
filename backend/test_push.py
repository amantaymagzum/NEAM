from contextlib import contextmanager
import os
import sqlite3

from test_tickets import api, h, new
import push

@contextmanager
def db():
    connection = sqlite3.connect(os.environ['NEAM_DB'])
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()

def register(api, user, token):
    return api.post('/devices/register', headers=h(user), json={'token': token})

def test_push_recipients_and_closed_once(api):
    for u in ['teacher_demo', 'teacher_2', 'makko_demo', 'it_2']:
        assert register(api, u, u * 10).status_code == 200
    t = new(api)
    api.post(f"/tickets/{t['id']}/claim", headers=h('makko_demo'))
    for _ in range(2):
        api.post(f"/tickets/{t['id']}/close", headers=h('makko_demo'), json={'resolution': 'Исправлено'})
    sent = []
    while push.dispatch_one(db, sent.append):
        pass
    assert [(j['user_id'], j['action']) for j in sent] == [
        ('makko_demo', 'created'), ('it_2', 'created'),
        ('teacher_demo', 'claimed'), ('teacher_demo', 'closed')]

def test_offline_sender_retries_without_losing_ticket(api):
    register(api, 'makko_demo', 'device-token-makko-demo')
    t = new(api)
    def offline(job):
        raise ConnectionError('offline')
    assert push.dispatch_one(db, offline)
    assert api.get('/tickets', headers=h('teacher_demo')).json()[0]['id'] == t['id']
    with db() as c:
        row = c.execute('SELECT * FROM push_jobs').fetchone()
        assert row['state'] == 'pending' and row['attempts'] == 1
        c.execute('UPDATE push_jobs SET next_attempt=0')
    sent = []
    assert push.dispatch_one(db, sent.append)
    assert len(sent) == 1

def test_rebinding_and_logout_cancel_pending_delivery(api):
    token = 'shared-device-token-12345'
    register(api, 'makko_demo', token)
    new(api)
    register(api, 'teacher_2', token)
    sent = []
    push.dispatch_one(db, sent.append)
    assert sent == []
    # An old account cannot unregister the new owner's binding.
    api.post('/devices/unregister', headers=h('makko_demo'), json={'token': token})
    with db() as c:
        assert c.execute('SELECT user_id FROM devices').fetchone()[0] == 'teacher_2'
    register(api, 'makko_demo', token)
    new(api)
    api.post('/devices/unregister', headers=h('makko_demo'), json={'token': token})
    push.dispatch_one(db, sent.append)
    assert sent == []

def test_registration_requires_login_and_invalid_token_pruned(api):
    token = 'expired-device-token-12345'
    assert api.post('/devices/register', json={'token': token}).status_code == 401
    register(api, 'makko_demo', token)
    new(api)
    class UnregisteredError(Exception):
        pass
    def invalid(job):
        raise UnregisteredError()
    push.dispatch_one(db, invalid)
    with db() as c:
        assert c.execute('SELECT count(*) FROM devices').fetchone()[0] == 0
        assert c.execute('SELECT state FROM push_jobs').fetchone()[0] == 'failed'
