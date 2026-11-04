import { createI18n } from 'vue-i18n'

import type { LocalePreference } from '@/api/types'
import enUS from '@/locales/en-US'
import zhCN from '@/locales/zh-CN'

export type AppLocale = 'zh-CN' | 'en-US'

export function detectLocale(): AppLocale {
  const language = navigator.language
  if (language === 'en' || language.startsWith('en-')) return 'en-US'
  return 'zh-CN'
}

export function resolveLocalePreference(preference: LocalePreference): AppLocale {
  return preference === 'auto' ? detectLocale() : preference
}

export const i18n = createI18n({
  legacy: false,
  locale: detectLocale(),
  fallbackLocale: 'zh-CN',
  missingWarn: false,
  fallbackWarn: false,
  messages: {
    'zh-CN': zhCN,
    'en-US': enUS,
  },
})
