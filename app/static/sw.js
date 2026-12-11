// PDF Montage service worker: makes the site installable, keeps it working offline, and receives files
// shared to the installed app. Bump VERSION when this file changes; the page's HTML is always fetched fresh
// when online, so a deploy shows up without waiting for this file to update.
const VERSION = "2026-12-11a";
const SHELL = "pm-shell-" + VERSION, RUNTIME = "pm-runtime-" + VERSION, SHARE = "pm-share";
const RUNTIME_MAX = 80;
// Libraries and fonts with a version in their address never change: serve from the cache first.
const CACHE_FIRST_HOSTS = ["fonts.gstatic.com", "cdn.jsdelivr.net", "tessdata.projectnaptha.com"];

self.addEventListener("install", (e) => {
  e.waitUntil((async () => {
    const c = await caches.open(SHELL);
    try {
      const res = await fetch("/", { cache: "reload" });
      if (res.ok) {
        const html = await res.clone().text();
        await c.put("/", res);
        const libs = [...new Set(html.match(/lib\/[\w.-]+\.js\?v=\w+/g) || [])].map((u) => "/" + u);
        await c.addAll(["/favicon.svg", "/manifest.webmanifest", "/icons/icon-192.png", ...libs]);
      }
    } catch {} // offline during install: the runtime cache fills in as pages are used
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith("pm-") && k !== SHELL && k !== RUNTIME && k !== SHARE) await caches.delete(k);
    if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
    await self.clients.claim();
  })());
});

async function trim(cache) {
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - RUNTIME_MAX; i++) await cache.delete(keys[i]);
}
async function put(req, res) {
  if (!res || (!res.ok && res.type !== "opaque")) return;
  const c = await caches.open(RUNTIME); await c.put(req, res); trim(c);
}

// Pages: always the newest from the network; the saved copy when offline.
async function page(e) {
  const url = new URL(e.request.url), key = url.origin + url.pathname;
  try {
    const res = (await e.preloadResponse) || (await fetch(e.request));
    if (res.ok && res.type === "basic") put(key, res.clone());
    return res;
  } catch {
    return (await caches.match(key)) || (await caches.match(url.origin + "/")) || (await caches.match("/"))
      || new Response("<h1>You're offline</h1><p>Open PDF Montage once while online, then it works offline too.</p>",
        { status: 503, headers: { "content-type": "text/html; charset=utf-8" } });
  }
}
async function cacheFirst(req) {
  const hit = await caches.match(req);
  if (hit) return hit;
  const res = await fetch(req); put(req, res.clone()); return res;
}
async function networkFirst(req) {
  try { const res = await fetch(req); put(req, res.clone()); return res; }
  catch { const hit = await caches.match(req); if (hit) return hit; throw new Error("offline"); }
}

// Files shared from another app (Android share sheet): keep them for the page, then open it.
async function shared(e) {
  const form = await e.request.formData();
  const files = form.getAll("files").filter((f) => f && typeof f === "object" && f.size);
  const c = await caches.open(SHARE);
  for (const k of await c.keys()) await c.delete(k);
  await Promise.all(files.map((f, i) => c.put(`/__shared/${i}`, new Response(f, {
    headers: { "content-type": f.type || "application/octet-stream", "x-name": encodeURIComponent(f.name || `file-${i + 1}`) },
  }))));
  return Response.redirect(`/?shared=${files.length}`, 303);
}

self.addEventListener("fetch", (e) => {
  const req = e.request, url = new URL(req.url);
  if (req.method === "POST" && url.origin === self.location.origin && url.pathname === "/share-target") return e.respondWith(shared(e));
  if (req.method !== "GET" || req.headers.has("range")) return;
  if (url.origin === self.location.origin) {
    if (url.pathname.startsWith("/api/")) return; // tools that need the server: never cached
    if (req.mode === "navigate") return e.respondWith(page(e));
    if (url.pathname.startsWith("/lib/") || url.pathname.startsWith("/icons/") || url.pathname === "/favicon.svg") return e.respondWith(cacheFirst(req));
    return e.respondWith(networkFirst(req));
  }
  if (CACHE_FIRST_HOSTS.includes(url.hostname)) return e.respondWith(cacheFirst(req));
  if (url.hostname === "fonts.googleapis.com") return e.respondWith(networkFirst(req));
});