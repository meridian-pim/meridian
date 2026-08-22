<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import CalendarCollectionNav from '@/components/calendar/CalendarCollectionNav.vue'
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
</script>

<template>
  <AppShell variant="app">
    <template v-if="showCalendarCollections" #collections>
      <CalendarCollectionNav />
    </template>
    <RouterView />
  </AppShell>
</template>
