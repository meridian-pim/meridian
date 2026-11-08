<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { api, type Page } from '@/api/client'
import type { Collection } from '@/api/collections'
import type { EventOccurrenceOut } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import { fetchTasks, type TaskOccurrenceOut } from '@/api/tasks'
import { calendarQuery } from '@/components/calendar/date'
import { sourceLabel } from '@/components/calendar/calendarManage'
import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'
import { Button } from '@/components/ui/button'
import { DrawerHeader } from '@/components/ui/drawer'
import {
  addDaysYmd,
  dayBoundsIso,
  eventDayKey,
  formatCivilDateLabel,
  todayInZone,
} from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{
  open: boolean
  collection: Collection | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
}>()

const { t, locale } = useI18n()
const auth = useAuthStore()
const router = useRouter()

const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')
const collectionId = computed(() => props.collection?.id ?? null)
const enabled = computed(() => props.open && collectionId.value != null)

const bounds = computed(() => {
  const tz = timeZone.value
  const today = todayInZone(tz)
  return {
    start: dayBoundsIso(addDaysYmd(today, -7), tz).start,
    end: dayBoundsIso(addDaysYmd(today, 30), tz).end,
  }
})

const eventsQuery = useQuery({
  queryKey: computed(() =>
    queryKeys.events.list({
      calendars: collectionId.value != null ? [collectionId.value] : [],
      start: bounds.value.start,
      end: bounds.value.end,
      shape: 'page',
      limit: 8,
    }),
  ),
  meta: { syncReplaySafe: true },
  queryFn: ({ queryKey, signal }) => {
    const params = queryKey[1]
    const id = params.calendars?.[0]
    if (id == null) return Promise.resolve({ items: [], next_cursor: null })
    return api.get<Page<EventOccurrenceOut>>('/events', {
      query: {
        calendars: [id],
        start: params.start,
        end: params.end,
        limit: 8,
      },
      signal,
    })
  },
  enabled,
})

const tasksQuery = useQuery({
  queryKey: computed(() =>
    queryKeys.tasks.list({
      view: 'all',
      start: bounds.value.start,
      end: bounds.value.end,
      filters: { calendars: collectionId.value != null ? [collectionId.value] : [] },
      limit: 8,
    }),
  ),
  meta: { syncReplaySafe: true },
  queryFn: ({ queryKey, signal }) => {
    const params = queryKey[1]
    const id = (params.filters?.calendars as number[] | undefined)?.[0]
    if (id == null) return Promise.resolve({ items: [], next_cursor: null })
    return fetchTasks(
      {
        view: 'all',
        start: params.start,
        end: params.end,
        calendars: [id],
        limit: 8,
      },
      signal,
    )
  },
  enabled,
})

const events = computed(() => eventsQuery.data.value?.items ?? [])
const tasks = computed(() => tasksQuery.data.value?.items ?? [])

function titleOf(summary: string | null): string {
  const text = summary?.trim()
  return text && text.length > 0 ? text : t('app.calendar.untitled')
}

function eventWhen(item: EventOccurrenceOut): string {
  return formatCivilDateLabel(
    eventDayKey(item.instance_start, item.is_all_day, timeZone.value),
    locale.value,
    timeZone.value,
  )
}

function taskWhen(item: TaskOccurrenceOut): string | null {
  const raw = item.due ?? item.instance_start
  if (!raw) return null
  return formatCivilDateLabel(
    eventDayKey(raw, item.is_all_day, timeZone.value),
    locale.value,
    timeZone.value,
  )
}

function close(): void {
  emit('update:open', false)
}

function openEvent(item: EventOccurrenceOut): void {
  close()
  const date = eventDayKey(item.instance_start, item.is_all_day, timeZone.value)
  void router.push({ name: 'app-calendar', query: calendarQuery('day', date, item.id) })
}

function openTask(item: TaskOccurrenceOut): void {
  close()
  void router.push({ name: 'app-tasks', query: { id: String(item.id) } })
}
</script>

<template>
  <ResponsiveDetailPanel
    :open="open && collection != null"
    :split="false"
    :aria-label="t('app.calendar.collectionDetail.title')"
    @update:open="emit('update:open', $event)"
  >
    <div v-if="collection" class="flex h-full min-h-0 flex-col" data-testid="collection-detail">
      <DrawerHeader class="flex-row items-center">
        <h2 class="text-foreground font-semibold">
          {{ t('app.calendar.collectionDetail.title') }}
        </h2>
        <Button type="button" variant="ghost" size="sm" class="ml-auto" @click="close">
          {{ t('common.action.close') }}
        </Button>
      </DrawerHeader>
      <div class="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
        <div class="flex items-center gap-2">
          <span
            class="size-3 shrink-0 rounded-full"
            :class="!collection.color && 'bg-surface-sunken'"
            :style="collection.color ? { backgroundColor: collection.color } : undefined"
          />
          <p class="text-content truncate font-medium">{{ collection.name }}</p>
        </div>
        <p class="text-content-muted mt-1 text-sm">
          {{ t(sourceLabel(collection)) }}
          · {{ t('app.calendar.manage.count', { n: collection.resource_count }) }}
          <template v-if="collection.calendar_timezone">
            · {{ collection.calendar_timezone }}
          </template>
        </p>

        <h3 class="text-content mt-6 text-sm font-medium">
          {{ t('app.calendar.collectionDetail.events') }}
        </h3>
        <p
          v-if="!eventsQuery.isPending && events.length === 0"
          class="text-content-muted mt-2 text-sm"
        >
          {{ t('app.calendar.collectionDetail.emptyEvents') }}
        </p>
        <ul v-else-if="events.length" class="mt-1">
          <li v-for="item in events" :key="`${item.id}:${item.recurrence_id ?? ''}`">
            <button
              type="button"
              class="flex w-full items-baseline justify-between gap-2 py-1.5 text-left text-sm"
              @click="openEvent(item)"
            >
              <span class="text-content truncate">{{ titleOf(item.summary) }}</span>
              <span class="text-content-muted shrink-0 tabular-nums">{{ eventWhen(item) }}</span>
            </button>
          </li>
        </ul>

        <h3 class="text-content mt-6 text-sm font-medium">
          {{ t('app.calendar.collectionDetail.tasks') }}
        </h3>
        <p
          v-if="!tasksQuery.isPending && tasks.length === 0"
          class="text-content-muted mt-2 text-sm"
        >
          {{ t('app.calendar.collectionDetail.emptyTasks') }}
        </p>
        <ul v-else-if="tasks.length" class="mt-1">
          <li v-for="item in tasks" :key="`${item.id}:${item.recurrence_id ?? ''}`">
            <button
              type="button"
              class="flex w-full items-baseline justify-between gap-2 py-1.5 text-left text-sm"
              @click="openTask(item)"
            >
              <span class="text-content truncate">{{ titleOf(item.summary) }}</span>
              <span v-if="taskWhen(item)" class="text-content-muted shrink-0 tabular-nums">
                {{ taskWhen(item) }}
              </span>
            </button>
          </li>
        </ul>
      </div>
    </div>
  </ResponsiveDetailPanel>
</template>
