// Lets phones install the public site as an app. Pages always come from the server; nothing is kept on the phone.
// When the Mac behind the site is off, a short notice replaces the error page of the network or of Cloudflare.
const OFFLINE = `<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chốn Chơi Chess</title></head><body style="font-family:system-ui,sans-serif;background:#14181d;color:#e8e6e3;display:grid;place-items:center;min-height:100vh;margin:0;text-align:center;padding:24px">
<main><h1 style="font-size:1.4rem">Chốn Chơi Chess đang tạm ngừng</h1><p>Hãy thử lại sau ít phút.</p><p style="opacity:.7">Chốn Chơi Chess is offline for now. Please try again in a few minutes.</p></main></body></html>`;

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return;  // the API and the files go to the network as usual
  const notice = () => new Response(OFFLINE, { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
  event.respondWith(fetch(event.request).then((reply) => (reply.status >= 520 && reply.status <= 530 ? notice() : reply), notice));
});
