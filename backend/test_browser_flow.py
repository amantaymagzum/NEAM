"""Local UI smoke test. Run separately after building backend/web.

Only this test process replaces authentication; production app.py is unmodified.
Uses a temporary database and Playwright browser. Never uses school accounts.
"""
import importlib.util
import os
from pathlib import Path
import tempfile
import threading
import time

import httpx
import uvicorn
from playwright.sync_api import sync_playwright


BRIDGE = '''
const reply = value => Promise.resolve(JSON.stringify({ok:true,result:value}));
window.neamAuthRestore = () => reply(localStorage.getItem('signedIn') === 'yes');
window.neamAuthSignIn = () => {localStorage.setItem('signedIn','yes'); return reply(true);};
window.neamAuthToken = () => reply(localStorage.getItem('role'));
window.neamAuthSignOut = () => {localStorage.removeItem('signedIn'); return reply(true);};
window.neamPushListen = callback => {window.testPushCallback=callback;};
window.neamPushUnlisten = () => {};
window.neamPushSubscribe = () => reply(null);
window.neamPushStop = () => reply(true);
'''


def enable_accessibility(page):
    page.locator('flt-semantics-placeholder').evaluate('(element) => element.click()')


def run():
    with tempfile.TemporaryDirectory(prefix='neam-ui-') as tmp:
        os.environ['NEAM_DB'] = str(Path(tmp) / 'test.sqlite3')
        os.environ.pop('GOOGLE_APPLICATION_CREDENTIALS', None)
        os.environ.pop('NEAM_WEB_PUSH_KEY', None)
        spec = importlib.util.spec_from_file_location('neam_ui_test', Path(__file__).with_name('app.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        accounts = {
            'teacher': {'id':'teacher', 'name':'Учитель — тест', 'role':'teacher'},
            'it': {'id':'it', 'name':'IT — тест', 'role':'it'},
        }
        module.validate_token = lambda token: accounts[token]
        server = uvicorn.Server(uvicorn.Config(module.app, host='127.0.0.1', port=8767, log_level='error'))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                try:
                    if httpx.get('http://127.0.0.1:8767/health', trust_env=False).status_code == 200: break
                except httpx.HTTPError: pass
                time.sleep(.05)
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
                errors = []
                def client(role, width):
                    # The managed Linux runner exposes `en-US@posix`, which is
                    # not a valid BCP-47 tag for Flutter Web. Real browsers on
                    # Windows/iOS report a normal locale; pin one here so the
                    # UI smoke test exercises the app rather than the runner.
                    context = browser.new_context(viewport={'width':width, 'height':900}, locale='ru-RU')
                    context.route('**/neam-browser.js', lambda route: route.fulfill(body=BRIDGE, content_type='application/javascript'))
                    context.add_init_script(f"localStorage.setItem('role', '{role}');")
                    page = context.new_page()
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    page.goto('http://127.0.0.1:8767/')
                    enable_accessibility(page)
                    page.get_by_role('button', name='Войти через Microsoft').click()
                    return page
                teacher = client('teacher', 430)
                teacher.get_by_role('button', name='Новая заявка').click()
                teacher.get_by_role('textbox').nth(0).fill('204')
                teacher.get_by_role('textbox').nth(1).fill('Не работает проектор — браузерный тест')
                teacher.get_by_role('button', name='Отправить заявку').click()
                teacher.get_by_text('Не работает проектор — браузерный тест', exact=False).first.wait_for()
                teacher.screenshot(path=str(Path(tmp) / 'teacher.png'))
                it = client('it', 1280)
                it.get_by_text('Не работает проектор — браузерный тест', exact=False).first.click()
                it.get_by_role('button', name='Взять в работу').click()
                it.get_by_role('button', name='Выполнить и закрыть').click()
                # Flutter's semantics text field occasionally drops a DOM
                # `fill()` event while the route is being pushed. Typing
                # through the field is the same interaction a user performs
                # and keeps this smoke test deterministic.
                close_field = it.get_by_role('textbox')
                close_field.click()
                close_field.press_sequentially('Заменён HDMI кабель')
                it.get_by_role('button', name='Закрыть заявку').click()
                it.get_by_text('Закрыта', exact=True).first.wait_for()
                it.screenshot(path=str(Path(tmp) / 'it.png'))
                teacher.reload()
                enable_accessibility(teacher)
                teacher.get_by_text('Не работает проектор — браузерный тест', exact=False).first.wait_for()
                assert teacher.get_by_role('button', name='Войти через Microsoft').count() == 0
                data = httpx.get('http://127.0.0.1:8767/tickets', headers={'Authorization':'Bearer teacher'}, trust_env=False).json()
                assert len(data) == 1 and data[0]['status'] == 'closed'
                assert data[0]['resolution'] == 'Заменён HDMI кабель'
                teacher.get_by_role('button', name='Выйти из NEAM').click()
                teacher.get_by_role('button', name='Войти через Microsoft').wait_for()
                assert not errors, errors
                # Optional external directory for screenshots, never inside served web/.
                output = os.environ.get('NEAM_TEST_SCREENSHOTS')
                if output:
                    import shutil
                    Path(output).mkdir(parents=True, exist_ok=True)
                    for name in ('teacher.png', 'it.png'): shutil.copy(Path(tmp) / name, Path(output) / name)
                browser.close()
                print('PASS: teacher create, IT claim/close, persistence, logout, no browser errors')
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
