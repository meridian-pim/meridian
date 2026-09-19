import { describe, expect, it } from 'vitest'

import { VDITOR_CDN } from '@/lib/markdown/cdn'
import {
  vditorContentTheme,
  vditorEditorOptions,
  vditorPreviewOptions,
} from '@/lib/markdown/options'

describe('vditor options theme', () => {
  it('chrome dark 映射到内容 dark', () => {
    expect(vditorContentTheme('dark')).toBe('dark')
    expect(vditorContentTheme('classic')).toBe('light')
    expect(vditorContentTheme('light')).toBe('light')
  })

  it('预览把 dark/light 写进 theme.current；mode 只给图表配色', () => {
    const options = vditorPreviewOptions({ lang: 'zh_CN', theme: 'dark' })
    expect(options.mode).toBe('dark')
    expect(options.theme?.current).toBe('dark')
    expect(options.theme?.path).toBe(`${VDITOR_CDN}/dist/css/content-theme`)
  })

  it('编辑器同时设 chrome theme 和 preview.theme.current', () => {
    const options = vditorEditorOptions({
      value: '',
      placeholder: '',
      lang: 'zh_CN',
      theme: 'dark',
      after: () => {},
      onInput: () => {},
    })
    expect(options.theme).toBe('dark')
    expect(options.preview?.theme?.current).toBe('dark')
    expect(options.preview?.theme?.path).toBe(`${VDITOR_CDN}/dist/css/content-theme`)
  })
})
