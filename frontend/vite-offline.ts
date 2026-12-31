import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'vite'

/** 将本次构建的静态文件清单写入 Service Worker，不缓存任何 API 响应。 */
export function offlinePagePlugin(): Plugin {
  return {
    name: 'meridian-offline-pages',
    enforce: 'post',
    apply: 'build',
    generateBundle(_, bundle) {
      const assets = Object.keys(bundle)
        .filter((name) => name.startsWith('assets/') && !name.endsWith('.map'))
        .sort()
      const vditorRoot = fileURLToPath(new URL('./node_modules/vditor/dist', import.meta.url))
      const vditorFiles: string[] = []
      function collect(directory: string, prefix: string): void {
        for (const entry of readdirSync(directory, { withFileTypes: true })) {
          const relative = prefix ? `${prefix}/${entry.name}` : entry.name
          if (entry.isDirectory()) collect(join(directory, entry.name), relative)
          else if (entry.isFile()) vditorFiles.push(relative)
        }
      }
      collect(vditorRoot, '')
      vditorFiles.sort()
      const html = bundle['index.html']
      if (!html || html.type !== 'asset') throw new Error('缺少离线页面入口 index.html')
      // 缓存协议变化时更新修订号，让新旧 worker 在安装和清理时使用独立缓存。
      const hash = createHash('sha256')
        .update('page-cache-v3')
        .update(String(html.source))
        .update(JSON.stringify(assets))
      for (const file of vditorFiles) hash.update(file).update(readFileSync(join(vditorRoot, file)))
      const version = hash.digest('hex').slice(0, 16)
      const urls = [
        '/app/',
        ...assets.map((name) => `/${name}`),
        ...vditorFiles.map(
          (name) => `/assets/vditor/dist/${name.split('/').map(encodeURIComponent).join('/')}`,
        ),
      ]
      const worker = renderPageCacheWorker(`meridian-pages-${version}`, urls, String(html.source))
      this.emitFile({ type: 'asset', fileName: 'meridian-sw.js', source: worker })
    },
  }
}

/** 生成供浏览器执行的页面缓存脚本。 */
export function renderPageCacheWorker(cacheName: string, urls: string[], html?: string): string {
  return `
const CACHE = ${JSON.stringify(cacheName)};
const URLS = ${JSON.stringify(urls)};
self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    try {
      // 入口和资源清单同一次构建生成，切换版本时不读取另一版 HTML。
      const html = ${JSON.stringify(html ?? null)};
      await cache.addAll(URLS.map(url => new Request(url, {cache:'reload', redirect:'error'})));
      if (html && await (await cache.match('/app/')).text() !== html) throw new Error('Build changed');
      await self.skipWaiting();
    } catch (error) {
      await caches.delete(CACHE);
      throw error;
    }
  })());
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(key => key.startsWith('meridian-pages-') && key !== CACHE).map(key => caches.delete(key)));
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (request.mode === 'navigate' && (['/', '/login', '/setup', '/forbidden', '/app'].includes(url.pathname) || url.pathname.startsWith('/app/'))) {
    event.respondWith((async () => (await (await caches.open(CACHE)).match('/app/')) ?? fetch(request))());
  } else if (url.pathname.startsWith('/assets/')) {
    event.respondWith((async () => {
      const cache = await caches.open(CACHE);
      const cached = await cache.match(request);
      return cached ?? fetch(request);
    })());
  }
});`
}
