<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Plus } from '@lucide/vue'

import CreateMenu from '@/components/shell/CreateMenu.vue'
import { Button } from '@/components/ui/button'

const { t } = useI18n()
</script>

<template>
  <CreateMenu surface="mobile">
    <Button
      size="icon"
      class="z-topbar fixed right-4 bottom-[calc(var(--mobile-tabbar-height)+var(--safe-bottom)+1rem)] size-12 rounded-full shadow-overlay"
      :aria-label="t('app.shell.new')"
    >
      <Plus class="size-6" />
    </Button>
  </CreateMenu>
</template>
