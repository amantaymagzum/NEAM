"""Install the ready NEAM web frontend and API into an existing backend folder."""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

PRODUCTION = ['app.py','auth.py','body_limit.py','migrations.py','photos.py',
              'push.py','web_push.py','staff_config.py','configure_tech.py',
              'staff.example.json','requirements.txt']


def working_python(backend):
    """Return a usable VM Python, repairing a venv copied from another host."""
    venv_dir = backend / '.venv'
    candidate = venv_dir / 'Scripts' / 'python.exe'
    probe = subprocess.run([str(candidate), '--version'], cwd=backend,
                           capture_output=True, text=True) if candidate.is_file() else None
    if probe and probe.returncode == 0:
        return candidate
    if candidate.exists():
        broken = backend.parent / (backend.name + '_venv_before_web_061_' +
                                   datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        print('Существующее .venv не запускается; сохраняем его как:', broken)
        shutil.move(str(venv_dir), str(broken))
    base = Path(sys.executable).resolve()
    print('Создаём новое виртуальное окружение на этой виртуалке из:', base)
    subprocess.run([str(base), '-m', 'venv', str(venv_dir)], cwd=backend, check=True)
    candidate = venv_dir / 'Scripts' / 'python.exe'
    if not candidate.is_file():
        raise RuntimeError('Python не смог создать .venv на виртуалке.')
    return candidate

def main():
    source = Path(__file__).resolve().parent
    print('NEAM WEB 0.6.1 — готовая веб-версия. Flutter не нужен.\n')
    print('Сначала остановите сервер NEAM: Ctrl+C в его окне.')
    if input('Сервер остановлен? Введите YES: ').strip().upper() != 'YES':
        print('Установка отменена.'); return
    raw = input('Путь к РАБОЧЕЙ папке backend на виртуалке [C:\\Projects\\neam\\backend]: ').strip().strip('"')
    backend = Path(raw or r'C:\Projects\neam\backend').resolve()
    target = backend.parent
    python = backend / '.venv' / 'Scripts' / 'python.exe'
    source_backend = source / 'backend'
    if backend == source_backend or backend == source:
        raise RuntimeError('Распакуйте обновление отдельно от рабочей папки backend и повторите запуск.')
    if not (backend/'app.py').is_file():
        raise RuntimeError('Не найден app.py внутри указанной папки backend.')
    for name in PRODUCTION:
        if not (source_backend/name).is_file():raise RuntimeError('В архиве не хватает файла '+name)
    if not (source_backend/'web'/'neam.js').is_file():raise RuntimeError('Готовые веб-файлы не найдены. Распакуйте весь архив.')
    backup = backend.parent / (backend.name + '_before_web_061_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    print('Создаём резервную копию:',backup)
    shutil.copytree(backend,backup,ignore=shutil.ignore_patterns('.venv','__pycache__','.pytest_cache'))
    python = working_python(backend)
    custom = os.environ.get('NEAM_DB')
    if custom:
        custom_path=Path(custom)
        if not custom_path.is_absolute():custom_path=backend/custom_path
        if custom_path.is_file():
            with sqlite3.connect(custom_path) as old, sqlite3.connect(backup/'custom_database.sqlite3') as new:
                old.backup(new)
            (backup/'custom_database_path.txt').write_text(str(custom_path),encoding='utf-8')
    print('Устанавливаем зависимости сервера…')
    subprocess.run([str(python),'-m','pip','install','-r',str(source/'backend'/'requirements.txt')],check=True)
    print('Обновляем API и готовую веб-версию…')
    for name in PRODUCTION:shutil.copy2(source_backend/name,backend/name)
    shutil.copytree(source_backend/'web',backend/'web',dirs_exist_ok=True)
    # Test import against a temporary database. The working database is migrated
    # only on the next real server start, so it is not touched by this check.
    with tempfile.TemporaryDirectory(prefix='neam-install-check-') as tmp:
        env=os.environ.copy();env['NEAM_DB']=str(Path(tmp)/'check.sqlite3')
        result=subprocess.run([str(python),'-c','import app; print(app.app.version)'],
                              cwd=backend,env=env,capture_output=True,text=True)
        if result.returncode:
            print(result.stderr)
            raise RuntimeError('Проверка запуска не прошла. Сервер не запускайте. Резервная копия: '+str(backup))
    print('\nУстановлено: веб 0.6.1 и API 0.6.1.')
    print('1. Запустите сервер своей ПРЕЖНЕЙ командой HTTPS.')
    print('2. Откройте сайт и нажмите Ctrl+F5.')
    print('3. Внизу должно быть: NEAM · Веб 0.6.1 / Сервер 0.6.1.')
    print('База, staff.json, сертификаты и start_*.cmd сохранены.')
    print('Резервная копия:',backup)
    print('Техперсонал подключается отдельно: configure_tech.py и роль Tech в Entra.')

if __name__ == '__main__':
    try: main()
    except Exception as error:
        print('\nОШИБКА:',error)
        print('Не удаляйте резервную копию. Сохраните текст ошибки.')
        sys.exit(1)
