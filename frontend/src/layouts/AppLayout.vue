<script setup lang="ts">
import CalendarCollectionNav from '@/components/calendar/CalendarCollectionNav.vue'
import AppShell from '@/components/shell/AppShell.vue'
</script>

<template>
  <AppShell variant="app">
    <template #collections>
      <CalendarCollectionNav />
    </template>
    <RouterView />
  </AppShell>
</template>
