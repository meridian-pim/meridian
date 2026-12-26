import { fetchVersion } from '@/api/system'

const WORKER_PATH = '/meridian-sw.js'
const CACHE_PREFIX = 'meridian-pages-'
const VERSION_KEY = 'meridian.pages.server-version'
let updateTimer: number | undefined
let controllerListenerInstalled = false
let enablePromise: Promise<void> | undefined
let checkingVersion = false
let enabledLocally = false

window.addEventListener('storage', (event) => {
  if (
    !enabledLocally ||
    event.key !== VERSION_KEY ||
    !event.oldValue ||
    !event.newValue ||
    event.oldValue === event.newValue
  )
    return
  void removePageResources().then(() => window.location.reload())
})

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
  enabledLocally = true
  await checkServerVersion().catch((error: unknown) => console.debug('无法检查服务器版本', error))
  if (updateTimer == null) {
    updateTimer = window.setInterval(() => {
      void registration.update().catch((error: unknown) => console.error('页面缓存更新失败', error))
      void checkServerVersion().catch((error: unknown) =>
        console.debug('无法检查服务器版本', error),
      )
    }, 60_000)
  }
}

async function checkServerVersion(): Promise<void> {
  if (checkingVersion) return
  checkingVersion = true
  try {
    const info = await fetchVersion()
    const version = JSON.stringify([info.version, info.git_commit ?? null])
    const previous = localStorage.getItem(VERSION_KEY)
    localStorage.setItem(VERSION_KEY, version)
    if (previous && previous !== version) {
      // 避免等待正在调用本函数的 enablePromise，直接清理资源后重新加载。
      await removePageResources()
      window.location.reload()
    }
  } finally {
    checkingVersion = false
  }
}

/** 移除本应用的 Service Worker 和下载的页面，不影响其他应用的缓存。 */
export async function clearPageCache(shouldClear: () => boolean = () => true): Promise<void> {
  if (enablePromise) await enablePromise.catch(() => undefined)
  await removePageResources(shouldClear)
}

async function removePageResources(shouldClear: () => boolean = () => true): Promise<void> {
  if (!shouldClear()) return
  enabledLocally = false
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
