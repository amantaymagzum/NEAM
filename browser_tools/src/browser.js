import { PublicClientApplication, InteractionRequiredAuthError } from '@azure/msal-browser';

const scopes = ['api://65a9ea53-3253-4ce2-9f69-9a1f7b30e5a5/access_as_user'];
const msal = new PublicClientApplication({
  auth: {
    clientId: '796dbae8-acdf-4e16-8eab-f1ef34e52929',
    authority: 'https://login.microsoftonline.com/39db52c9-e31e-42c2-8083-75355b728de3',
    redirectUri: `${location.origin}/auth-redirect.html`,
    navigateToLoginRequestUrl: false,
  },
  cache: { cacheLocation: 'localStorage' },
});
const initialized = msal.initialize();
// Attach a handler now; the result is still surfaced by every auth operation.
initialized.catch(() => {});
let closed = false;
let account = null;
const explain = (e) => {
  if (e instanceof InteractionRequiredAuthError) return 'Microsoft просит повторный вход. Выйдите из NEAM и войдите снова.';
  if (e?.errorCode === 'user_cancelled') return 'Вход отменён';
  if (e?.errorCode === 'popup_window_error') return 'Разрешите всплывающее окно входа для NEAM и попробуйте снова.';
  if (!window.isSecureContext) return 'Браузер не доверяет HTTPS-сертификату NEAM. Обратитесь в IT-отдел.';
  return e?.message || 'Не удалось выполнить действие. Проверьте подключение.';
};
const reply = async (action) => {
  try { return JSON.stringify({ok: true, result: await action()}); }
  catch (e) { return JSON.stringify({ok: false, error: explain(e)}); }
};
window.neamAuthRestore = () => reply(async () => {
  await initialized;
  closed = false;
  account = msal.getActiveAccount();
  // A single remembered account is safe to select; never guess among several.
  if (!account && msal.getAllAccounts().length === 1) account = msal.getAllAccounts()[0];
  if (!account) return false;
  msal.setActiveAccount(account);
  try { await msal.acquireTokenSilent({scopes, account}); return true; }
  catch (e) { if (e instanceof InteractionRequiredAuthError) return false; throw e; }
});
window.neamAuthSignIn = () => reply(async () => {
  await initialized;
  closed = false;
  const response = await msal.loginPopup({scopes, prompt: 'select_account'});
  account = response.account;
  msal.setActiveAccount(account);
  return true;
});
window.neamAuthToken = (force) => reply(async () => {
  await initialized;
  if (closed || !account) throw new Error('Войдите снова');
  const result = await msal.acquireTokenSilent({scopes, account, forceRefresh: force});
  if (closed) throw new Error('Сеанс завершён');
  return result.accessToken;
});
window.neamAuthSignOut = () => reply(async () => {
  closed = true;
  await initialized;
  await msal.clearCache();
  msal.setActiveAccount(null);
  account = null;
  return true;
});

let listener = null;
let pending = null;
let swReady = null;
let configReady = null;
const supported = () => window.isSecureContext && 'serviceWorker' in navigator &&
  'PushManager' in window && 'Notification' in window;
if (supported()) {
  swReady = navigator.serviceWorker.register('/neam-sw.js', {updateViaCache: 'none'})
    .then(() => navigator.serviceWorker.ready);
  swReady.catch(() => {});
  configReady = fetch('/browser-config', {cache: 'no-store'})
    .then(r => {if (!r.ok) throw new Error('Не удалось загрузить настройки уведомлений'); return r.json();});
  configReady.catch(() => {});
  navigator.serviceWorker.addEventListener('message', event => {
    if (event.data?.type !== 'neam-ticket') return;
    if (listener) listener(JSON.stringify(event.data));
    else if (event.data.clicked) pending = event.data;
  });
}
window.neamPushListen = (callback) => {
  listener = callback;
  const params = new URLSearchParams(location.search);
  if (params.has('ticket') && params.has('recipient')) {
    pending = {clicked: true, ticket_id: params.get('ticket'), recipient_id: params.get('recipient')};
    history.replaceState(null, '', '/');
  }
  if (pending) { callback(JSON.stringify(pending)); pending = null; }
};
window.neamPushUnlisten = () => { listener = null; pending = null; };
window.neamPushSubscribe = (request) => {
  // Ask on the user's click, before awaiting network or service worker readiness.
  const permission = request && supported() && Notification.permission === 'default'
    ? Notification.requestPermission() : Promise.resolve(supported() ? Notification.permission : 'unsupported');
  return reply(async () => {
    const status = await permission;
    if (status !== 'granted') {
      if (!request) return null;
      throw new Error(status === 'unsupported'
        ? 'Уведомления недоступны. Нужен доверенный HTTPS; на iPhone добавьте NEAM на экран «Домой» (iOS 16.4+).'
        : 'Разрешите уведомления NEAM в настройках браузера.');
    }
    const [registration, config] = await Promise.all([swReady, configReady]);
    if (!config.web_push_public_key) throw new Error('Web Push ещё не настроен на сервере. Обратитесь в IT-отдел.');
    let sub = await registration.pushManager.getSubscription();
    if (!sub) {
      const raw = config.web_push_public_key.replace(/-/g, '+').replace(/_/g, '/');
      const key = Uint8Array.from(atob(raw.padEnd(Math.ceil(raw.length / 4) * 4, '=')), c => c.charCodeAt(0));
      sub = await registration.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: key});
    }
    return sub.toJSON();
  });
};
window.neamPushStop = () => reply(async () => {
  if (!swReady) return true;
  const registration = await swReady;
  const sub = await registration.pushManager.getSubscription();
  if (sub) await sub.unsubscribe();
  for (const notification of await registration.getNotifications()) notification.close();
  return true;
});
