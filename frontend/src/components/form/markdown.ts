/** Vditor 体积大，必须动态 import，不要从 layout / main.ts 静态引入。 */
export function loadMarkdownEditor() {
  return import('./MarkdownEditor.vue')
}

export function loadMarkdownBody() {
  return import('@/components/common/MarkdownBody.vue')
}
