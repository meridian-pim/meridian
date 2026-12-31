<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { useMediaQuery } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { Plus, ChevronDown } from '@lucide/vue'

import { useUiStore } from '@/stores/ui'
import CreateMenu from '@/components/shell/CreateMenu.vue'
import { Button } from '@/components/ui/button'

const desktop = useMediaQuery('(min-width: 768px)')
const ui = useUiStore()
const { t } = useI18n()
</script>

<template>
  <div v-if="!desktop" class="md:hidden">
    <Button
      size="icon"
      :disabled="readOnly"
      @click="ui.quickOpen = true"
      class="z-topbar fixed right-4 bottom-[calc(var(--mobile-tabbar-height)+var(--safe-bottom)+1rem)] size-12 rounded-full shadow-overlay"
      :aria-label="t('app.shell.new')"
    >
      <Plus class="size-6" />
    </Button>
    <CreateMenu surface="mobile">
      <Button
        size="icon-sm"
        variant="outline"
        class="z-topbar fixed right-20 bottom-[calc(var(--mobile-tabbar-height)+var(--safe-bottom)+1.5rem)] rounded-full"
        :disabled="readOnly"
        :aria-label="t('app.quick.full')"
        ><ChevronDown
      /></Button>
    </CreateMenu>
  </div>
</template>
