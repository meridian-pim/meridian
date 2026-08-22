import { useI18n } from 'vue-i18n'

import { formatDurationParts } from '@/lib/timeDuration'

export function useTimeDuration() {
  const { t } = useI18n()

  function format(ms: number): string {
    const { h, m } = formatDurationParts(ms)
    if (h > 0 && m > 0) return t('app.time.duration.hm', { h, m })
    if (h > 0) return t('app.time.duration.h', { h })
    return t('app.time.duration.m', { m })
  }

  return { format }
}
