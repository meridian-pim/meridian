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
    if (!src || src.startsWith('data:') || src.startsWith('javascript:') || !SAFE_IMG.test(src)) {
      img.remove()
    }
  })
}
