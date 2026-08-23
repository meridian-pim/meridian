import { reactive } from 'vue'

export interface ConfirmOptions {
  title: string
  description: string
  confirmLabel: string
  cancelLabel?: string
  destructive?: boolean
}

export type UnsavedChoice = 'save' | 'discard' | 'cancel'

export interface UnsavedConfirmOptions {
  title: string
  description: string
  saveLabel: string
  discardLabel: string
  cancelLabel?: string
}

interface ConfirmState {
  open: boolean
  options: ConfirmOptions
  resolve: ((ok: boolean) => void) | null
}

interface UnsavedState {
  open: boolean
  options: UnsavedConfirmOptions
  resolve: ((choice: UnsavedChoice) => void) | null
}

const FALLBACK: ConfirmOptions = {
  title: '',
  description: '',
  confirmLabel: '',
  destructive: true,
}

const UNSAVED_FALLBACK: UnsavedConfirmOptions = {
  title: '',
  description: '',
  saveLabel: '',
  discardLabel: '',
}

export const confirmState = reactive<ConfirmState>({
  open: false,
  options: FALLBACK,
  resolve: null,
})

export const unsavedState = reactive<UnsavedState>({
  open: false,
  options: UNSAVED_FALLBACK,
  resolve: null,
})

function finish(ok: boolean): void {
  const resolve = confirmState.resolve
  confirmState.open = false
  confirmState.resolve = null
  resolve?.(ok)
}

function finishUnsaved(choice: UnsavedChoice): void {
  const resolve = unsavedState.resolve
  unsavedState.open = false
  unsavedState.resolve = null
  resolve?.(choice)
}

export function resolveConfirm(ok: boolean): void {
  finish(ok)
}

export function resolveUnsaved(choice: UnsavedChoice): void {
  finishUnsaved(choice)
}

/**
 * 命令式确认框。不可逆操作才用；可进回收站的删除走 Toast 撤销，不要调用这个。
 */
export function confirm(options: ConfirmOptions): Promise<boolean> {
  if (unsavedState.resolve) finishUnsaved('cancel')
  if (confirmState.resolve) finish(false)
  confirmState.options = options
  confirmState.open = true
  return new Promise((resolve) => {
    confirmState.resolve = resolve
  })
}

/** 未保存三选一：保存 / 放弃 / 取消。 */
export function confirmUnsaved(options: UnsavedConfirmOptions): Promise<UnsavedChoice> {
  if (confirmState.resolve) finish(false)
  if (unsavedState.resolve) finishUnsaved('cancel')
  unsavedState.options = options
  unsavedState.open = true
  return new Promise((resolve) => {
    unsavedState.resolve = resolve
  })
}

export function useConfirm() {
  return { confirm, confirmUnsaved }
}
