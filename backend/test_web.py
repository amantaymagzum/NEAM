import base64
import sqlite3
import os

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

from test_tickets import api, h, new
from test_push import db
import push


@pytest.fixture
def subscription(tmp_path, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    path = tmp_path / 'web-push.pem'
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    monkeypatch.setenv('NEAM_WEB_PUSH_KEY', str(path))
    raw = key.public_key().public_bytes(serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint)
    b64 = lambda value: base64.urlsafe_b64encode(value).decode().rstrip('=')
    return {'endpoint': 'https://fcm.googleapis.com/fcm/send/test-browser',
            'keys': {'p256dh': b64(raw), 'auth': b64(b'0123456789abcdef')}}


def test_browser_subscription_auth_and_outbox(api, subscription):
    assert api.post('/devices/web/register', json=subscription).status_code == 401
    result = api.post('/devices/web/register', headers=h('makko_demo'), json=subscription)
    assert result.status_code == 200
    token = result.json()['token']
    assert token.startswith('web:')
    new(api)
    sent = []
    assert push.dispatch_one(db, sent.append)
    assert sent[0]['subscription'] == subscription
    assert sent[0]['user_id'] == 'makko_demo'
    assert sent[0]['action'] == 'created'
    assert api.post('/devices/register', headers=h('teacher_2'), json={'token': token}).status_code == 400


@pytest.mark.parametrize('endpoint', [
    'http://fcm.googleapis.com/fcm/send/x', 'https://127.0.0.1:8000/private',
    'https://169.254.169.254/private', 'https://fcm.googleapis.com.evil.example/x',
    'https://fcm.googleapis.com:8443/x', 'https://user@fcm.googleapis.com/x',
])
def test_no_arbitrary_server_requests(api, subscription, endpoint):
    subscription['endpoint'] = endpoint
    assert api.post('/devices/web/register', headers=h('makko_demo'), json=subscription).status_code in (400, 422)


def test_browser_rebind_old_logout_and_future_delivery(api, subscription):
    token = api.post('/devices/web/register', headers=h('makko_demo'), json=subscription).json()['token']
    new(api)
    api.post('/devices/web/register', headers=h('teacher_2'), json=subscription)
    api.post('/devices/unregister', headers=h('makko_demo'), json={'token': token})
    sent = []
    push.dispatch_one(db, sent.append)
    assert sent == []
    with db() as conn:
        assert conn.execute('SELECT user_id FROM devices WHERE token=?', (token,)).fetchone()[0] == 'teacher_2'
        assert conn.execute('SELECT count(*) FROM web_subscriptions').fetchone()[0] == 1
    api.post('/devices/unregister', headers=h('teacher_2'), json={'token': token})
    with db() as conn:
        assert conn.execute('SELECT count(*) FROM web_subscriptions').fetchone()[0] == 0


def test_public_config_contains_only_public_key(api, subscription):
    response = api.get('/browser-config')
    assert list(response.json()) == ['web_push_public_key']
    assert len(response.json()['web_push_public_key']) == 87
    assert response.headers['cache-control'] == 'no-store'


def test_backend_files_not_public(api):
    for path in ['/app.py', '/tickets_entra.sqlite3', '/../auth.py', '/web-push.pem']:
        assert api.get(path).status_code == 404
