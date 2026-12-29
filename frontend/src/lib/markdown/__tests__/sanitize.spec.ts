import { describe, expect, it } from 'vitest'

import { previewText, scrubPreviewHtml } from '@/lib/markdown/sanitize'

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
    root.innerHTML = `<img src="data:image/png;base64,aaaa"><img src="https://example.com/a.png">`
    scrubPreviewHtml(root)
    const imgs = [...root.querySelectorAll('img')]
    expect(imgs).toHaveLength(1)
    expect(imgs[0]?.getAttribute('src')).toBe('https://example.com/a.png')
  })

  it('仅保留现有支持的图片地址格式', () => {
    const root = document.createElement('div')
    const sources = [
      'http://example.com/a.png',
      'HTTPS://example.com/a.png',
      '/images/a.png',
      '//example.com/a.png',
      'images/a.png',
      'DATA:image/png;base64,aaaa',
      'JaVaScRiPt:alert(1)',
      ' https://example.com/a.png',
      '',
    ]
    for (const src of sources) {
      const img = document.createElement('img')
      img.setAttribute('src', src)
      root.append(img)
    }
    scrubPreviewHtml(root)
    expect([...root.querySelectorAll('img')].map((img) => img.getAttribute('src'))).toEqual(
      sources.slice(0, 3),
    )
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

describe('previewText', () => {
  it('保持普通文本和数学比较，将格式化片段转为可读换行', () => {
    expect(previewText('a < b && c > d &amp; <user>')).toBe('a < b && c > d &amp; <user>')
    expect(previewText('<p>计划<strong>用时</strong><br>第三项</p><p>实际 &amp; 路程</p>')).toBe(
      '计划用时\n第三项\n实际 & 路程',
    )
  })
  it('忽略脚本、样式和有事件属性的媒体，仅返回字面文本', () => {
    expect(
      previewText(
        '<style>a{}</style><b>开会</b><script>alert(1)</script><img src=x onerror=alert(2)>',
      ),
    ).toBe('开会')
    expect(previewText('<em>&lt;img onerror=alert(1)&gt;</em>')).toBe('<img onerror=alert(1)>')
  })
})
