<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import DavClientsPanel from '@/components/admin/DavClientsPanel.vue'

const { t } = useI18n()
</script>

<template>
  <AdminPage :title="t('admin.nav.dav')">
    <DavClientsPanel />
  </AdminPage>
</template>
