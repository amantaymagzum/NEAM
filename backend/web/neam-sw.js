// No ticket responses or authentication data are cached by this worker.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('push', event => {
  event.waitUntil((async () => {
    const data = event.data?.json();
    if (!data || !/^\d+$/.test(String(data.ticket_id)) || typeof data.recipient_id !== 'string') return;
    await self.registration.showNotification(data.title || 'NEAM', {
      body: `Заявка NEAM-${String(data.ticket_id).padStart(6, '0')}. Откройте NEAM для просмотра.`,
      icon: '/icons/Icon-192.png', tag: `neam-${data.event_id}`, data,
    });
    for (const client of await self.clients.matchAll({type: 'window', includeUncontrolled: true})) {
      client.postMessage({...data, type: 'neam-ticket', clicked: false});
    }
  })());
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const data = event.notification.data;
    if (!data || !/^\d+$/.test(String(data.ticket_id))) return;
    for (const client of await self.clients.matchAll({type: 'window', includeUncontrolled: true})) {
      const url = new URL(client.url);
      if (url.origin === self.location.origin && url.pathname === '/') {
        await client.focus();
        client.postMessage({...data, type: 'neam-ticket', clicked: true});
        return;
      }
    }
    const params = new URLSearchParams({ticket: String(data.ticket_id), recipient: data.recipient_id});
    await self.clients.openWindow(`/?${params}`);
  })());
});
