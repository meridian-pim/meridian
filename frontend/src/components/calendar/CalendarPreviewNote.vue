<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'

import { fetchEvent } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import { fetchTask } from '@/api/tasks'
import { previewText } from '@/lib/markdown/sanitize'

const props = defineProps<{ resourceId: number | string; task: boolean }>()

// 窗口只含摘要。在预览实际挂载时才读取详情，与原详情面板共用可取消的请求。
const detail = useQuery({
  queryKey: computed(() =>
    props.task
      ? queryKeys.tasks.detail(props.resourceId)
      : queryKeys.events.detail(props.resourceId),
  ),
  queryFn: async ({ queryKey, signal }) => {
    if (queryKey[0] === 'task') return fetchTask(queryKey[1], signal)
    return fetchEvent(queryKey[1], signal)
  },
  retry: false,
  staleTime: 30_000,
})
const note = computed(() =>
  detail.isSuccess.value && detail.data.value?.description
    ? previewText(detail.data.value.description)
    : '',
)
</script>

<template>
  <p v-if="note" class="line-clamp-4 whitespace-pre-line">
    {{ note }}
  </p>
</template>
