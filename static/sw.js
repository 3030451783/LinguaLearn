// LinguaLearn 多语言学习系统 Service Worker
// 修改 static 下的 JS/CSS/图标后，需递增版本号以清理旧缓存
const CACHE_NAME = 'lingualearn-v3';
const PRECACHE = [
  '/',
  '/static/manifest.json',
  '/static/icons/icon.svg',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
  '/static/vendor/tailwind.min.js',
  '/static/vendor/chart.umd.min.js',
  '/offline'
];

// 安装：预缓存核心资源
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(PRECACHE).catch(() => {}))
      .then(() => self.skipWaiting())
  );
});

// 激活：清理旧版本缓存
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

// 请求拦截策略
self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);

  // API 请求：网络优先，不缓存（保证数据实时）
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(fetch(req).catch(() =>
      new Response(JSON.stringify({ error: 'offline', offline: true }), {
        status: 503,
        headers: { 'Content-Type': 'application/json' }
      })
    ));
    return;
  }

  // 静态资源与 CDN：缓存优先
  const isStatic = url.pathname.startsWith('/static/') || url.origin !== self.location.origin;
  if (isStatic) {
    event.respondWith(
      caches.match(req).then(cached => {
        if (cached) return cached;
        return fetch(req).then(res => {
          if (res && (res.status === 200 || res.type === 'opaque')) {
            const clone = res.clone();
            caches.open(CACHE_NAME).then(cache => cache.put(req, clone)).catch(() => {});
          }
          return res;
        }).catch(() => cached);
      })
    );
    return;
  }

  // 页面：网络优先，失败回退缓存，再回退离线页
  event.respondWith(
    fetch(req).then(res => {
      const clone = res.clone();
      caches.open(CACHE_NAME).then(cache => cache.put(req, clone)).catch(() => {});
      return res;
    }).catch(() =>
      caches.match(req).then(cached => cached || caches.match('/offline'))
    )
  );
});
