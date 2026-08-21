<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { TrashEntryKind, TrashEntryOut } from '@/api/trash'
import { displayTrashTitle, TRASH_KINDS } from '@/components/trash/kinds'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{
  items: TrashEntryOut[]
}>()

const emit = defineEmits<{
  restore: [entry: TrashEntryOut]
}>()

const { t, locale } = useI18n()
const auth = useAuthStore()

const groups = computed(() => {
  const buckets = new Map<TrashEntryKind, TrashEntryOut[]>()
  for (const kind of TRASH_KINDS) buckets.set(kind, [])
  for (const item of props.items) {
    const bucket = buckets.get(item.type) ?? buckets.get('other')
    bucket?.push(item)
  }
  return TRASH_KINDS.map((kind) => ({ kind, items: buckets.get(kind) ?? [] })).filter(
    (group) => group.items.length > 0,
  )
})

function formatDeletedAt(value: string | null | undefined): string {
  if (!value) return t('app.trash.unknownTime')
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return t('app.trash.unknownTime')
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: auth.user?.default_tzid || 'UTC',
  }).format(date)
}
</script>

<template>
  <div>
    <section v-for="group in groups" :key="group.kind" class="border-border-subtle border-b last:border-b-0">
      <h2 class="text-content bg-surface-sunken px-4 py-2 text-xs font-medium">
        {{ t(`app.trash.kind.${group.kind}`) }}
      </h2>
      <ul>
        <li
          v-for="entry in group.items"
          :key="`${entry.type}:${entry.id}`"
          :data-kind="entry.type"
          class="border-border-subtle flex h-10 items-center gap-3 border-b px-4 last:border-b-0"
        >
          <Badge variant="secondary">{{ t(`app.trash.kind.${entry.type}`) }}</Badge>
          <span class="text-content min-w-0 flex-1 truncate text-sm">
            {{ displayTrashTitle(entry.title, t('app.trash.untitled')) }}
          </span>
          <span class="text-content-muted shrink-0 text-xs tabular-nums">
            {{ formatDeletedAt(entry.deleted_at) }}
          </span>
          <Button type="button" size="sm" variant="outline" @click="emit('restore', entry)">
            {{ t('common.action.restore') }}
          </Button>
        </li>
      </ul>
    </section>
  </div>
</template>
