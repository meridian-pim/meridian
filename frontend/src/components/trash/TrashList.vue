<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { TrashEntryOut } from '@/api/trash'
import { displayTrashTitle } from '@/components/trash/kinds'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { readOnly } from '@/lib/offlineAccess'
import { formatCivilDateLabel, formatDateTimeLabel, formatYmdInZone } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{
  items: TrashEntryOut[]
  restoring?: boolean
}>()

const emit = defineEmits<{
  restore: [entry: TrashEntryOut]
}>()

const { t, locale } = useI18n()
const auth = useAuthStore()

const zone = computed(() => auth.user?.default_tzid || 'UTC')
const groups = computed(() => {
  const byDate = new Map<string, TrashEntryOut[]>()
  for (const item of props.items) {
    const date = new Date(item.deleted_at ?? '')
    const key = Number.isNaN(date.getTime()) ? '' : formatYmdInZone(date, zone.value)
    const group = byDate.get(key)
    if (group) group.push(item)
    else byDate.set(key, [item])
  }
  return byDate
})

const clock = computed(
  () =>
    new Intl.DateTimeFormat(locale.value, {
      hour: '2-digit',
      minute: '2-digit',
      timeZone: zone.value,
    }),
)

function formatDeletedAt(value: string | null | undefined): string {
  if (!value) return t('app.trash.unknownTime')
  const formatted = formatDateTimeLabel(value, locale.value, zone.value)
  return formatted === value ? t('app.trash.unknownTime') : formatted
}
</script>

<template>
  <div>
    <section v-for="[day, entries] in groups" :key="day">
      <h2 class="bg-muted px-4 py-2 text-sm font-medium">
        {{
          day
            ? formatCivilDateLabel(day, locale, zone, { weekday: 'short' })
            : t('app.trash.unknownTime')
        }}
      </h2>
      <ul>
        <li
          v-for="entry in entries"
          :key="`${entry.type}:${entry.id}`"
          :data-kind="entry.type"
          class="border-border-subtle grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 border-b px-4 py-2 sm:flex last:border-b-0"
        >
          <Badge variant="secondary">{{ t(`app.trash.kind.${entry.type}`) }}</Badge>
          <span class="text-content min-w-0 flex-1 truncate text-sm">
            {{ displayTrashTitle(entry.title, t('app.trash.untitled')) }}
          </span>
          <span class="text-content-muted col-span-3 row-start-2 text-sm tabular-nums">
            <span class="sr-only"
              >{{ t('app.trash.deletedAt') }} {{ formatDeletedAt(entry.deleted_at) }}</span
            >
            <time v-if="day && entry.deleted_at" aria-hidden="true" :datetime="entry.deleted_at">{{
              clock.format(new Date(entry.deleted_at))
            }}</time>
          </span>
          <Button
            v-if="['event', 'task', 'contact'].includes(entry.type)"
            :disabled="restoring || readOnly"
            type="button"
            size="sm"
            variant="outline"
            @click="emit('restore', entry)"
          >
            {{ t('common.action.restore') }}
          </Button>
          <span v-else class="text-content-muted text-sm">{{ t('app.trash.unsupported') }}</span>
        </li>
      </ul>
    </section>
  </div>
</template>
