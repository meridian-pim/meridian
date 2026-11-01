<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useMutationObserver } from '@vueuse/core'
import { useI18n } from 'vue-i18n'

import { vditorContentTheme, vditorEditorOptions, vditorLang } from '@/lib/markdown/options'
import { loadVditor } from '@/lib/markdown/loadVditor'
import type { MarkdownMentionHint } from '@/lib/markdown/searchMentions'

export type { MarkdownMentionHint }

const props = defineProps<{
  placeholder?: string
  disabled?: boolean
  compact?: boolean
  searchMentions?: (query: string) => Promise<MarkdownMentionHint[]>
}>()

const model = defineModel<string>({ default: '' })
const { t, locale } = useI18n()
const host = ref<HTMLDivElement | null>(null)
const isDark = ref(document.documentElement.classList.contains('dark'))

useMutationObserver(
  document.documentElement,
  () => {
    isDark.value = document.documentElement.classList.contains('dark')
  },
  { attributes: true, attributeFilter: ['class'] },
)

type EditorHandle = {
  getValue: () => string
  setValue: (markdown: string, clearStack?: boolean) => void
  setTheme: (
    theme: 'dark' | 'classic',
    contentTheme?: string,
    codeTheme?: string,
    contentThemePath?: string,
  ) => void
  disabled: () => void
  enable: () => void
  destroy: () => void
}

let editor: EditorHandle | null = null
let applying = false

function themeName(): 'classic' | 'dark' {
  return isDark.value ? 'dark' : 'classic'
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

onMounted(async () => {
  const el = host.value
  if (!el) return
  const Vditor = await loadVditor()
  editor = new Vditor(
    el,
    vditorEditorOptions({
      value: model.value,
      placeholder: props.placeholder ?? t('form.markdown.placeholder'),
      lang: vditorLang(locale.value),
      theme: themeName(),
      compact: props.compact,
      hint: props.searchMentions
        ? {
            extend: [
              {
                key: '@',
                hint: async (value: string) => {
                  const items = (await props.searchMentions?.(value)) ?? []
                  return items.map((item) => ({
                    value: item.insert,
                    html: escapeHtml(item.label),
                  }))
                },
              },
            ],
          }
        : undefined,
      after: () => {
        if (props.disabled) editor?.disabled()
        else editor?.enable()
      },
      onInput: (value) => {
        applying = true
        model.value = value
        queueMicrotask(() => {
          applying = false
        })
      },
    }),
  )
})

watch(model, (value) => {
  if (applying || !editor) return
  if (editor.getValue() === value) return
  editor.setValue(value, true)
})

watch(
  () => props.disabled,
  (disabled) => {
    if (!editor) return
    if (disabled) editor.disabled()
    else editor.enable()
  },
)

watch(isDark, (dark) => {
  editor?.setTheme(dark ? 'dark' : 'classic', vditorContentTheme(dark ? 'dark' : 'classic'))
})

onUnmounted(() => {
  editor?.destroy()
  editor = null
})
</script>

<template>
  <div
    ref="host"
    class="markdown-editor"
    :class="disabled && 'opacity-60'"
    :aria-disabled="disabled ? 'true' : undefined"
  />
</template>
