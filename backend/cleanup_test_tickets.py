"""One-off interactive cleanup of test tickets on the NEAM server.

Run from backend: python cleanup_test_tickets.py (use the backend virtual environment).
The server can stay running. This script never deletes users or devices.
"""

import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


DB = Path(os.environ.get('NEAM_DB', Path(__file__).with_name('tickets_entra.sqlite3')))


def rows(db):
    return db.execute('''
        SELECT t.*, u.name AS requester_name
        FROM tickets AS t JOIN users AS u ON u.id = t.requester_id
        ORDER BY t.id
    ''').fetchall()


def display(items):
    for item in items:
        description = item['description'].replace('\n', ' ').replace('\r', ' ')
        if len(description) > 90:
            description = description[:87] + '...'
        print(f"NEAM-{item['id']:06d} | {item['created_at']} | "
              f"{item['status']} | {item['requester_name']} | "
              f"каб. {item['room']} | {description}")


def main():
    if not DB.is_file():
        raise SystemExit(f'База не найдена: {DB}. Ничего не удалено.')
    print(f'База: {DB.resolve()}')
    with sqlite3.connect(f'file:{DB.resolve().as_posix()}?mode=rw', uri=True, timeout=15) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        all_tickets = rows(db)
        if not all_tickets:
            print('Заявок нет. Ничего не удалено.')
            return
        print('\nЗаявки (просмотр, пока без удаления):')
        display(all_tickets)
        raw = input('\nВведите ВСЕ для очистки всей очереди или номера через запятую (Enter = отмена): ').strip()
        if not raw:
            print('Отменено.')
            return
        all_mode = raw.upper() == 'ВСЕ'
        if all_mode:
            ids = [r['id'] for r in all_tickets]
        else:
            parts = [p.strip() for p in raw.split(',')]
            if any(not re.fullmatch(r'(?:NEAM-)?\d+', p, re.I) for p in parts):
                raise SystemExit('Неверный формат номера. Ничего не удалено.')
            ids = sorted({int(re.sub(r'^NEAM-', '', p, flags=re.I)) for p in parts})
            if len(ids) > 50:
                raise SystemExit('За один раз можно удалить не более 50 заявок. Ничего не удалено.')
        found = {r['id']: r for r in all_tickets if r['id'] in ids}
        if len(found) != len(ids):
            raise SystemExit(f'Не найдены номера: {sorted(set(ids) - found.keys())}. Ничего не удалено.')
        print('\nБУДУТ УДАЛЕНЫ ТОЛЬКО ЭТИ ЗАЯВКИ:')
        display([found[i] for i in ids])
        marker = 'УДАЛИТЬ ВСЕ' if all_mode else 'УДАЛИТЬ ' + ','.join(map(str, ids))
        if input(f'Для подтверждения точно введи: {marker}\n> ').strip() != marker:
            print('Отменено.')
            return

        stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
        backup = DB.with_name(f'{DB.stem}.backup-{stamp}.sqlite3')
        # Online SQLite backup is consistent even when the web server is running.
        with sqlite3.connect(backup) as copy:
            db.backup(copy)
        print(f'Резервная копия: {backup.resolve()}')

        try:
            db.execute('BEGIN IMMEDIATE')
            current_rows = rows(db)
            current = {r['id']: r for r in current_rows if r['id'] in ids}
            if all_mode and len(current_rows) != len(ids):
                raise RuntimeError('За время просмотра появилась новая заявка. Ничего не удалено.')
            if len(current) != len(ids) or any(tuple(current[i]) != tuple(found[i]) for i in ids):
                raise RuntimeError('Выбранные заявки изменились после просмотра. Ничего не удалено.')
            # push_jobs has no foreign key; clear it explicitly before tickets.
            if all_mode:
                db.execute('DELETE FROM push_jobs')
                db.execute('DELETE FROM events')
                deleted = db.execute('DELETE FROM tickets').rowcount
            else:
                placeholders = ','.join('?' for _ in ids)
                db.execute(f'DELETE FROM push_jobs WHERE ticket_id IN ({placeholders})', ids)
                db.execute(f'DELETE FROM events WHERE ticket_id IN ({placeholders})', ids)
                deleted = db.execute(f'DELETE FROM tickets WHERE id IN ({placeholders})', ids).rowcount
            if deleted != len(ids):
                raise RuntimeError('Количество удалённых заявок не совпало; изменения отменены.')
            db.commit()
        except Exception:
            db.rollback()
            raise
        print(f'Удалено заявок: {deleted}. Пользователи и устройства не затронуты.')
        print('Номера новых заявок продолжатся дальше, без повторного использования старых.')


if __name__ == '__main__':
    main()
