<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import SyncRunsPanel from '@/components/admin/SyncRunsPanel.vue'

const { t } = useI18n()
</script>

<template>
  <AdminPage :title="t('admin.nav.externalSync')">
    <SyncRunsPanel />
  </AdminPage>
</template>
