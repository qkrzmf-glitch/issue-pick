const CACHE_NAME = 'issue-pick-v1';

// 앱 설치 시 기본 파일 캐싱
self.addEventListener('install', (event) => {
  self.skipWaiting();
});

// 최신 뉴스 데이터를 항상 서버에서 먼저 가져오도록 설정 (Network First)
self.addEventListener('fetch', (event) => {
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
