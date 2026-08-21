<script setup lang="ts">
import { computed } from 'vue'
import { Lock } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { isReadonlyCollection, type Collection } from '@/api/collections'
import type { EventOccurrenceOut } from '@/api/events'
import { Button } from '@/components/ui/button'
import { formatEventWhen } from './eventTime'

const props = defineProps<{
  occurrence: EventOccurrenceOut
  collection: Collection | undefined
  timeZone: string
}>()

const emit = defineEmits<{
  edit: []
  delete: []
  details: []
  copy: []
  'view-source': []
}>()

const { t, locale } = useI18n()

const readOnly = computed(() =>
  props.collection ? isReadonlyCollection(props.collection) : true,
)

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
  <div class="flex flex-col gap-3" data-testid="event-preview">
    <div class="flex items-start justify-between gap-2">
      <h3 class="text-content min-w-0 break-words text-sm font-medium whitespace-normal">
        {{ occurrence.summary || t('app.calendar.untitled') }}
      </h3>
      <Lock
        v-if="readOnly"
        class="text-readonly size-3 shrink-0"
        :aria-label="t('app.calendar.readonlyLock')"
      />
    </div>
    <p class="text-content-muted text-xs tabular-nums">{{ when }}</p>
    <p v-if="occurrence.location" class="text-content-muted text-xs">
      {{ t('app.calendar.preview.location') }}: {{ occurrence.location }}
    </p>
    <p v-if="collection" class="text-content-muted text-xs">
      {{ t('app.calendar.preview.calendar') }}: {{ collection.name }}
    </p>
    <div class="flex flex-wrap gap-2">
      <Button type="button" size="sm" variant="outline" @click="emit('details')">
        {{ t('app.calendar.preview.details') }}
      </Button>
      <template v-if="!readOnly">
        <Button type="button" size="sm" @click="emit('edit')">
          {{ t('app.calendar.preview.edit') }}
        </Button>
        <Button type="button" size="sm" variant="destructive" @click="emit('delete')">
          {{ t('app.calendar.preview.delete') }}
        </Button>
      </template>
      <template v-else>
        <Button type="button" size="sm" variant="outline" @click="emit('view-source')">
          {{ t('app.calendar.preview.viewSource') }}
        </Button>
        <Button type="button" size="sm" @click="emit('copy')">
          {{ t('app.calendar.preview.copy') }}
        </Button>
      </template>
    </div>
  </div>
</template>
