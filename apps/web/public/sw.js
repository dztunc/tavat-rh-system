/* Service worker da Tavat: só push e o toque na notificação. Não guarda páginas em cache
   (o app sempre precisa do servidor), então uma versão nova do site vale na hora. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let d = {};
  try { d = event.data ? event.data.json() : {}; } catch { d = { title: "Tavat", body: event.data ? event.data.text() : "" }; }
  event.waitUntil(self.registration.showNotification(d.title || "Tavat", {
    body: d.body || "",
    icon: "/icons/icon-192.png",
    badge: "/icons/badge-96.png",
    tag: d.tag || undefined,
    renotify: !!d.tag,
    data: { path: d.path || "/", id: d.id || null },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const { path, id } = event.notification.data || {};
  const url = new URL(path || "/", self.location.origin);
  if (id) url.searchParams.set("aviso", id);
  event.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of all) {
      if (new URL(c.url).origin === url.origin && "focus" in c) {
        await c.focus();
        if ("navigate" in c) return c.navigate(url.href);
        return;
      }
    }
    return self.clients.openWindow(url.href);
  })());
});

// O navegador trocou a inscrição (chave renovada): a próxima abertura do app inscreve de novo.
self.addEventListener("pushsubscriptionchange", () => {});
