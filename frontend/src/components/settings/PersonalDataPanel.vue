<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import CollectionsPanel from '@/components/admin/CollectionsPanel.vue'
import HistoryPanel from '@/components/admin/HistoryPanel.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
</script>

<template>
  <section class="flex min-w-0 flex-col gap-4">
    <h2 class="text-content text-base font-medium">{{ t('app.settings.section.data') }}</h2>
    <Tabs
      :model-value="route.query.tab === 'history' ? 'history' : 'collections'"
      @update:model-value="router.replace({ query: { ...route.query, tab: String($event) } })"
    >
      <TabsList>
        <TabsTrigger value="collections">{{ t('app.settings.collections') }}</TabsTrigger>
        <TabsTrigger value="history">{{ t('common.action.history') }}</TabsTrigger>
      </TabsList>
      <TabsContent value="collections" class="mt-4 min-w-0">
        <CollectionsPanel />
      </TabsContent>
      <TabsContent value="history" class="mt-4 min-w-0">
        <HistoryPanel />
      </TabsContent>
    </Tabs>
  </section>
</template>
