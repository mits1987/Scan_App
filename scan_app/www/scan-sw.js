/* Scan App service worker — registered with scope /scan, so the desk is never touched. */
const VERSION = "scan-v1";
const PAGE = "/scan";
const SHELL = ["/scan-manifest.json", "/scan-icon-192.png", "/scan-icon-512.png"];

self.addEventListener("install", (event) => {
	event.waitUntil(
		caches
			.open(VERSION)
			.then((cache) => cache.addAll(SHELL))
			.catch(() => null)
			.then(() => self.skipWaiting())
	);
});

self.addEventListener("activate", (event) => {
	event.waitUntil(
		caches
			.keys()
			.then((keys) =>
				Promise.all(keys.filter((key) => key !== VERSION).map((key) => caches.delete(key)))
			)
			.then(() => self.clients.claim())
	);
});

self.addEventListener("fetch", (event) => {
	const request = event.request;
	if (request.method !== "GET") return;

	const url = new URL(request.url);
	if (url.origin !== self.location.origin) return;
	if (url.pathname.startsWith("/api/")) return;
	if (url.pathname !== PAGE && !url.pathname.startsWith(PAGE + "/")) return;

	if (request.mode === "navigate") {
		event.respondWith(page(request));
		return;
	}
	event.respondWith(cacheFirst(request));
});

/* Serve the cached page instantly, refresh it in the background. */
async function page(request) {
	const cache = await caches.open(VERSION);
	const cached = await cache.match(PAGE);

	const network = fetch(request)
		.then((response) => {
			// Never cache a redirect: an unauthenticated /scan bounces to /login,
			// and caching that HTML would leave the installed app stuck on the
			// login page forever.
			if (response && response.ok && !response.redirected && response.url.endsWith(PAGE)) {
				cache.put(PAGE, response.clone());
			}
			return response;
		})
		.catch(() => null);

	if (cached) return cached;

	const fresh = await network;
	return fresh || new Response("Offline", { status: 503, headers: { "Content-Type": "text/plain" } });
}

async function cacheFirst(request) {
	const cache = await caches.open(VERSION);
	const hit = await cache.match(request);
	if (hit) return hit;

	try {
		const response = await fetch(request);
		if (response && response.ok) cache.put(request, response.clone());
		return response;
	} catch (error) {
		return new Response("", { status: 504 });
	}
}
