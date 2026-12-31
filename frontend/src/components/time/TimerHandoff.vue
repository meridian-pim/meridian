<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { ArrowLeftRight, RefreshCw } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { isApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import {
  changeLinkedTimer,
  fetchLinkedTimer,
  type LinkedAction,
  type LinkedTimer,
} from '@/api/time'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'

const props = defineProps<{ userId: number; timeZone: string }>()
const { t, locale } = useI18n()
const tr = (key: string) => t('app.time.link.' + key)
const client = useQueryClient()
const open = ref(false)
const saving = ref(false)
const notice = ref('')
const panel = ref<HTMLElement>()
const selection = ref<{ row: LinkedTimer; action: LinkedAction; id: string } | null>(null)
const query = useQuery({
  queryKey: computed(() => ['linked-timer', props.userId] as const),
  queryFn: ({ signal }) => fetchLinkedTimer(signal),
  enabled: open,
  networkMode: 'always',
  retry: false,
  gcTime: 0,
})
const row = computed(() => selection.value?.row ?? query.data.value)
const actions = computed<LinkedAction[]>(() =>
  row.value?.holder === 'meridian'
    ? ['return', row.value.state === 'paused' ? 'resume' : 'pause', 'finish']
    : ['take'],
)
function holder(id: string) {
  return id === 'meridian' ? 'Meridian' : t('app.time.conflicts.device', { id })
}
function stamp(iso: string) {
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'medium',
    timeZone: props.timeZone,
  }).format(new Date(iso))
}
function focus() {
  void nextTick(() => panel.value?.focus())
}
function choose(action: LinkedAction) {
  if (!row.value || row.value.blocked) return
  // 确认画面固定用户选中的快照，后台刷新不能替换提交目标。
  selection.value = {
    row: row.value,
    action,
    id: Array.from(crypto.getRandomValues(new Uint8Array(16)), (v) =>
      v.toString(16).padStart(2, '0'),
    ).join(''),
  }
  notice.value = ''
  focus()
}
function back() {
  selection.value = null
  notice.value = ''
  focus()
}
watch(open, (value) => {
  if (!value) {
    selection.value = null
    notice.value = ''
  }
})
async function confirm() {
  const current = selection.value
  if (!current || saving.value) return
  saving.value = true
  try {
    const receipt = await changeLinkedTimer(current.row, current.action, current.id)
    notice.value = tr('saved') + ' · v' + receipt.version
    selection.value = null
  } catch (e) {
    if (isApiError(e) && [401, 403, 404, 409, 422].includes(e.status)) {
      notice.value = tr('changed')
      selection.value = null
    } else {
      // 未知提交结果保留同一个操作号，可重发原请求。
      notice.value = tr('uncertain')
    }
  } finally {
    saving.value = false
    void client.invalidateQueries({ queryKey: queryKeys.time.all })
    void client.invalidateQueries({ queryKey: ['timer-conflicts', props.userId] })
    void query.refetch()
    focus()
  }
}
function escape(e: KeyboardEvent) {
  if (saving.value || selection.value) e.preventDefault()
  if (!saving.value && selection.value) back()
}
</script>
<template>
  <Dialog
    :open="open"
    @update:open="
      (v) => {
        if (!saving) open = v
      }
    "
  >
    <DialogTrigger as-child
      ><Button variant="outline" size="sm"
        ><ArrowLeftRight />{{ tr('entry') }}</Button
      ></DialogTrigger
    >
    <DialogContent class="gap-3 p-4 text-sm sm:max-w-lg" @escape-key-down="escape">
      <div class="min-w-0 pr-7">
        <DialogTitle>{{ tr('title') }}</DialogTitle>
        <DialogDescription class="mt-1 text-xs">{{ tr('intro') }}</DialogDescription>
      </div>
      <div
        ref="panel"
        tabindex="-1"
        class="grid min-w-0 gap-3 outline-none [overflow-wrap:anywhere]"
      >
        <p v-if="notice" role="status" class="font-medium">{{ notice }}</p>
        <p v-if="!selection && query.isError.value" role="alert">{{ tr('failed') }}</p>
        <p v-else-if="!selection && query.isFetching.value">{{ t('common.loading') }}</p>
        <p v-else-if="!row">{{ tr('empty') }}</p>
        <template v-else>
          <section class="grid gap-1 rounded-md border bg-muted/50 p-3">
            <div class="font-medium">
              {{ row.task || t('app.time.conflicts.unknown') }} · #{{ row.resource_id }}
            </div>
            <div class="text-xs text-muted-foreground">
              {{ row.plugin_id }} · {{ row.connection ? row.connection + ' · ' : ''
              }}{{ row.remote }}
            </div>
            <div class="text-xs">{{ tr('link') }} {{ row.link_id }} · v{{ row.version }}</div>
            <div class="mt-1">{{ tr('owner') }} {{ holder(row.holder) }} · {{ tr(row.state) }}</div>
            <div class="text-xs text-muted-foreground">
              <template v-if="row.started_at"
                >{{ tr('segment') }} {{ stamp(row.started_at)
                }}<template v-if="row.ended_at"> – {{ stamp(row.ended_at) }}</template
                ><br /></template
              >{{ tr('last') }} {{ stamp(row.at) }} · {{ timeZone }}
            </div>
          </section>
          <p v-if="row.blocked" role="alert">{{ tr(row.blocked) }}</p>
          <template v-else-if="selection">
            <p class="font-medium">
              {{ tr(selection.action) }} · {{ holder(row.holder) }}
              <template v-if="selection.action === 'take' || selection.action === 'return'">
                → {{ holder(selection.action === 'return' ? row.peer_id : 'meridian') }}</template
              >
            </p>
            <p>{{ tr(selection.action + 'Detail') }}</p>
            <div class="flex flex-wrap justify-end gap-2">
              <Button variant="outline" :disabled="saving" @click="back">{{
                t('common.action.cancel')
              }}</Button>
              <Button
                :disabled="saving"
                :variant="selection.action === 'finish' ? 'destructive' : 'default'"
                @click="confirm"
                >{{ tr('confirm') }}{{ tr(selection.action) }}</Button
              >
            </div>
          </template>
          <div v-else class="flex flex-wrap gap-2">
            <Button
              v-for="action in actions"
              :key="action"
              :variant="action === 'take' || action === 'return' ? 'default' : 'outline'"
              @click="choose(action)"
              >{{ tr(action) }}</Button
            >
          </div>
        </template>
        <Button
          v-if="!selection"
          class="justify-self-end"
          size="sm"
          variant="ghost"
          :disabled="query.isFetching.value"
          @click="query.refetch()"
          ><RefreshCw />{{ tr('refresh') }}</Button
        >
      </div>
    </DialogContent>
  </Dialog>
</template>
