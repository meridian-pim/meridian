<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Timer, Pause, Maximize2, ChevronRight } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { queryKeys } from '@/api/queryKeys'
import { useNow } from '@vueuse/core'
import { formatFocusTimer, elapsedMs } from '@/lib/focusTimerDisplay'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Separator } from '@/components/ui/separator'
import TimerBar from './TimerBar.vue'
import { fetchPausedTimeRecords, fetchRunningTimeRecords } from '@/api/time'
import { Button } from '@/components/ui/button'
import { useRoute, useRouter } from 'vue-router'
import { useFocusMode } from '@/composables/useFocusMode'
import { expectedSessionUser } from '@/lib/sessionGuard'

const { t } = useI18n()
const { selectedRecordId, openFocus, setSelectedRecordId } = useFocusMode()
const router = useRouter()
const route = useRoute()

const menuOpen = ref(false)
const pendingFocus = ref(false)

function enterFocus(): void {
  const id = primary.value?.id ?? null
  setSelectedRecordId(id)
  menuOpen.value = false
  pendingFocus.value = true
  // 仅增加同 URL 的历史条目。路由导航会重新编码查询参数并重置页面滚动。
  router.options.history.push(route.fullPath, {
    focusOwner: expectedSessionUser(),
    focusPath: route.fullPath,
    focusRecord: id,
  })
}
function afterClose(e: Event) {
  if (!pendingFocus.value) return
  e.preventDefault()
  pendingFocus.value = false
  openFocus(selectedRecordId.value)
}
async function visit(id?: number) {
  menuOpen.value = false
  await router.push({ name: 'app-time', query: id ? { id: String(id) } : {} })
}

const runningQuery = useQuery({
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
})

const pausedQuery = useQuery({
  queryKey: queryKeys.time.paused,
  queryFn: ({ signal }) => fetchPausedTimeRecords(signal),
  retry: false,
})
const running = computed(() => runningQuery.data.value ?? [])
const paused = computed(() => pausedQuery.data.value ?? [])
const primary = computed(
  () => running.value.find((r) => r.id === selectedRecordId.value) ?? running.value[0],
)
const { now, pause, resume } = useNow({ controls: true, interval: 1000 })
watch(
  () => !!primary.value,
  (active) => {
    if (active) {
      now.value = new Date()
      resume()
    } else pause()
  },
  { immediate: true },
)
const elapsed = computed(() =>
  primary.value ? formatFocusTimer(elapsedMs(primary.value.started_at, now.value)) : '',
)
const hint = computed(
  () => primary.value?.description || primary.value?.linked_summary || t('app.time.untitled'),
)
const status = computed(() =>
  running.value.length
    ? t('app.time.menu.active', { n: running.value.length })
    : paused.value.length
      ? t('app.time.segment.pausedList')
      : t('app.time.title'),
)
</script>
<template>
  <Popover v-model:open="menuOpen">
    <PopoverTrigger as-child>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        data-testid="focus-mode-button"
        class="relative h-8 min-w-8 shrink-0 gap-1 px-1 sm:px-2"
        :class="primary ? 'text-brand bg-brand/5' : ''"
        :title="primary ? hint : status"
        :aria-label="primary ? status + ' · ' + hint : status"
      >
        <Pause v-if="!primary && paused.length" class="size-4" />
        <Timer v-else class="size-4" :class="primary ? 'hidden min-[361px]:block' : ''" />
        <span v-if="primary" data-testid="top-timer" class="text-[13px] font-medium tabular-nums">{{
          elapsed
        }}</span>
        <span
          v-if="running.length > 1 || (!primary && paused.length)"
          class="bg-brand text-brand-contrast inline-flex min-w-4 items-center justify-center rounded-full px-1 text-[10px] leading-4 tabular-nums"
          >{{ running.length || paused.length }}</span
        >
        <span
          v-else-if="primary && paused.length"
          class="bg-content-muted absolute right-0 bottom-0 size-1.5 rounded-full"
        />
      </Button>
    </PopoverTrigger>
    <PopoverContent
      align="end"
      class="w-[min(23rem,calc(100vw-1rem))] p-0"
      data-testid="timer-menu"
      :aria-label="t('app.time.title')"
      @close-auto-focus="afterClose"
    >
      <div class="flex items-center justify-between gap-2 p-3">
        <h2 class="text-sm font-semibold">{{ status }}</h2>
        <Button size="sm" variant="outline" data-testid="enter-focus" @click="enterFocus"
          ><Maximize2 class="size-4" />{{ t('app.time.focus.button') }}</Button
        >
      </div>
      <Separator />
      <div
        class="max-h-[min(56dvh,var(--reka-popover-content-available-height))] overflow-y-auto p-2"
      >
        <p
          v-if="runningQuery.isError.value || pausedQuery.isError.value"
          class="text-danger p-2 text-sm"
          role="alert"
        >
          {{ t('app.time.segment.stale') }}
        </p>
        <p
          v-else-if="runningQuery.isPending.value || pausedQuery.isPending.value"
          class="text-content-muted p-2 text-sm"
        >
          {{ t('common.loading') }}
        </p>
        <p v-else-if="!running.length && !paused.length" class="text-content-muted p-2 text-sm">
          {{ t('app.time.focus.empty') }}
        </p>
        <TimerBar
          :menu-now="now"
          :primary-id="primary?.id"
          @open="visit"
          @primary="setSelectedRecordId"
        />
      </div>
      <Separator />
      <Button variant="ghost" class="w-full justify-between rounded-none" @click="visit()"
        >{{ t('app.time.menu.page') }}<ChevronRight class="size-4"
      /></Button>
    </PopoverContent>
  </Popover>
</template>
