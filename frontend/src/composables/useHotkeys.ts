/**
 * 全局快捷键。输入框 / 文本域 / contenteditable 聚焦时除 Esc 外全部不触发
 * （docs/11-ui-design.md 12.1）。判断只写在这里，调用方不要再复制一份。
 */

import { onMounted, onUnmounted } from 'vue'

export type HotkeyId =
  | 'command'
  | 'commandSlash'
  | 'create'
  | 'today'
  | 'refresh'
  | 'escape'
  | 'sidebar'
  | 'viewMonth'
  | 'viewWeek'
  | 'viewDay'
  | 'viewAgenda'
  | 'prev'
  | 'next'

/** 返回 `false` 表示没处理，Escape 不要 preventDefault。其它键忽略返回值。 */
export type HotkeyHandler = (event: KeyboardEvent) => boolean | void

const TYPING_SELECTOR = 'input, textarea, select, [contenteditable]:not([contenteditable="false"])'

const defaults = new Map<HotkeyId, HotkeyHandler>()
const overrides = new Map<HotkeyId, HotkeyHandler>()
let listenerCount = 0

function isEditableElement(el: Element): boolean {
  if (el instanceof HTMLElement && el.isContentEditable) return true
  if (el.matches(TYPING_SELECTOR)) return true
  const host = el.closest(TYPING_SELECTOR)
  if (!host) return false
  if (host instanceof HTMLElement && host.isContentEditable) return true
  return host.matches('input, textarea, select')
}

/** 当前焦点是否在会吃键盘输入的控件里。Esc 仍然放行。 */
export function isHotkeyTypingTarget(target: EventTarget | null): boolean {
  const candidates = [target, typeof document === 'undefined' ? null : document.activeElement]
  for (const candidate of candidates) {
    if (candidate instanceof Element && isEditableElement(candidate)) return true
  }
  return false
}

/**
 * 输入焦点下应忽略此次按键时返回 true。
 * 只有 Escape 在输入时仍交给快捷键层（用于关弹层）。
 */
export function shouldIgnoreHotkey(event: KeyboardEvent): boolean {
  if (event.key === 'Escape') return false
  return isHotkeyTypingTarget(event.target)
}

export function modKeyLabel(): string {
  return /mac/i.test(navigator.platform) || /mac/i.test(navigator.userAgent) ? '⌘' : 'Ctrl'
}

function handlerFor(id: HotkeyId): HotkeyHandler | undefined {
  return overrides.get(id) ?? defaults.get(id)
}

const OVERLAY_SELECTOR = [
  '[data-slot="dialog-content"]',
  '[data-slot="alert-dialog-content"]',
  '[data-slot="drawer-content"]',
  '[data-slot="sheet-content"]',
  '[data-slot="popover-content"]',
  '[data-slot="dropdown-menu-content"]',
  '[data-slot="select-content"]',
  '[role="listbox"]',
].join(',')

/** Dialog / Drawer / 补全列表等已打开时，Esc 交给它们，不要拦。 */
export function isOverlayLayerOpen(): boolean {
  return document.querySelector(OVERLAY_SELECTOR) != null
}

function matchHotkey(event: KeyboardEvent): HotkeyId | null {
  const key = event.key
  const mod = event.metaKey || event.ctrlKey

  if (key === 'Escape') return 'escape'
  if (mod && (key === 'k' || key === 'K')) return 'command'
  if (mod && (key === 'b' || key === 'B')) return 'sidebar'
  if (mod) return null
  if (event.altKey) return null

  if (key === '/') return 'commandSlash'
  if (key === 'c' || key === 'C') return 'create'
  if (key === 't' || key === 'T') return 'today'
  if (key === 'r' || key === 'R') return 'refresh'
  if (key === '1') return 'viewMonth'
  if (key === '2') return 'viewWeek'
  if (key === '3') return 'viewDay'
  if (key === '4') return 'viewAgenda'
  if (key === 'ArrowLeft') return 'prev'
  if (key === 'ArrowRight') return 'next'
  return null
}

function onKeyDown(event: KeyboardEvent): void {
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return
  if (shouldIgnoreHotkey(event)) return
  const id = matchHotkey(event)
  if (!id) return

  if (id === 'escape') {
    // 栈：命令面板 / 新建菜单（外壳 default）→ Dialog/Drawer（Reka）→ 分屏详情（页面 override）。
    const shell = defaults.get('escape')
    if (shell) {
      const handled = shell(event)
      if (handled !== false) {
        event.preventDefault()
        return
      }
    }
    if (isOverlayLayerOpen()) return
    const page = overrides.get('escape')
    if (!page) return
    const handled = page(event)
    if (handled !== false) event.preventDefault()
    return
  }

  if (isOverlayLayerOpen()) return

  const handler = handlerFor(id)
  if (!handler) return
  event.preventDefault()
  handler(event)
}

function startListening(): void {
  if (listenerCount === 0) {
    // Capture so a keydown dispatched on an input still reaches us (jsdom
    // does not always bubble as far as window), and so we see the event
    // before the focused field consumes it.
    window.addEventListener('keydown', onKeyDown, true)
  }
  listenerCount += 1
}

function stopListening(): void {
  listenerCount = Math.max(0, listenerCount - 1)
  if (listenerCount === 0) {
    window.removeEventListener('keydown', onKeyDown, true)
  }
}

/**
 * 注册一组快捷键。页面级处理覆盖外壳的默认处理（同 id 只跑一处）。
 * Escape 例外：先跑外壳，再跑页面，谁处理谁 preventDefault。
 * `asDefault: true` 给 AppShell 用。
 */
export function useHotkeys(
  handlers: Partial<Record<HotkeyId, HotkeyHandler>>,
  options: { asDefault?: boolean } = {},
): void {
  const bucket = options.asDefault ? defaults : overrides
  const assigned: HotkeyId[] = []

  onMounted(() => {
    for (const [key, handler] of Object.entries(handlers) as Array<[HotkeyId, HotkeyHandler]>) {
      if (!handler) continue
      bucket.set(key, handler)
      assigned.push(key)
    }
    startListening()
  })

  onUnmounted(() => {
    for (const key of assigned) {
      const current = bucket.get(key)
      const original = handlers[key]
      if (current === original) bucket.delete(key)
    }
    stopListening()
  })
}

/** 测试用：清掉所有注册并卸掉监听。 */
export function resetHotkeysForTests(): void {
  defaults.clear()
  overrides.clear()
  listenerCount = 0
  window.removeEventListener('keydown', onKeyDown, true)
}
