import { ref } from 'vue'

/** 跨标签页会话世代，只记录公开的账号切换通知，不包含任何凭据。 */
export const SESSION_CHANGED_KEY = 'meridian.session.changed'
let boundRevision: string | null = null
let localEpoch = 0
const boundUser = ref<number | null>(null)

/** 读取共享 cookie 最近一次变更的通知标记。 */
export function sessionRevision(): string {
  return localStorage.getItem(SESSION_CHANGED_KEY) ?? ''
}

/** 将当前标签页的已验证身份绑定到当前共享会话世代。 */
export function bindSessionRevision(userId: number): void {
  const revision = sessionRevision()
  if (boundRevision !== revision || boundUser.value !== userId) localEpoch += 1
  boundRevision = revision
  boundUser.value = userId
}

/** 清除当前标签页的会话绑定。 */
export function clearSessionRevision(): void {
  boundRevision = null
  boundUser.value = null
  localEpoch += 1
}

/** 是否仍与最近一次验证的共享会话一致。 */
export function sessionIsCurrent(): boolean {
  return boundRevision === null || boundRevision === sessionRevision()
}

/** 标识当前标签页及共享 cookie 的组合世代。 */
export function sessionToken(): string {
  return `${localEpoch}:${sessionRevision()}`
}

/** 返回当前标签页已验证的账号，供服务端核对 cookie。 */
export function expectedSessionUser(): number | null {
  return boundUser.value
}
