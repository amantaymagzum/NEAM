// Retire the former Flutter worker when an old browser checks for an update.
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',event=>event.waitUntil((async()=>{
  for(const key of ['flutter-app-cache','flutter-temp-cache','flutter-app-manifest'])await caches.delete(key);
  await self.registration.unregister();
  for(const client of await self.clients.matchAll({type:'window'}))client.navigate(client.url);
})()));
