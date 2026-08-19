<script setup lang="ts">
import { onUnmounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { fetchHealth } from '@/api/system'
import { restartWaiting } from '@/components/admin/restartWait'
import { Button } from '@/components/ui/button'

const { t } = useI18n()

let timer: number | undefined
let sawDown = false
let startedAt = 0

async function tick(): Promise<void> {
  const ok = await fetchHealth()
  if (!ok) {
    sawDown = true
    return
  }
  if (sawDown || Date.now() - startedAt > 3000) {
    window.location.reload()
  }
}

function start(): void {
  sawDown = false
  startedAt = Date.now()
  void tick()
  timer = window.setInterval(() => {
    void tick()
  }, 1000)
}

function stop(): void {
  if (timer == null) return
  window.clearInterval(timer)
  timer = undefined
}

watch(
  restartWaiting,
  (waiting) => {
    stop()
    if (waiting) start()
  },
  { immediate: true },
)

onUnmounted(stop)
</script>

<template>
  <div
    v-if="restartWaiting"
    class="bg-surface/80 z-overlay fixed inset-0 flex items-center justify-center"
    role="status"
    aria-live="polite"
  >
    <div class="bg-surface-raised shadow-overlay border-border-subtle max-w-md rounded-lg border p-6">
      <p class="text-content text-base font-medium">{{ t('admin.restartWait.title') }}</p>
      <p class="text-content-muted mt-2 text-sm">{{ t('admin.restartWait.body') }}</p>
      <Button class="mt-4" variant="outline" size="sm" @click="tick">
        {{ t('admin.restartWait.retry') }}
      </Button>
    </div>
  </div>
</template>
