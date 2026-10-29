<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import type { TrashEntryOut } from '@/api/trash'
import { displayTrashTitle } from '@/components/trash/kinds'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { formatDateTimeLabel } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{
  items: TrashEntryOut[]
}>()

const emit = defineEmits<{
  restore: [entry: TrashEntryOut]
}>()

const { t, locale } = useI18n()
const auth = useAuthStore()

function formatDeletedAt(value: string | null | undefined): string {
  if (!value) return t('app.trash.unknownTime')
  const formatted = formatDateTimeLabel(value, locale.value, auth.user?.default_tzid || 'UTC')
  return formatted === value ? t('app.trash.unknownTime') : formatted
}
</script>

<template>
  <div>
    <ul>
      <li
        v-for="entry in items"
        :key="`${entry.type}:${entry.id}`"
        :data-kind="entry.type"
        class="border-border-subtle flex min-h-10 items-center gap-3 border-b px-4 py-1 last:border-b-0"
      >
        <Badge variant="secondary">{{ t(`app.trash.kind.${entry.type}`) }}</Badge>
        <span class="text-content min-w-0 flex-1 truncate text-sm">
          {{ displayTrashTitle(entry.title, t('app.trash.untitled')) }}
        </span>
        <span class="text-content-muted shrink-0 text-xs tabular-nums">
          <span>{{ t('app.trash.deletedAt') }}: </span>{{ formatDeletedAt(entry.deleted_at) }}
        </span>
        <Button type="button" size="sm" variant="outline" @click="emit('restore', entry)">
          {{ t('common.action.restore') }}
        </Button>
      </li>
    </ul>
  </div>
</template>
