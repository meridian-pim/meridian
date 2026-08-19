<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { UnstructuredPropertyOut } from '@/api/contacts'
import { otherInfoProperties } from '@/components/contacts/fields'

const props = defineProps<{
  properties?: UnstructuredPropertyOut[] | null
}>()

const { t } = useI18n()

const items = computed(() => otherInfoProperties(props.properties ?? undefined))
</script>

<template>
  <section
    v-if="items.length > 0"
    data-section="other-info"
    class="flex flex-col gap-2"
    :aria-label="t('app.contacts.otherInfo.title')"
  >
    <h3 class="text-base font-medium">{{ t('app.contacts.otherInfo.title') }}</h3>
    <p class="text-content-muted text-xs">{{ t('app.contacts.otherInfo.hint') }}</p>
    <ul class="text-content-muted font-mono text-xs">
      <li v-for="(item, index) in items" :key="`${item.name}-${index}`">
        {{ item.name }}: {{ item.value }}
      </li>
    </ul>
  </section>
</template>
