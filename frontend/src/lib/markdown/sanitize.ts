const SAFE_IMG = /^(https?:\/\/|\/)[^/]/i
const UNSAFE_HREF = /^\s*(javascript|data|vbscript):/i

/** Vditor sanitize 之后再剥一遍脚本、事件属性和危险 URL。 */
export function scrubPreviewHtml(root: ParentNode): void {
  root.querySelectorAll('script,iframe,object,embed').forEach((node) => node.remove())
  root.querySelectorAll('*').forEach((el) => {
    for (const attr of Array.from(el.attributes)) {
      if (attr.name.startsWith('on')) el.removeAttribute(attr.name)
      if (attr.name === 'href' && UNSAFE_HREF.test(attr.value)) {
        el.removeAttribute('href')
      }
    }
    if (el instanceof HTMLAnchorElement && el.getAttribute('target') === '_blank') {
      const rel = new Set((el.getAttribute('rel') ?? '').split(/\s+/).filter(Boolean))
      rel.add('noopener')
      rel.add('noreferrer')
      el.setAttribute('rel', [...rel].join(' '))
    }
  })
  root.querySelectorAll('img').forEach((img) => {
    const src = img.getAttribute('src') ?? ''
    if (!SAFE_IMG.test(src)) {
      img.remove()
    }
  })
}

/** 预览只消费文本。片段在独立的惰性文档中解析，永不挂进当前页面。 */
export function previewText(source: string): string {
  if (
    !/<\/?(?:p|div|br|b|strong|i|u|em|a|ol|ul|li|blockquote|span|img|script|style|h[1-6]|code|pre|table|tr|td|hr|s|del|mark|font|sup|sub|section|article|html|body|iframe|object|embed|svg|video|audio|button)(?:[\s/>]|$)/i.test(
      source,
    )
  )
    return source
  const doc = document.implementation.createHTMLDocument('')
  const root = doc.createRange().createContextualFragment(source)
  scrubPreviewHtml(root)
  root.querySelectorAll('style,noscript').forEach((node) => node.remove())
  root
    .querySelectorAll('br,p,div,li,h1,h2,h3,h4,h5,h6,blockquote,tr,pre')
    .forEach((node) => node.after('\n'))
  return (root.textContent ?? '').replace(/\n{3,}/g, '\n\n').trim()
}
