import { reactive } from 'vue'

export interface ConfirmOptions {
  title: string
  description: string
  confirmLabel: string
  cancelLabel?: string
  destructive?: boolean
}

interface ConfirmState {
  open: boolean
  options: ConfirmOptions
  resolve: ((ok: boolean) => void) | null
}

const FALLBACK: ConfirmOptions = {
  title: '',
  description: '',
  confirmLabel: '',
  destructive: true,
}

export const confirmState = reactive<ConfirmState>({
  open: false,
  options: FALLBACK,
  resolve: null,
})

function finish(ok: boolean): void {
  const resolve = confirmState.resolve
  confirmState.open = false
  confirmState.resolve = null
  resolve?.(ok)
}

export function resolveConfirm(ok: boolean): void {
  finish(ok)
}

/**
 * 命令式确认框。不可逆操作才用；可进回收站的删除走 Toast 撤销，不要调用这个。
 */
export function confirm(options: ConfirmOptions): Promise<boolean> {
  if (confirmState.resolve) finish(false)
  confirmState.options = options
  confirmState.open = true
  return new Promise((resolve) => {
    confirmState.resolve = resolve
  })
}

export function useConfirm() {
  return { confirm }
}
