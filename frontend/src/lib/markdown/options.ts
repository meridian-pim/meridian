/// <reference path="../../../node_modules/vditor/dist/types/index.d.ts" />

import { VDITOR_CDN } from '@/lib/markdown/cdn'

const GFM_TOOLBAR = [
  'headings',
  'bold',
  'italic',
  'strike',
  '|',
  'list',
  'ordered-list',
  'check',
  '|',
  'quote',
  'line',
  'code',
  'inline-code',
  'table',
  'link',
  '|',
  'undo',
  'redo',
  '|',
  'edit-mode',
] as const

const markdownConfig = {
  sanitize: true,
  mathBlockPreview: false,
  footnotes: false,
  toc: false,
  mark: true,
  callout: false,
} satisfies IMarkdownConfig

export function vditorLang(locale: string): keyof II18n {
  return locale.toLowerCase().startsWith('zh') ? 'zh_CN' : 'en_US'
}

export function vditorEditorOptions(input: {
  value: string
  placeholder: string
  lang: keyof II18n
  theme: 'classic' | 'dark'
  after: () => void
  onInput: (value: string) => void
  hint?: IHint
}): IOptions {
  return {
    cdn: VDITOR_CDN,
    value: input.value,
    placeholder: input.placeholder,
    lang: input.lang,
    theme: input.theme,
    mode: 'wysiwyg',
    height: 220,
    minHeight: 160,
    cache: { enable: false },
    outline: { enable: false, position: 'left' },
    toolbar: [...GFM_TOOLBAR],
    toolbarConfig: { pin: true },
    counter: { enable: false },
    preview: {
      hljs: { enable: false },
      markdown: markdownConfig,
      math: { engine: 'KaTeX', inlineDigit: false, macros: {} },
      render: { media: { enable: false } },
    },
    hint: {
      emoji: {},
      emojiPath: `${VDITOR_CDN}/dist/images/emoji`,
      parse: false,
      ...input.hint,
    },
    upload: {
      max: 0,
      validate: () => 'disabled',
      handler: () => 'disabled',
      handleDataUrl: () => '',
    },
    after: input.after,
    input: input.onInput,
  }
}

export function vditorPreviewOptions(input: {
  lang: keyof II18n
  theme: 'dark' | 'light'
}): IPreviewOptions {
  return {
    cdn: VDITOR_CDN,
    mode: input.theme,
    lang: input.lang,
    hljs: { enable: false },
    markdown: markdownConfig,
    speech: { enable: false },
    render: { media: { enable: false } },
    emojiPath: `${VDITOR_CDN}/dist/images/emoji`,
  }
}
