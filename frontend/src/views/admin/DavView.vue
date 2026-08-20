<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import CollectionsPanel from '@/components/admin/CollectionsPanel.vue'
import DavClientsPanel from '@/components/admin/DavClientsPanel.vue'
import ResourceViewerDialog from '@/components/admin/ResourceViewerDialog.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
const toasts = useToast()
const resourceIdInput = ref('')
const viewerOpen = ref(false)
const viewerResourceId = ref<number | null>(null)

function openResourceById(): void {
  const n = Number.parseInt(resourceIdInput.value.trim(), 10)
  if (!Number.isInteger(n) || n <= 0) {
    toasts.error(t('admin.dav.invalidResourceId'))
    return
  }
  viewerResourceId.value = n
  viewerOpen.value = true
}
</script>

<template>
  <AdminPage :title="t('admin.dav.title')">
    <div class="flex flex-wrap items-end gap-2">
      <div class="flex flex-col gap-1">
        <Label for="admin-resource-id">{{ t('admin.dav.resourceId') }}</Label>
        <Input id="admin-resource-id" v-model="resourceIdInput" class="w-40" />
      </div>
      <Button type="button" size="sm" variant="outline" @click="openResourceById">
        {{ t('admin.dav.openResource') }}
      </Button>
    </div>
    <CollectionsPanel />
    <DavClientsPanel />
    <ResourceViewerDialog
      :open="viewerOpen"
      :resource-id="viewerResourceId"
      @update:open="viewerOpen = $event"
    />
  </AdminPage>
</template>
