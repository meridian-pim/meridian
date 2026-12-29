<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Timer } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { queryKeys } from '@/api/queryKeys'
import { fetchRunningTimeRecords } from '@/api/time'
import { Button } from '@/components/ui/button'
import { useRoute, useRouter } from 'vue-router'
import { useFocusMode } from '@/composables/useFocusMode'
import { expectedSessionUser } from '@/lib/sessionGuard'

const { t } = useI18n()
const { selectedRecordId, openFocus } = useFocusMode()
const router = useRouter()
const route = useRoute()

function enterFocus(): void {
  // 仅增加同 URL 的历史条目。路由导航会重新编码查询参数并重置页面滚动。
  router.options.history.push(route.fullPath, {
    focusOwner: expectedSessionUser(),
    focusPath: route.fullPath,
    focusRecord: selectedRecordId.value,
  })
  openFocus()
}

const runningQuery = useQuery({
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
})

const count = computed(() => runningQuery.data.value?.length ?? 0)
</script>

<template>
  <Button
    type="button"
    variant="ghost"
    size="icon"
    class="relative size-8"
    :aria-label="t('app.time.focus.button')"
    aria-haspopup="dialog"
    data-testid="focus-mode-button"
    @click="enterFocus"
  >
    <Timer class="size-4" />
    <span
      v-if="count > 0"
      class="bg-brand absolute -top-0.5 -right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[10px] leading-none font-medium text-white tabular-nums"
      aria-hidden="true"
    >
      {{ count > 9 ? '9+' : count }}
    </span>
  </Button>
</template>
