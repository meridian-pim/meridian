<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import CrashReportPanel from '@/components/admin/CrashReportPanel.vue'
import ErrorLogPanel from '@/components/admin/ErrorLogPanel.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const { t } = useI18n()
</script>

<template>
  <AdminPage :title="t('admin.logs.title')">
    <Tabs default-value="errors" class="min-w-0 gap-4">
      <TabsList
        :aria-label="t('admin.logs.title')"
        class="max-w-full shrink-0 justify-start overflow-x-auto overscroll-x-contain"
      >
        <TabsTrigger value="errors">{{ t('admin.logs.errors') }}</TabsTrigger>
        <TabsTrigger value="crashes">{{ t('admin.logs.crashes') }}</TabsTrigger>
      </TabsList>
      <TabsContent value="errors"><ErrorLogPanel /></TabsContent>
      <TabsContent value="crashes"><CrashReportPanel /></TabsContent>
    </Tabs>
  </AdminPage>
</template>
