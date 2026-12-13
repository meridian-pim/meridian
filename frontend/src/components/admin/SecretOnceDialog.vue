<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Copy } from '@lucide/vue'

import type { IssuedSecret } from '@/components/admin/secrets'
import { copyText } from '@/components/admin/copy'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { useToast } from '@/composables/useToast'

const issued = defineModel<IssuedSecret | null>({ default: null })

const { t } = useI18n()
const toasts = useToast()

const open = computed({
  get: () => issued.value != null,
  set: (value: boolean) => {
    if (!value) issued.value = null
  },
})

const titleKey = computed(() => {
  if (issued.value?.kind === 'mcp') return 'admin.secret.mcpTitle'
  if (issued.value?.kind === 'widget') return 'admin.secret.widgetTitle'
  if (issued.value?.kind === 'pluginApi') return 'admin.secret.pluginApiTitle'
  return 'admin.secret.davTitle'
})

const secretLabelKey = computed(() => {
  if (issued.value?.kind === 'mcp') return 'admin.secret.mcpSecret'
  if (issued.value?.kind === 'widget') return 'admin.secret.widgetSecret'
  if (issued.value?.kind === 'pluginApi') return 'admin.secret.pluginApiSecret'
  return 'admin.secret.davSecret'
})

async function onCopy(): Promise<void> {
  const secret = issued.value?.secret
  if (!secret) return
  if (await copyText(secret)) toasts.success(t('admin.action.copied'))
}

async function onCopyBoardUrl(): Promise<void> {
  const url = issued.value?.boardUrl
  if (!url) return
  if (await copyText(url)) toasts.success(t('admin.credentials.boardUrlCopied'))
}

function onOpenChange(value: boolean): void {
  open.value = value
}
</script>

<template>
  <Dialog :open="open" @update:open="onOpenChange">
    <DialogContent class="z-overlay sm:max-w-xl" :show-close-button="false">
      <DialogHeader>
        <DialogTitle>{{ t(titleKey) }}</DialogTitle>
        <DialogDescription>{{ t('admin.secret.warning') }}</DialogDescription>
      </DialogHeader>
      <div v-if="issued" class="flex flex-col gap-3">
        <p v-if="issued.username" class="text-sm">
          <span class="text-content-muted">{{ t('admin.common.label') }} · </span>
          {{ issued.label }}
          <span class="text-content-muted"> · {{ issued.username }}</span>
        </p>
        <p v-if="issued.kind === 'dav' && issued.displayId" class="text-content-muted text-xs">
          {{ t('admin.credentials.displayId') }}:
          <span class="text-content font-mono">{{ issued.displayId }}</span>
          · {{ t('admin.credentials.displayIdHint') }}
        </p>
        <p
          v-if="
            (issued.kind === 'mcp' || issued.kind === 'widget' || issued.kind === 'pluginApi') &&
            issued.prefix
          "
          class="text-content-muted text-xs"
        >
          {{ t('admin.credentials.tokenPrefix') }}:
          <span class="text-content font-mono">{{ issued.prefix }}</span>
          ·
          {{
            issued.kind === 'widget'
              ? t('admin.credentials.widgetTokenPrefixHint')
              : issued.kind === 'pluginApi'
                ? t('admin.credentials.pluginApiTokenPrefixHint')
                : t('admin.credentials.tokenPrefixHint')
          }}
        </p>
        <div class="flex flex-col gap-1">
          <p class="text-sm font-medium">{{ t(secretLabelKey) }}</p>
          <div
            class="border-border-subtle bg-surface-sunken flex items-center gap-2 rounded-md border px-3 py-2"
          >
            <code
              class="text-content min-w-0 flex-1 truncate font-mono text-xs"
              data-testid="one-time-secret"
            >
              {{ issued.secret }}
            </code>
            <Button
              type="button"
              variant="outline"
              size="sm"
              :aria-label="t('admin.action.copy')"
              @click="onCopy"
            >
              <Copy class="size-4" />
              {{ t('admin.action.copy') }}
            </Button>
          </div>
        </div>
        <div v-if="issued.kind === 'widget' && issued.boardUrl" class="flex flex-col gap-1">
          <p class="text-sm font-medium">{{ t('admin.secret.widgetUrl') }}</p>
          <div
            class="border-border-subtle bg-surface-sunken flex items-center gap-2 rounded-md border px-3 py-2"
          >
            <code
              class="text-content min-w-0 flex-1 truncate font-mono text-xs"
              data-testid="board-url"
            >
              {{ issued.boardUrl }}
            </code>
            <Button
              type="button"
              variant="outline"
              size="sm"
              :aria-label="t('admin.credentials.copyBoardUrl')"
              @click="onCopyBoardUrl"
            >
              <Copy class="size-4" />
              {{ t('admin.credentials.copyBoardUrl') }}
            </Button>
          </div>
        </div>
      </div>
      <DialogFooter>
        <Button type="button" @click="issued = null">{{ t('admin.secret.close') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
