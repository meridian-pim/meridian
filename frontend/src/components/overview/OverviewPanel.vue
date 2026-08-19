<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'

defineProps<{
  title: string
  pending: boolean
  refreshing: boolean
  errorMessage: string | null
  empty: boolean
  emptyDescription: string
  emptyActionLabel: string
  emptyTo: RouteLocationRaw
}>()

const emit = defineEmits<{
  retry: []
}>()
</script>

<template>
  <section class="min-w-0">
    <h2 class="text-content px-4 py-3 text-base font-medium">{{ title }}</h2>
    <ListSkeleton v-if="pending" :rows="4" />
    <ErrorState v-else-if="errorMessage" :message="errorMessage" @retry="emit('retry')" />
    <RefreshingFrame v-else :refreshing="refreshing">
      <EmptyState
        v-if="empty"
        :description="emptyDescription"
        :action-label="emptyActionLabel"
        :action-to="emptyTo"
      />
      <ul v-else>
        <slot />
      </ul>
    </RefreshingFrame>
  </section>
</template>
