<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import type { Collection } from '@/api/collections'
import CalendarCollectionNav from '@/components/calendar/CalendarCollectionNav.vue'
import CollectionDetail from '@/components/calendar/CollectionDetail.vue'
import AppShell from '@/components/shell/AppShell.vue'
import { useLiveInvalidation } from '@/composables/useLiveInvalidation'
import { useTimeReminders } from '@/composables/useTimeReminders'

const route = useRoute()
useTimeReminders()
useLiveInvalidation()
const showCalendarCollections = computed(
  () =>
    route.name === 'app-calendar' || route.name === 'app-tasks' || route.name === 'app-time',
)

const detail = ref<Collection | null>(null)

watch(showCalendarCollections, (show) => {
  if (!show) detail.value = null
})
</script>

<template>
  <AppShell variant="app">
    <template v-if="showCalendarCollections" #collections>
      <CalendarCollectionNav @details="detail = $event" />
    </template>
    <div :class="showCalendarCollections && 'relative h-full min-h-0'">
      <RouterView />
      <CollectionDetail
        v-if="showCalendarCollections"
        :open="detail != null"
        :collection="detail"
        @update:open="(open) => !open && (detail = null)"
      />
    </div>
  </AppShell>
</template>
