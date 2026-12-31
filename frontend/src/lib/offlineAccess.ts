import { ref } from 'vue'

/** 仅当前网页。网络恢复事件不代表会话仍有效。 */
export const readOnly = ref(false)
export const startupFailure = ref<'missing' | 'session' | 'storage' | null>(null)
export function lockWrites(): void {
  readOnly.value = true
}
window.addEventListener('offline', lockWrites)

/** 仅放行已核对语义的查询，未知 POST 默认按写入处理。 */
export function isQueryPost(path: string): boolean {
  return (
    path === '/dav-import/discover' ||
    path === '/external-sources/test-connection' ||
    /^\/plugins\/[a-z][a-z0-9_]*\/project-(page|board|timeline)$/.test(path)
  )
}
