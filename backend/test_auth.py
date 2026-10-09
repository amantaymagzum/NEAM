import importlib.util
import time
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient
import auth

@pytest.fixture
def signer(monkeypatch):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key = SimpleNamespace(key=private.public_key(), _jwk_data={})
    monkeypatch.setattr(auth, 'key_client', lambda version:
                        SimpleNamespace(get_signing_key_from_jwt=lambda token: key))
    def issue(version='2.0', **changes):
        now = int(time.time())
        claims = {'ver': version, 'tid': auth.TENANT_ID,
                  'oid': '11111111-1111-4111-8111-111111111111', 'name': 'Учитель',
                  'iss': f'https://login.microsoftonline.com/{auth.TENANT_ID}/v2.0',
                  'aud': auth.API_ID, 'azp': auth.MOBILE_ID,
                  'iat': now, 'nbf': now, 'exp': now+3600,
                  'scp': 'access_as_user', 'roles': ['Teacher']}
        if version == '1.0':
            claims.update(iss=f'https://sts.windows.net/{auth.TENANT_ID}/',
                          aud=f'api://{auth.API_ID}', appid=auth.MOBILE_ID)
            del claims['azp']
        claims.update(changes)
        return jwt.encode(claims, private, algorithm='RS256', headers={'kid': 'test'})
    return issue

@pytest.mark.parametrize('version', ['1.0', '2.0'])
def test_both_token_versions_and_it_priority(signer, version):
    assert auth.validate_token(signer(version))['role'] == 'teacher'
    assert auth.validate_token(signer(version, roles=['Teacher', 'IT']))['role'] == 'it'

@pytest.mark.parametrize('changes,status', [
    ({'aud': auth.MOBILE_ID}, 401), ({'tid': 'foreign'}, 401),
    ({'iss': 'https://foreign.example'}, 401), ({'azp': 'foreign'}, 401),
    ({'exp': 1}, 401), ({'nbf': int(time.time()) + 5000}, 401),
    ({'oid': 'not-a-uuid'}, 401), ({'scp': ''}, 403),
    ({'roles': []}, 403), ({'roles': ['GlobalAdministrator']}, 403),
    ({'roles': 'IT'}, 403),
])
def test_reject_invalid_identity_or_permissions(signer, changes, status):
    with pytest.raises(HTTPException) as e:
        auth.validate_token(signer(**changes))
    assert e.value.status_code == status

def test_forged_signature_rejected(signer):
    claims = jwt.decode(signer(), options={'verify_signature': False})
    attacker = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = jwt.encode(claims, attacker, algorithm='RS256', headers={'kid': 'test'})
    with pytest.raises(HTTPException) as e:
        auth.validate_token(forged)
    assert e.value.status_code == 401

def test_signed_login_and_ticket_cycle(signer, tmp_path, monkeypatch):
    monkeypatch.delenv('GOOGLE_APPLICATION_CREDENTIALS', raising=False)
    monkeypatch.setenv('NEAM_DB', str(tmp_path / 'corporate.sqlite3'))
    spec = importlib.util.spec_from_file_location('corporate_test', Path(__file__).with_name('app.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    teacher = {'Authorization': f'Bearer {signer()}'}
    it = {'Authorization': 'Bearer ' + signer(
        oid='22222222-2222-4222-8222-222222222222', name='Макко', roles=['IT', 'Teacher'])}
    with TestClient(module.app) as client:
        assert client.get('/me', headers=teacher).json()['role'] == 'teacher'
        item = client.post('/tickets', headers=teacher,
                           json={'room': '204', 'description': 'Не работает проектор'}).json()
        assert client.get('/stats', headers=teacher).status_code == 403
        assert client.post(f"/tickets/{item['id']}/claim", headers=it).status_code == 200
        assert client.post(f"/tickets/{item['id']}/close", headers=it,
                           json={'resolution': 'Заменён кабель'}).status_code == 200
        assert client.get('/stats', headers=it).json()[0]['closed'] == 1
        assert client.get('/tickets', headers=teacher).json()[0]['status'] == 'closed'
        revoked = {'Authorization': 'Bearer ' + signer(
            oid='22222222-2222-4222-8222-222222222222', roles=[])}
        assert client.get('/stats', headers=revoked).status_code == 403
