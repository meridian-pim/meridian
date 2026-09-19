<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useMutationObserver } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { linkifyMentions, mentionHref } from '@/lib/markdown/mentionLinks'
import { vditorLang, vditorPreviewOptions } from '@/lib/markdown/options'
import { loadVditor } from '@/lib/markdown/loadVditor'
import { scrubPreviewHtml } from '@/lib/markdown/sanitize'
import '@/styles/vditor-theme.css'

const props = defineProps<{
  text: string | null | undefined
}>()

const { locale } = useI18n()
const router = useRouter()
const host = ref<HTMLDivElement | null>(null)
const isDark = ref(document.documentElement.classList.contains('dark'))
let preview: typeof import('vditor').default | null = null

useMutationObserver(
  document.documentElement,
  () => {
    isDark.value = document.documentElement.classList.contains('dark')
  },
  { attributes: true, attributeFilter: ['class'] },
)

async function render(): Promise<void> {
  const el = host.value
  if (!el || !preview) return
  const markdown = linkifyMentions(props.text ?? '', mentionHref)
  await preview.preview(el, markdown, {
    ...vditorPreviewOptions({
      lang: vditorLang(locale.value),
      theme: isDark.value ? 'dark' : 'light',
    }),
    after: () => {
      scrubPreviewHtml(el)
    },
  })
  scrubPreviewHtml(el)
}

onMounted(async () => {
  preview = await loadVditor()
  await render()
})

watch(() => props.text, () => {
  void render()
})

watch(isDark, () => {
  void render()
})

function onClick(event: MouseEvent): void {
  const target = event.target
  if (!(target instanceof Element)) return
  const anchor = target.closest('a')
  if (!anchor) return
  const href = anchor.getAttribute('href')
  if (!href?.startsWith('/app')) return
  event.preventDefault()
  void router.push(href)
}

onUnmounted(() => {
  preview = null
})
</script>

<template>
  <div
    ref="host"
    class="markdown-body vditor-reset break-words"
    @click="onClick"
  />
</template>
