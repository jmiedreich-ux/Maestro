self.addEventListener("install",e=>e.waitUntil(self.skipWaiting()));
self.addEventListener("activate",e=>e.waitUntil(self.clients.claim()));
self.addEventListener("push",e=>{
  const data=e.data.json();
  e.waitUntil(self.registration.showNotification(data.title,{body:data.body,tag:data.id,data:{route:data.route}}));
});
self.addEventListener("notificationclick",e=>{
  e.notification.close();
  const route=e.notification.data.route;
  if(typeof route!=="string"||(!/^[a-f0-9]+\/conversation\/(general|[a-f0-9]+)(?:\/focus\/[a-f0-9]+)?$/.test(route)
     && !/^messages\/(?:group\/[a-f0-9]+|[a-z0-9_-]+\/(all|[a-f0-9]+))(?:\/focus\/[a-f0-9]+)?$/.test(route)))return;
  const url=new URL("/#"+route,self.location.origin);
  e.waitUntil((async()=>{
    for(const client of await self.clients.matchAll({type:"window",includeUncontrolled:true})){
      if(new URL(client.url).origin===url.origin){
        await client.focus();client.postMessage({route});return;
      }
    }
    await self.clients.openWindow(url.href);
  })());
});
