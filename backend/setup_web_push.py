"""Create a persistent VAPID key once; never overwrite an existing key."""
import os
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

path = Path(os.environ.get('NEAM_WEB_PUSH_KEY', r'C:\NEAM-secrets\web-push.pem'))
if path.is_file():
    print(f'Ключ уже существует: {path}. Он сохранён без изменений.')
else:
    path.parent.mkdir(parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as file:
        file.write(key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    print(f'Создан ключ Web Push: {path}. Храните его вместе с резервными копиями сервера.')
