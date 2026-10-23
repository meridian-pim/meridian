<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import type { Collection } from '@/api/collections'
import CalendarCollectionNav from '@/components/calendar/CalendarCollectionNav.vue'
import CollectionDetail from '@/components/calendar/CollectionDetail.vue'
import AddressbookCollectionNav from '@/components/contacts/AddressbookCollectionNav.vue'
import AppShell from '@/components/shell/AppShell.vue'
import CollectionsSelectAll from '@/components/shell/CollectionsSelectAll.vue'
import { useLiveInvalidation } from '@/composables/useLiveInvalidation'
import { useTimeReminders } from '@/composables/useTimeReminders'
import { useCalendarAlarmReminders } from '@/composables/useCalendarAlarmReminders'

const route = useRoute()
useTimeReminders()
useCalendarAlarmReminders()
useLiveInvalidation()
const showCalendarCollections = computed(
  () =>
    route.name === 'app-calendar' || route.name === 'app-tasks' || route.name === 'app-time',
)
const showAddressbookCollections = computed(() => route.name === 'app-contacts')
const collectionsLabelKey = computed(() =>
  showAddressbookCollections.value ? 'app.shell.addressbooks' : 'app.shell.calendars',
)

const detail = ref<Collection | null>(null)

watch(showCalendarCollections, (show) => {
  if (!show) detail.value = null
})
</script>

<template>
  <AppShell variant="app" :collections-label-key="collectionsLabelKey">
    <template v-if="showCalendarCollections" #collections-select-all>
      <CollectionsSelectAll kind="calendar" />
    </template>
    <template v-else-if="showAddressbookCollections" #collections-select-all>
      <CollectionsSelectAll kind="addressbook" />
    </template>
    <template v-if="showCalendarCollections" #collections>
      <CalendarCollectionNav @details="detail = $event" />
    </template>
    <template v-else-if="showAddressbookCollections" #collections>
      <AddressbookCollectionNav />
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
