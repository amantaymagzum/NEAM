"""Isolated local browser-test fixture; never invoked by app.py or deployment."""
import os
import tempfile
from pathlib import Path
import uvicorn

# Test fixtures deliberately use a disposable database and loopback only.
tmp = tempfile.TemporaryDirectory(prefix='neam-web-test-')
os.environ['NEAM_DB'] = str(Path(tmp.name) / 'test.sqlite3')
os.environ.pop('GOOGLE_APPLICATION_CREDENTIALS', None)
os.environ.pop('NEAM_WEB_PUSH_KEY', None)
import staff_config
TECH = '33333333-3333-4333-8333-333333333333'
staff_config.tech_ids = lambda: {TECH}
import app
accounts = {u: {'id': u, 'name': n, 'role': r} for u,n,r in [
    ('teacher','Учитель — тест','teacher'), ('other','Другой учитель','teacher'),
    ('it1','Макко — IT','it'), ('it2','Коллега — IT','it'),
    (TECH,'Администратор техперсонала','tech')]}
app.validate_token = lambda token: accounts[token]
with app.connect() as db:
    db.executemany('INSERT INTO users VALUES (?,?,?)', [(u['id'],u['name'],u['role']) for u in accounts.values()])
if __name__ == '__main__':
    uvicorn.run(app.app,host='127.0.0.1',port=8767,log_level='error')
