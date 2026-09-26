<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import ErrorLogPanel from '@/components/admin/ErrorLogPanel.vue'

const { t } = useI18n()
</script>

<template>
  <AdminPage :title="t('admin.logs.title')">
    <ErrorLogPanel />
  </AdminPage>
</template>
