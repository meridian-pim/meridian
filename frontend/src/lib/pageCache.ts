import { ref } from 'vue'

export const pagesReady = ref(false)

const WORKER_PATH = '/meridian-sw.js'
const CACHE_PREFIX = 'meridian-pages-'
let updateTimer: number | undefined
let controllerListenerInstalled = false
let enablePromise: Promise<void> | undefined
/** 启用本应用的静态页面缓存；新版本接管后刷新页面。 */
export function enablePageCache(): Promise<void> {
  if (!enablePromise) {
    enablePromise = installPageCache().finally(() => {
      enablePromise = undefined
    })
  }
  return enablePromise
}

async function installPageCache(): Promise<void> {
  if (!('serviceWorker' in navigator)) throw new Error('当前浏览器不支持页面缓存')
  const existing = await navigator.serviceWorker.getRegistration('/')
  const existingWorker = existing?.active ?? existing?.waiting ?? existing?.installing
  if (existingWorker && !existingWorker.scriptURL.endsWith(WORKER_PATH)) {
    throw new Error('页面缓存范围已由其他 Service Worker 使用')
  }
  if (!controllerListenerInstalled) {
    let hadController = Boolean(navigator.serviceWorker.controller)
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (!navigator.serviceWorker.controller?.scriptURL.endsWith(WORKER_PATH)) return
      if (hadController) window.location.reload()
      hadController = true
    })
    controllerListenerInstalled = true
  }
  const registration = await navigator.serviceWorker.register(WORKER_PATH, { scope: '/' })
  const worker = registration.installing ?? registration.waiting ?? registration.active
  if (!worker) throw new Error('页面缓存安装未启动')
  if (worker.state !== 'activated') {
    const installingWorker: ServiceWorker = worker
    await new Promise<void>((resolve, reject) => {
      function onStateChange(): void {
        if (installingWorker.state === 'activated' || installingWorker.state === 'redundant') {
          installingWorker.removeEventListener('statechange', onStateChange)
          if (installingWorker.state === 'activated') resolve()
          else reject(new Error('页面缓存安装失败'))
        }
      }
      installingWorker.addEventListener('statechange', onStateChange)
      onStateChange()
    })
  }
  pagesReady.value = true
  if (updateTimer == null) {
    updateTimer = window.setInterval(() => {
      void registration.update().catch(() => undefined)
    }, 60_000)
  }
}

/** 移除本应用的 Service Worker 和下载的页面，不影响其他应用的缓存。 */
export async function clearPageCache(shouldClear: () => boolean = () => true): Promise<void> {
  if (enablePromise) await enablePromise.catch(() => undefined)
  await removePageResources(shouldClear)
}

async function removePageResources(shouldClear: () => boolean = () => true): Promise<void> {
  if (!shouldClear()) return
  pagesReady.value = false
  if (updateTimer != null) window.clearInterval(updateTimer)
  updateTimer = undefined
  if ('serviceWorker' in navigator) {
    const registrations = await navigator.serviceWorker.getRegistrations()
    if (!shouldClear()) return
    await Promise.all(
      registrations
        .filter(
          (item) =>
            item.active?.scriptURL.endsWith(WORKER_PATH) ||
            item.installing?.scriptURL.endsWith(WORKER_PATH) ||
            item.waiting?.scriptURL.endsWith(WORKER_PATH),
        )
        .map((item) => item.unregister()),
    )
  }
  if ('caches' in window) {
    const keys = await caches.keys()
    if (!shouldClear()) return
    await Promise.all(
      keys.filter((key) => key.startsWith(CACHE_PREFIX)).map((key) => caches.delete(key)),
    )
  }
}
