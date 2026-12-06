/**
 * Service worker source (Phase 17, ADR-041), served at /sw.js with the build id baked in so each
 * deploy is a byte-different worker: the browser installs it, the page offers "Update", and the
 * old caches are dropped on activate.
 *
 * What it caches: the member app shell only. Hashed build assets (cache-first), member pages
 * (network-first, falling back to the last copy, then /offline). It never caches /api: personal
 * data saved for offline lives in the app's per-user snapshot, which sign-out clears.
 */
export function serviceWorkerSource(version: string, caching: boolean): string {
  return `/* FitnessOS service worker ${version} */
const VERSION = ${JSON.stringify(version)};
// Development builds don't cache: unhashed dev chunks would go stale under hot reload.
const CACHING = ${caching ? "true" : "false"};
const SHELL = "fos-shell-" + VERSION;
const STATIC = "fos-static-" + VERSION;
const PAGES = "fos-pages-" + VERSION;
const OFFLINE_URL = "/offline";
const PRECACHE = [OFFLINE_URL, "/manifest.webmanifest", "/pwa-icon/192", "/pwa-icon/512"];
const MEMBER_PAGES = ["/m", "/m/train", "/m/train/meals", "/m/progress", "/m/community", "/m/profile"];
const NAV_TIMEOUT_MS = 4000;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL).then((c) => c.addAll(PRECACHE)).catch(() => undefined));
  // No skipWaiting here: the page asks first, so a workout in progress isn't reloaded mid-set.
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keep = new Set([SHELL, STATIC, PAGES]);
      for (const key of await caches.keys()) {
        if (key.startsWith("fos-") && !keep.has(key)) await caches.delete(key);
      }
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("message", (event) => {
  const data = event.data || {};
  if (data.type === "SKIP_WAITING") self.skipWaiting();
  else if (data.type === "WARM" && CACHING) event.waitUntil(warm());
  else if (data.type === "CLEAR_PAGES") event.waitUntil(caches.delete(PAGES));
});

function isMemberPage(url) {
  return url.pathname === "/m" || url.pathname.startsWith("/m/");
}

async function putIfOk(cacheName, request, response) {
  if (response && response.ok && response.type === "basic" && !response.redirected) {
    const cache = await caches.open(cacheName);
    await cache.put(request, response.clone());
  }
  return response;
}

/** Fetch each member page and the build assets it references, so they open offline. */
async function warm() {
  const statics = new Set();
  for (const path of MEMBER_PAGES) {
    try {
      const res = await fetch(path, { credentials: "same-origin" });
      if (!res.ok || res.redirected) continue;
      const html = await res.clone().text();
      await putIfOk(PAGES, new Request(path), res);
      for (const m of html.matchAll(/\\/_next\\/static\\/[^"'\\s)]+/g)) statics.add(m[0]);
    } catch (e) {
      /* offline or signed out: nothing to warm */
    }
  }
  const cache = await caches.open(STATIC);
  await Promise.all(
    [...statics].map(async (u) => {
      if (await cache.match(u)) return;
      try {
        const r = await fetch(u);
        if (r.ok) await cache.put(u, r);
      } catch (e) {}
    }),
  );
}

async function networkFirstPage(request, url) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), NAV_TIMEOUT_MS);
  try {
    const response = await fetch(request, { signal: controller.signal });
    clearTimeout(timer);
    if (isMemberPage(url)) await putIfOk(PAGES, new Request(url.pathname), response);
    return response;
  } catch (e) {
    clearTimeout(timer);
    if (isMemberPage(url)) {
      const pages = await caches.open(PAGES);
      const hit = (await pages.match(url.pathname)) || (await pages.match("/m"));
      if (hit) return hit;
    }
    return (await caches.match(OFFLINE_URL)) || Response.error();
  }
}

async function cacheFirst(request) {
  const hit = await caches.match(request);
  if (hit) return hit;
  return putIfOk(STATIC, request, await fetch(request));
}

async function staleWhileRevalidate(request) {
  const hit = await caches.match(request);
  const network = fetch(request)
    .then((r) => putIfOk(SHELL, request, r))
    .catch(() => undefined);
  return hit || (await network) || Response.error();
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (!CACHING || request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/iclock/")) return;
  if (request.mode === "navigate") {
    event.respondWith(networkFirstPage(request, url));
  } else if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(cacheFirst(request));
  } else if (url.pathname.startsWith("/pwa-icon/") || url.pathname === "/manifest.webmanifest") {
    event.respondWith(staleWhileRevalidate(request));
  }
  // Everything else (RSC payloads, images, uploads) goes straight to the network.
});

// --- Web Push (Phase 15) ---------------------------------------------------------------------

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (e) {
    data = { title: "FitnessOS", body: event.data ? event.data.text() : "" };
  }
  event.waitUntil(
    self.registration.showNotification(data.title || "FitnessOS", {
      body: data.body || "",
      tag: data.tag,
      icon: "/pwa-icon/192",
      badge: "/pwa-icon/badge",
      data: { url: typeof data.url === "string" && data.url.startsWith("/") ? data.url : "/" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin).href;
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const w of windows) {
        if (new URL(w.url).origin === self.location.origin && "focus" in w) {
          await w.focus();
          if ("navigate" in w) await w.navigate(target);
          return;
        }
      }
      await self.clients.openWindow(target);
    })(),
  );
});
`;
}
