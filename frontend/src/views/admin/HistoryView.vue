<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import AuditPanel from '@/components/admin/AuditPanel.vue'
import HistoryPanel from '@/components/admin/HistoryPanel.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const { t } = useI18n()
</script>

<template>
  <AdminPage :title="t('admin.history.title')">
    <Tabs default-value="all">
      <TabsList>
        <TabsTrigger value="all">{{ t('admin.history.all') }}</TabsTrigger>
        <TabsTrigger value="deleted">{{ t('admin.history.deleted') }}</TabsTrigger>
        <TabsTrigger value="audit">{{ t('admin.history.audit') }}</TabsTrigger>
      </TabsList>
      <TabsContent value="all" class="mt-4">
        <HistoryPanel />
      </TabsContent>
      <TabsContent value="deleted" class="mt-4">
        <HistoryPanel deleted-only />
      </TabsContent>
      <TabsContent value="audit" class="mt-4">
        <AuditPanel />
      </TabsContent>
    </Tabs>
  </AdminPage>
</template>
