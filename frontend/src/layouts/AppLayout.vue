<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import CalendarCollectionNav from '@/components/calendar/CalendarCollectionNav.vue'
import AppShell from '@/components/shell/AppShell.vue'

const route = useRoute()
const showCalendarCollections = computed(
  () => route.name === 'app-calendar' || route.name === 'app-tasks',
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
