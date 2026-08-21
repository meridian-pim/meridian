<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'

import type { UnstructuredPropertyOut } from '@/api/contacts'
import { otherInfoProperties } from '@/components/contacts/fields'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'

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
    <Collapsible :default-open="false">
      <CollapsibleTrigger as-child>
        <Button type="button" variant="ghost" size="sm" class="w-full justify-between px-0">
          <h3 class="text-base font-medium">{{ t('app.contacts.otherInfo.title') }}</h3>
          <ChevronDown class="size-4" />
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent class="flex flex-col gap-2">
        <p class="text-content-muted text-xs">{{ t('app.contacts.otherInfo.hint') }}</p>
        <ul class="text-content-muted break-all font-mono text-xs">
          <li v-for="(item, index) in items" :key="`${item.name}-${index}`">
            {{ item.name }}: {{ item.value }}
          </li>
        </ul>
      </CollapsibleContent>
    </Collapsible>
  </section>
</template>
