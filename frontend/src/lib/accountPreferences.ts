import { ref, watch, type Ref } from 'vue'

import { expectedSessionUser } from '@/lib/sessionGuard'

/** 使用本标签页已核验的身份。旧的无归属偏好仅在未登录时可见，不能归给首个登录者。 */
export function accountPreferenceKey(key: string): string {
  const id = expectedSessionUser()
  return id == null ? key : `${key}.user.${id}`
}

/** Pinia 和模块级状态会跨路由保留，切换账号时在同一轮读取新账号的偏好。 */
export function useAccountPreference<T>(read: () => T): Ref<T> {
  const value = ref(read()) as Ref<T>
  watch(
    expectedSessionUser,
    () => {
      value.value = read()
    },
    { flush: 'sync' },
  )
  return value
}
