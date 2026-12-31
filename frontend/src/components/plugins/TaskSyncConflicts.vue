<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { api } from '@/api/client'
import { invalidatePersonalData } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog'

type Values = { title: string; description: string; done: boolean }
type Conflict = {
  conflict_id: string
  device: string
  remote: string | null
  reason: 'unavailable' | 'mapping' | 'delete' | 'concurrent' | 'catalog_changed' | 'catalog_review'
  kind?: 'projects' | 'tags'
  action?: string
  op_id?: string
  proposed?: string
  previous?: string
  expected: string
  current: Values | null
  incoming: Partial<Values> | null
  can_apply: boolean
}
type Page = { items: Conflict[]; next: string | null }
const props = defineProps<{ plugin: string; catalog?: boolean; disabled?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const client = useQueryClient()
const { t } = useI18n()
const tr = (key: string) => t('app.taskBridge.' + key)
const endpoint = '/plugins/' + encodeURIComponent(props.plugin) + '/tasks/'
const open = ref(false)
const busy = ref(false)
const notice = ref('')
const page = ref<Page>()
const selection = ref<{ item: Conflict; choice: 'keep' | 'apply' }>()
const fields = ['title', 'description', 'done'] as const
function show(value: string | boolean | undefined) {
  if (typeof value === 'boolean') return tr(value ? 'done' : 'todo')
  return value || tr('empty')
}
let generation = 0
async function refresh(after = '') {
  const id = ++generation
  page.value = undefined
  selection.value = undefined
  busy.value = true
  try {
    const data = await api.get<Page>(endpoint + 'conflicts', {
      query: { after },
      networkOnly: true,
      signal: AbortSignal.timeout(20000),
    })
    if (id === generation) page.value = data
  } catch {
    if (id === generation) notice.value = tr('failure')
  } finally {
    if (id === generation) busy.value = false
  }
}
async function resolve() {
  if (!selection.value || busy.value) return
  const { item, choice } = selection.value
  const id = ++generation
  busy.value = true
  try {
    await api.post<void>(
      endpoint + 'resolve',
      { conflict_id: item.conflict_id, expected: item.expected, choice },
      { networkOnly: true, signal: AbortSignal.timeout(20000) },
    )
    invalidatePersonalData(client)
    if (item.kind) emit('changed')
    if (id === generation) notice.value = tr('saved')
  } catch {
    if (id === generation) notice.value = tr('failure')
  } finally {
    if (id === generation) await refresh()
  }
}
watch(open, (visible) => {
  generation++
  page.value = undefined
  notice.value = ''
  selection.value = undefined
  if (visible) void refresh()
})
let channel: BroadcastChannel | undefined
function close() {
  open.value = false
}
onMounted(() => {
  if (typeof BroadcastChannel !== 'undefined') {
    channel = new BroadcastChannel('meridian-plugin-access')
    channel.onmessage = close
  }
  document.addEventListener('visibilitychange', close)
})
onUnmounted(() => {
  generation++
  channel?.close()
  document.removeEventListener('visibilitychange', close)
})
</script>
<template>
  <Button variant="outline" class="w-fit" :disabled="disabled" @click="open = true">{{
    tr(catalog ? 'catalogTitle' : 'title')
  }}</Button>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[85dvh] overflow-y-auto">
      <DialogTitle>{{ tr(catalog ? 'catalogTitle' : 'title') }}</DialogTitle>
      <DialogDescription>{{ tr(catalog ? 'catalogHint' : 'hint') }}</DialogDescription>
      <p role="status" class="text-sm">{{ busy ? tr('busy') : notice }}</p>
      <template v-if="page">
        <p v-if="!page.items.length">{{ page.next ? tr('skip') : tr('none') }}</p>
        <article
          v-for="item in page.items"
          :key="item.conflict_id"
          class="min-w-0 space-y-2 rounded-md border p-3 text-sm [overflow-wrap:anywhere]"
        >
          <h3 class="font-semibold">
            {{ tr(item.reason) }} · {{ tr('device') }} {{ item.device }}
          </h3>
          <template v-if="item.kind">
            <p>{{ tr(item.kind) }} · {{ tr('operation_' + item.action) }} · {{ item.op_id }}</p>
            <p v-if="item.proposed" class="text-base font-medium">
              {{ item.previous ? item.previous + ' → ' : '' }}{{ item.proposed }}
            </p>
            <p v-else class="text-content-muted">{{ tr('blocked') }}</p>
          </template>
          <p v-if="item.remote" class="text-content-muted">{{ tr('remote') }} {{ item.remote }}</p>
          <template v-if="item.current">
            <strong>{{ tr('current') }}</strong>
            <p v-for="key in fields" :key="key" class="whitespace-pre-wrap">
              {{ tr(key + 'Field') }} · {{ show(item.current[key]) }}
            </p>
          </template>
          <template v-if="item.incoming">
            <strong>{{ tr('incoming') }}</strong>
            <template v-for="key in fields" :key="key">
              <p v-if="key in item.incoming" class="whitespace-pre-wrap">
                {{ tr(key + 'Field') }} · {{ show(item.incoming[key]) }}
              </p>
            </template>
          </template>
          <div v-if="selection?.item.conflict_id === item.conflict_id" class="space-y-2">
            <p>
              {{
                tr(
                  item.kind
                    ? selection.choice === 'keep'
                      ? 'discardHint'
                      : item.action === 'create'
                        ? 'createHint'
                        : 'renameHint'
                    : selection.choice + 'Hint',
                )
              }}
            </p>
            <div class="flex flex-wrap gap-2">
              <Button variant="outline" :disabled="busy" @click="selection = undefined">{{
                tr('cancel')
              }}</Button>
              <Button :disabled="busy" @click="resolve">{{ tr('confirm') }}</Button>
            </div>
          </div>
          <div v-else class="flex flex-wrap gap-2">
            <Button
              variant="outline"
              :disabled="busy"
              @click="selection = { item, choice: 'keep' }"
              >{{ tr(item.kind ? 'discard' : 'keep') }}</Button
            >
            <Button
              v-if="item.can_apply"
              variant="outline"
              :disabled="busy"
              @click="selection = { item, choice: 'apply' }"
              >{{ tr(item.kind ? 'approve' : 'apply') }}</Button
            >
          </div>
        </article>
      </template>
      <DialogFooter>
        <Button variant="outline" :disabled="busy" @click="refresh()">{{ tr('refresh') }}</Button>
        <Button v-if="page?.next" :disabled="busy" @click="refresh(page.next)">{{
          tr('next')
        }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
