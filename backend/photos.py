"""Validated photos stored transactionally in SQLite, behind ticket access checks."""
import base64
import binascii
import io
import warnings

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

MAX_BYTES = 4 * 1024 * 1024
MAX_PHOTOS = 5


class PhotoInput(BaseModel):
    data: str = Field(min_length=4, max_length=((MAX_BYTES + 2) // 3) * 4)


def prepare(photo):
    try:
        raw = base64.b64decode(photo.data, validate=True)
        if len(raw) > MAX_BYTES:
            raise ValueError('size')
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as original:
                if original.format not in ('JPEG', 'PNG', 'WEBP') or original.width * original.height > 20_000_000:
                    raise ValueError('format/size')
                original.load()
                im = ImageOps.exif_transpose(original).convert('RGB')
                im.thumbnail((2000, 2000))
                output = io.BytesIO()
                # Re-encode pixels: no EXIF, location, embedded scripts or source filename.
                im.save(output, 'JPEG', quality=88)
                return output.getvalue()
    except (ValueError, binascii.Error, OSError, UnidentifiedImageError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(422, 'Фото должно быть JPEG, PNG или WebP, до 4 МБ и 20 мегапикселей') from None


def schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS photos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id INTEGER NOT NULL REFERENCES tickets(id),
        actor_id TEXT NOT NULL REFERENCES users(id),
        created_at TEXT NOT NULL, data BLOB NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS photos_ticket ON photos(ticket_id)')


def add(db, ticket_id, actor_id, timestamp, images):
    count = db.execute('SELECT count(*) FROM photos WHERE ticket_id=?', (ticket_id,)).fetchone()[0]
    if count + len(images) > MAX_PHOTOS:
        raise HTTPException(409, 'К заявке можно прикрепить максимум 5 фотографий')
    db.executemany('INSERT INTO photos(ticket_id,actor_id,created_at,data) VALUES (?,?,?,?)',
                   [(ticket_id, actor_id, timestamp, data) for data in images])
