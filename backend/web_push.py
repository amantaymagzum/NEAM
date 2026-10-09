"""Standard Web Push for browser clients. Private VAPID key stays on server."""
import base64
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization


def key_path():
    value = os.environ.get('NEAM_WEB_PUSH_KEY', '')
    return Path(value) if value else None


def public_key():
    path = key_path()
    if not path or not path.is_file():
        return None
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    raw = key.public_key().public_bytes(serialization.Encoding.X962,
                                        serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def validate_subscription(subscription):
    endpoint = subscription['endpoint']
    parts = urlsplit(endpoint)
    host = (parts.hostname or '').lower()
    # The endpoint is user input. Never send server HTTP requests to arbitrary hosts.
    allowed = (host == 'fcm.googleapis.com' or host == 'updates.push.services.mozilla.com'
               or host.endswith('.notify.windows.com') or host.endswith('.push.apple.com'))
    if (parts.scheme != 'https' or not allowed or parts.port not in (None, 443)
            or parts.username or parts.password or parts.fragment):
        raise ValueError('Неподдерживаемый адрес сервиса уведомлений')
    for name, length in [('p256dh', 65), ('auth', 16)]:
        raw = subscription['keys'][name]
        decoded = base64.b64decode(raw + '=' * (-len(raw) % 4), altchars=b'-_', validate=True)
        if len(decoded) != length or (name == 'p256dh' and decoded[0] != 4):
            raise ValueError('Некорректный ключ подписки')
    return 'web:' + hashlib.sha256(endpoint.encode()).hexdigest()


def schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS web_subscriptions (
        token TEXT PRIMARY KEY REFERENCES devices(token) ON DELETE CASCADE,
        subscription TEXT NOT NULL)''')


class UnregisteredError(Exception):
    pass


def send(job, subscription):
    from pywebpush import webpush, WebPushException
    import requests
    class NoRedirectSession(requests.Session):
        def request(self, method, url, **kwargs):
            kwargs['allow_redirects'] = False
            return super().request(method, url, **kwargs)
    if not subscription:
        raise UnregisteredError('Subscription removed')
    validate_subscription(subscription)
    titles = {'created': 'Новая заявка в NEAM', 'claimed': 'Заявка взята в работу',
              'closed': 'Заявка закрыта', 'reopened': 'Заявка открыта повторно',
              'transferred': 'Заявка передана другому исполнителю'}
    payload = json.dumps({'title': titles[job['action']], 'ticket_id': str(job['ticket_id']),
                          'recipient_id': job['user_id'], 'event_id': str(job['id'])})
    path = key_path()
    if not path:
        raise RuntimeError('NEAM_WEB_PUSH_KEY is not configured')
    with NoRedirectSession() as session:
        try:
            response = webpush(subscription_info=subscription, data=payload,
                vapid_private_key=str(path),
                vapid_claims={'sub': os.environ.get('NEAM_WEB_PUSH_SUBJECT', 'https://schools.nis.edu.kz')},
                ttl=3600, timeout=15, requests_session=session)
            if response is not None and 300 <= response.status_code < 400:
                raise RuntimeError('Push service redirect rejected')
        except WebPushException as error:
            if error.response is not None and error.response.status_code in (404, 410):
                raise UnregisteredError('Expired subscription') from error
            raise
