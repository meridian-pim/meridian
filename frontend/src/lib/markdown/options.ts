import type {} from 'vditor'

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

const COMMENT_TOOLBAR = [
  'bold',
  'italic',
  '|',
  'list',
  'ordered-list',
  'quote',
  'inline-code',
  'link',
  '|',
  'undo',
  'redo',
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

export function vditorContentTheme(chrome: 'classic' | 'dark' | 'light'): 'dark' | 'light' {
  return chrome === 'dark' ? 'dark' : 'light'
}

const CONTENT_THEME_PATH = `${VDITOR_CDN}/dist/css/content-theme`

function previewTheme(current: 'dark' | 'light'): IPreviewTheme {
  return { current, path: CONTENT_THEME_PATH }
}

export function vditorEditorOptions(input: {
  value: string
  placeholder: string
  lang: keyof II18n
  theme: 'classic' | 'dark'
  compact?: boolean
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
    height: input.compact ? 132 : 220,
    minHeight: input.compact ? 96 : 160,
    cache: { enable: false },
    outline: { enable: false, position: 'left' },
    toolbar: [...(input.compact ? COMMENT_TOOLBAR : GFM_TOOLBAR)],
    toolbarConfig: { pin: true },
    counter: { enable: false },
    preview: {
      hljs: { enable: false },
      markdown: markdownConfig,
      math: { engine: 'KaTeX', inlineDigit: false, macros: {} },
      render: { media: { enable: false } },
      theme: previewTheme(vditorContentTheme(input.theme)),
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
    lang: input.lang,
    // IPreviewOptions.mode 是 mermaid/图表配色，必填；正文颜色走 theme.current。
    mode: input.theme,
    hljs: { enable: false },
    markdown: markdownConfig,
    speech: { enable: false },
    render: { media: { enable: false } },
    emojiPath: `${VDITOR_CDN}/dist/images/emoji`,
    theme: previewTheme(input.theme),
  }
}
