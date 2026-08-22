<script setup lang="ts">
import { computed, ref } from 'vue'
import { useNow } from '@vueuse/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Square, Timer } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { isApiError } from '@/api/client'
import { fetchTags } from '@/api/tags'
import {
  createTimeRecord,
  fetchRunningTimeRecords,
  patchTimeRecord,
  type TimeRecordOut,
} from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ensureNotificationPermission } from '@/composables/useTimeReminders'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { useToast } from '@/composables/useToast'
import { recordDurationMs } from '@/lib/timeDuration'
import { tagsFromDescription } from '@/lib/timeTags'

const { t } = useI18n()
const toasts = useToast()
const { format } = useTimeDuration()
const now = useNow({ interval: 1000 })
const queryClient = useQueryClient()
const description = ref('')

const runningQuery = useQuery({
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
})

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const running = computed(() => runningQuery.data.value ?? [])

const suggestions = computed(() => {
  const typed = tagsFromDescription(description.value)
  const lastHash = description.value.match(/#([^\s#]*)$/)
  if (!lastHash) return []
  const prefix = lastHash[1]?.toLowerCase() ?? ''
  return (tagsQuery.data.value?.items ?? [])
    .map((tag) => tag.name)
    .filter((name) => !typed.includes(name) && name.toLowerCase().startsWith(prefix))
    .slice(0, 6)
})

function applyTag(name: string): void {
  description.value = description.value.replace(/#([^\s#]*)$/, `#${name} `)
}

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
}

const start = useMutation({
  mutationFn: async () => {
    await ensureNotificationPermission()
    return createTimeRecord({ description: description.value })
  },
  onSuccess: () => {
    description.value = ''
    invalidate()
  },
  onError: (error) => {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  },
})

const stop = useMutation({
  mutationFn: (row: TimeRecordOut) =>
    patchTimeRecord(row.id, { ended_at: new Date().toISOString() }),
  onSuccess: invalidate,
  onError: (error) => {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  },
})

const starting = computed(() => start.isPending.value)
</script>

<template>
  <div class="flex flex-col gap-2">
    <form class="flex flex-wrap items-center gap-2" @submit.prevent="start.mutate()">
      <Input
        v-model="description"
        class="min-w-48 flex-1"
        :placeholder="t('app.time.descriptionPlaceholder')"
      />
      <Button type="submit" :disabled="starting">
        <Timer class="size-4" />
        {{ t('app.time.start') }}
      </Button>
    </form>
    <div v-if="suggestions.length" class="flex flex-wrap gap-1">
      <Button
        v-for="name in suggestions"
        :key="name"
        type="button"
        size="xs"
        variant="secondary"
        @click="applyTag(name)"
      >
        #{{ name }}
      </Button>
    </div>
    <ul v-if="running.length" class="flex flex-col gap-1">
      <li
        v-for="row in running"
        :key="row.id"
        class="bg-surface-sunken flex items-center justify-between gap-2 rounded-md px-3 py-2"
      >
        <span class="text-content min-w-0 truncate text-sm">
          {{ row.description || row.linked_summary || t('app.time.untitled') }}
        </span>
        <span class="text-brand tabular-nums text-sm">
          {{ format(recordDurationMs(row.started_at, row.ended_at, now)) }}
        </span>
        <Button type="button" size="sm" variant="outline" @click="stop.mutate(row)">
          <Square class="size-4" />
          {{ t('app.time.stop') }}
        </Button>
      </li>
    </ul>
  </div>
</template>
