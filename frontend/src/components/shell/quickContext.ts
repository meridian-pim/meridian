import { inject, onScopeDispose, type InjectionKey, type ShallowRef } from 'vue'
export interface QuickContext {
  project?: number | null
  calendar?: number | null
  book?: number | null
  start?: string
  end?: string
}
export const quickSource: InjectionKey<ShallowRef<(() => QuickContext) | undefined>> =
  Symbol('quickSource')
// 只在打开时复制当前页上下文，避免筛选刷新覆盖正在输入的草稿。
export function useQuickSource(read: () => QuickContext) {
  const source = inject(quickSource, null)
  if (!source) return
  source.value = read
  onScopeDispose(() => {
    if (source.value === read) source.value = undefined
  })
}
