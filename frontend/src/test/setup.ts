import { config } from '@vue/test-utils'
import { beforeEach, vi } from 'vitest'

import { i18n } from '@/i18n'

// Node 24 自带 localStorage / sessionStorage 全局，但没给 --localstorage-file 时
// 它们是 undefined，并且会遮住 jsdom 提供的实现。应用里裸写的 localStorage.xxx
// 在测试里因此全是 undefined。这里补一个内存实现。
class MemoryStorage implements Storage {
  #data = new Map<string, string>()

  get length() {
    return this.#data.size
  }
  key(index: number) {
    return [...this.#data.keys()][index] ?? null
  }
  getItem(key: string) {
    return this.#data.get(key) ?? null
  }
  setItem(key: string, value: string) {
    this.#data.set(key, String(value))
  }
  removeItem(key: string) {
    this.#data.delete(key)
  }
  clear() {
    this.#data.clear()
  }
}

for (const name of ['localStorage', 'sessionStorage'] as const) {
  if (typeof globalThis[name]?.getItem === 'function') continue
  const storage = new MemoryStorage()
  for (const target of new Set<object>([globalThis, window])) {
    Object.defineProperty(target, name, { value: storage, configurable: true, writable: true })
  }
}

// jsdom 没有 matchMedia，主题 store 与 Reka UI 的响应式断点都要用它
if (!window.matchMedia) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }))
}

// Reka UI 的浮层用 ResizeObserver 定位
if (!window.ResizeObserver) {
  window.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}

if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = vi.fn()
}

// 产品默认中文；jsdom 的 navigator.language 是 en-US，测文案时会对不上。
i18n.global.locale.value = 'zh-CN'

// 组件测试里不做真实网络请求；需要时各测试文件自己 mock
config.global.plugins = [i18n]
config.global.stubs = {
  teleport: true,
}

beforeEach(() => {
  localStorage.clear()
  document.documentElement.className = ''
  document.documentElement.style.colorScheme = ''
})
