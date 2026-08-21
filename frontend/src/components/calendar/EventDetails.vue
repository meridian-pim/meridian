<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Lock } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { isReadonlyCollection, type Collection } from '@/api/collections'
import { fetchEvent, type EventOccurrenceOut } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import LinkedText from '@/components/common/LinkedText.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

import { formatEventWhen } from './eventTime'

const props = defineProps<{
  occurrence: EventOccurrenceOut
  collection?: Collection
  timeZone: string
}>()

const emit = defineEmits<{ edit: [] }>()
const { t, locale } = useI18n()

const eventQuery = useQuery({
  queryKey: computed(() => queryKeys.events.detail(props.occurrence.id)),
  queryFn: ({ signal }) => fetchEvent(props.occurrence.id, signal),
})

const readOnly = computed(() => (props.collection ? isReadonlyCollection(props.collection) : false))
const event = computed(() => eventQuery.data.value ?? null)
const pending = computed(() => eventQuery.isPending.value)
const error = computed(() => eventQuery.error.value)
const when = computed(() =>
  formatEventWhen(
    props.occurrence.instance_start,
    props.occurrence.instance_end,
    props.occurrence.is_all_day,
    props.timeZone,
    locale.value,
  ),
)
</script>

<template>
  <ListSkeleton v-if="pending" :rows="5" />
  <ErrorState
    v-else-if="error"
    :message="error instanceof Error ? error.message : t('common.error.generic')"
    @retry="eventQuery.refetch()"
  />
  <div v-else-if="event" class="flex flex-col gap-4">
    <div class="flex items-start justify-between gap-3">
      <h3 class="text-content text-lg font-semibold">
        <LinkedText
          :text="event.summary || t('app.calendar.untitled')"
          resource-kind="event"
        />
      </h3>
      <Lock v-if="readOnly" class="text-readonly size-4 shrink-0" />
    </div>
    <dl class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-2 text-sm">
      <dt class="text-content-muted">{{ t('app.calendar.details.time') }}</dt>
      <dd class="text-content tabular-nums">{{ when }}</dd>
      <template v-if="collection">
        <dt class="text-content-muted">{{ t('app.calendar.preview.calendar') }}</dt>
        <dd class="text-content">{{ collection.name }}</dd>
      </template>
      <template v-if="event.location">
        <dt class="text-content-muted">{{ t('app.calendar.preview.location') }}</dt>
        <dd class="text-content">{{ event.location }}</dd>
      </template>
      <template v-if="event.status">
        <dt class="text-content-muted">{{ t('app.calendar.editor.status') }}</dt>
        <dd class="text-content">{{ event.status }}</dd>
      </template>
    </dl>
    <div v-if="event.tags.length" class="flex flex-wrap gap-1">
      <RouterLink
        v-for="tag in event.tags"
        :key="tag"
        :to="{ name: 'app-search', query: { kind: 'event', tag } }"
      >
        <Badge variant="secondary">#{{ tag }}</Badge>
      </RouterLink>
    </div>
    <div v-if="event.description" class="bg-surface-sunken text-content rounded-lg p-3 text-sm">
      <LinkedText :text="event.description" resource-kind="event" multiline />
    </div>
    <Button v-if="!readOnly" type="button" class="self-start" @click="emit('edit')">
      {{ t('app.calendar.preview.edit') }}
    </Button>
  </div>
</template>
