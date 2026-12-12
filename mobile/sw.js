/* Service worker: cache giao diện để app mở được khi mạng chập chờn (dữ liệu vẫn lấy từ API). */
const CACHE = "faceattend-v1";
const ASSETS = ["/m/", "/m/js/mobile.js", "/m/manifest.json", "/m/icon.svg", "/web/js/utils.js"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(ASSETS))));
self.addEventListener("fetch", (e) => {
  if (e.request.url.includes("/api/")) return; // API luôn đi mạng
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
