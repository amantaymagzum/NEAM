"""Transactional migration from 0.5; never replaces an existing database."""
import sqlite3


def migrate(path):
    db = sqlite3.connect(path, timeout=15)
    try:
        # SQLite cannot ALTER a CHECK constraint. Rebuild only users, with FKs
        # temporarily disabled on this connection and checked before commit.
        db.execute('PRAGMA foreign_keys=OFF')
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()
        if row and "'tech'" not in row[0]:
            db.execute("""CREATE TABLE users_v06 (
                id TEXT PRIMARY KEY, name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('teacher','it','tech')))""")
            db.execute('INSERT INTO users_v06 SELECT id,name,role FROM users')
            db.execute('DROP TABLE users')
            db.execute('ALTER TABLE users_v06 RENAME TO users')
        columns = {row[1] for row in db.execute('PRAGMA table_info(tickets)')}
        if columns and 'department' not in columns:
            db.execute("ALTER TABLE tickets ADD COLUMN department TEXT NOT NULL DEFAULT 'it' CHECK(department IN ('it','tech'))")
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('Нарушены связи базы данных; миграция отменена')
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
