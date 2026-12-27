<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import AuditPanel from '@/components/admin/AuditPanel.vue'

const { t } = useI18n()
</script>

<template>
  <AdminPage :title="t('admin.history.audit')">
    <AuditPanel />
  </AdminPage>
</template>
