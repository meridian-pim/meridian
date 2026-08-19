<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import ExternalSyncPanel from '@/components/admin/ExternalSyncPanel.vue'

const { t } = useI18n()
</script>

<template>
  <AdminPage :title="t('admin.sync.title')">
    <ExternalSyncPanel />
  </AdminPage>
</template>
