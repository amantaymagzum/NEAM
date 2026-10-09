"""Microsoft Entra access-token validation for NEAM (no client secret)."""
from functools import lru_cache
from uuid import UUID

import jwt
from staff_config import tech_allowed
from fastapi import HTTPException

TENANT_ID = '39db52c9-e31e-42c2-8083-75355b728de3'
API_ID = '65a9ea53-3253-4ce2-9f69-9a1f7b30e5a5'
MOBILE_ID = '796dbae8-acdf-4e16-8eab-f1ef34e52929'

@lru_cache(maxsize=2)
def key_client(version):
    suffix = '/v2.0' if version == '2.0' else ''
    return jwt.PyJWKClient(
        f'https://login.microsoftonline.com/{TENANT_ID}/discovery{suffix}/keys',
        cache_jwk_set=True, lifespan=3600, timeout=10,
    )

def validate_token(token):
    try:
        if len(token) > 32768:
            raise ValueError('Token too long')
        # Only selects one of two fixed validators; no URLs or identity are trusted here.
        version = jwt.decode(token, options={'verify_signature': False}).get('ver')
        if version not in ('1.0', '2.0'):
            raise ValueError('Unsupported token version')
        issuer = (f'https://login.microsoftonline.com/{TENANT_ID}/v2.0'
                  if version == '2.0' else f'https://sts.windows.net/{TENANT_ID}/')
        audience = API_ID if version == '2.0' else f'api://{API_ID}'
        key = key_client(version).get_signing_key_from_jwt(token)
        key_issuer = key._jwk_data.get('issuer')
        if key_issuer and key_issuer.replace('{tenantid}', TENANT_ID) != issuer:
            raise ValueError('Wrong key issuer')
        claims = jwt.decode(token, key.key, algorithms=['RS256'], audience=audience,
                            issuer=issuer, leeway=30,
                            options={'require': ['exp', 'iat', 'nbf', 'iss', 'aud', 'tid', 'oid', 'ver']})
        if claims['tid'] != TENANT_ID or claims.get('ver') != version:
            raise ValueError('Wrong tenant')
        if claims.get('azp' if version == '2.0' else 'appid') != MOBILE_ID:
            raise ValueError('Wrong client')
        UUID(claims['oid'])
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(503, 'Сервер не может получить ключи Microsoft. Проверьте интернет на сервере.') from None
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
        raise HTTPException(401, 'Сеанс недействителен или истёк. Войдите снова.',
                            headers={'WWW-Authenticate': 'Bearer'}) from None
    scopes = claims.get('scp', '')
    if not isinstance(scopes, str) or 'access_as_user' not in scopes.split():
        raise HTTPException(403, 'Нет разрешения access_as_user для NEAM API.')
    roles = claims.get('roles', [])
    if not isinstance(roles, list):
        roles = []
    user_id = f"{TENANT_ID}:{str(UUID(claims['oid']))}"
    try:
        # Tech access is controlled by the server-side allow-list. This keeps
        # separate staff accounts independent from optional Entra app-role
        # assignments while still requiring a valid signed token from this tenant.
        allowed_tech = tech_allowed(user_id)
    except (ValueError, KeyError, OSError, TypeError):
        raise HTTPException(503, 'Проверьте настройки администраторов техперсонала') from None
    role = 'it' if 'IT' in roles else 'tech' if allowed_tech else 'teacher' if 'Teacher' in roles else None
    if role is None:
        raise HTTPException(403, 'Вам не назначена роль NEAM. Обратитесь в IT-отдел.')
    name = claims.get('name')
    if not isinstance(name, str) or not name.strip():
        name = 'Сотрудник'
    return {'id': f"{TENANT_ID}:{str(UUID(claims['oid']))}", 'name': name[:250], 'role': role}
