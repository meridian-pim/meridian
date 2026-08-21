<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import CommandPaletteBody from '@/components/shell/CommandPaletteBody.vue'
import { CommandDialog } from '@/components/ui/command'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
</script>

<template>
  <CommandDialog
    v-model:open="ui.commandPaletteOpen"
    :title="t('app.shell.command.title')"
    :description="t('app.shell.command.description')"
  >
    <CommandPaletteBody />
  </CommandDialog>
</template>
