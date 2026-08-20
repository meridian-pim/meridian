<script setup lang="ts">
import type { UnstructuredPropertyOut } from '@/api/contacts'
import CustomFieldsEditor from '@/components/contacts/CustomFieldsEditor.vue'
import OtherInfoSection from '@/components/contacts/OtherInfoSection.vue'
import type { CustomFieldRow } from '@/components/contacts/fields'

defineProps<{
  rows: CustomFieldRow[]
  properties?: UnstructuredPropertyOut[] | null
}>()
</script>

<template>
  <div class="flex flex-col gap-4">
    <CustomFieldsEditor :model-value="rows" />
    <OtherInfoSection :properties="properties" />
  </div>
</template>
