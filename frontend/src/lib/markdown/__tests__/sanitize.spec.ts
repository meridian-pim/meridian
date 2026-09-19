import { describe, expect, it } from 'vitest'

import { scrubPreviewHtml } from '@/lib/markdown/sanitize'

describe('scrubPreviewHtml', () => {
  it('去掉 script 和事件属性', () => {
    const root = document.createElement('div')
    root.innerHTML = `<p onclick="alert(1)">ok</p><script>alert(1)</script>`
    scrubPreviewHtml(root)
    expect(root.querySelector('script')).toBeNull()
    expect(root.querySelector('p')?.getAttribute('onclick')).toBeNull()
    expect(root.textContent).toContain('ok')
  })

  it('去掉 data URI 图片，保留 https', () => {
    const root = document.createElement('div')
    root.innerHTML =
      `<img src="data:image/png;base64,aaaa"><img src="https://example.com/a.png">`
    scrubPreviewHtml(root)
    const imgs = [...root.querySelectorAll('img')]
    expect(imgs).toHaveLength(1)
    expect(imgs[0]?.getAttribute('src')).toBe('https://example.com/a.png')
  })

  it('去掉 javascript/data href，给 target=_blank 补 rel', () => {
    const root = document.createElement('div')
    root.innerHTML = [
      '<a href="javascript:alert(1)">x</a>',
      '<a href="data:text/html,hi">y</a>',
      '<a href="https://example.com" target="_blank">z</a>',
    ].join('')
    scrubPreviewHtml(root)
    const [js, data, ext] = [...root.querySelectorAll('a')]
    expect(js?.getAttribute('href')).toBeNull()
    expect(data?.getAttribute('href')).toBeNull()
    expect(ext?.getAttribute('href')).toBe('https://example.com')
    expect(ext?.getAttribute('rel')).toMatch(/noopener/)
    expect(ext?.getAttribute('rel')).toMatch(/noreferrer/)
  })
})
