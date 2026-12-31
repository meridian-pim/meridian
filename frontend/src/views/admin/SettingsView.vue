<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import SettingsRegistry from '@/components/admin/SettingsRegistry.vue'

const { t } = useI18n()
</script>

<template>
  <AdminPage :title="t('admin.nav.settings')">
    <SettingsRegistry />
  </AdminPage>
</template>
