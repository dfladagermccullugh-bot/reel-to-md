const CACHE = "reelmd-v1";
self.addEventListener("install", event => {
  const base = new URL("./", self.registration.scope);
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll([
    base.href,
    new URL("static/app.css", base).href,
    new URL("static/app.js", base).href
  ])));
});
self.addEventListener("fetch", event => {
  if (event.request.method !== "GET") return;
  event.respondWith(fetch(event.request).catch(() => caches.match(event.request)));
});
