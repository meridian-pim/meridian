<script setup lang="ts">
import { readOnly as offlineLocked } from '@/lib/offlineAccess'
import { computed, ref } from 'vue'
import { useMutation, useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import {
  createComment,
  deleteComment,
  fetchComments,
  updateComment,
  type CommentTargetType,
  type ResourceComment,
} from '@/api/comments'
import MarkdownBody from '@/components/common/MarkdownBody.vue'
import MarkdownEditor from '@/components/form/MarkdownEditor.vue'
import { Button } from '@/components/ui/button'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const props = defineProps<{
  targetType: CommentTargetType
  targetRef: string | number
}>()

const { t, locale } = useI18n()
const toasts = useToast()
const newBody = ref('')
const editingId = ref<number | null>(null)
const editingBody = ref('')
const queryKey = computed(() => ['resource-comments', props.targetType, String(props.targetRef)])
const titleId = computed(
  () => `comments-title-${props.targetType}-${encodeURIComponent(String(props.targetRef))}`,
)
const commentsQuery = useQuery({
  queryKey,
  queryFn: ({ signal }) => fetchComments(props.targetType, props.targetRef, signal),
})

async function refresh(): Promise<void> {
  await commentsQuery.refetch()
}

function reportError(): void {
  toasts.error(t('app.comments.error'))
}

const createMutation = useMutation({
  mutationFn: (body: string) => createComment(props.targetType, props.targetRef, body),
  onSuccess: async () => {
    newBody.value = ''
    toasts.success(t('app.comments.created'))
    await refresh()
  },
  onError: reportError,
})

const updateMutation = useMutation({
  mutationFn: (input: { id: number; body: string }) =>
    updateComment(props.targetType, props.targetRef, input.id, input.body),
  onSuccess: async () => {
    editingId.value = null
    editingBody.value = ''
    toasts.success(t('app.comments.updated'))
    await refresh()
  },
  onError: reportError,
})

const deleteMutation = useMutation({
  mutationFn: (comment: ResourceComment) =>
    deleteComment(props.targetType, props.targetRef, comment.id),
  onSuccess: async () => {
    toasts.success(t('app.comments.deleted'))
    await refresh()
  },
  onError: reportError,
})

function startEditing(comment: ResourceComment): void {
  editingId.value = comment.id
  editingBody.value = comment.body
}

function cancelEditing(): void {
  editingId.value = null
  editingBody.value = ''
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

async function removeComment(comment: ResourceComment): Promise<void> {
  const confirmed = await confirm({
    title: t('app.comments.deleteTitle'),
    description: t('app.comments.deleteDescription'),
    confirmLabel: t('common.action.delete'),
    destructive: true,
  })
  if (confirmed) deleteMutation.mutate(comment)
}
</script>

<template>
  <section
    class="border-border-subtle flex flex-col gap-3 border-t pt-4"
    :aria-labelledby="titleId"
  >
    <div class="flex items-center justify-between gap-3">
      <h3 :id="titleId" class="text-content font-semibold">{{ t('app.comments.title') }}</h3>
      <span v-if="!commentsQuery.isPending.value" class="text-content-muted text-sm">
        {{ commentsQuery.data.value?.length ?? 0 }}
      </span>
    </div>

    <p v-if="commentsQuery.isPending.value" class="text-content-muted text-sm" role="status">
      {{ t('common.loading') }}
    </p>
    <div v-else-if="commentsQuery.error.value" class="flex flex-wrap items-center gap-2">
      <p class="text-danger text-sm" role="alert">{{ t('app.comments.loadError') }}</p>
      <Button type="button" size="sm" variant="outline" @click="refresh">
        {{ t('common.action.retry') }}
      </Button>
    </div>
    <p v-else-if="commentsQuery.data.value?.length === 0" class="text-content-muted text-sm">
      {{ t('app.comments.empty') }}
    </p>

    <ol v-else class="flex flex-col gap-3">
      <li
        v-for="comment in commentsQuery.data.value"
        :key="comment.id"
        class="bg-surface-sunken min-w-0 rounded-lg p-3"
      >
        <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
          <time class="text-content-muted text-xs" :datetime="comment.updated_at">
            {{ formatDate(comment.updated_at) }}
            <span v-if="comment.updated_at !== comment.created_at">{{
              t('app.comments.edited')
            }}</span>
          </time>
          <div v-if="!offlineLocked" class="flex items-center gap-1">
            <Button type="button" size="sm" variant="ghost" @click="startEditing(comment)">
              {{ t('common.action.edit') }}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              :disabled="deleteMutation.isPending.value"
              @click="removeComment(comment)"
            >
              {{ t('common.action.delete') }}
            </Button>
          </div>
        </div>
        <template v-if="editingId === comment.id">
          <MarkdownEditor
            v-model="editingBody"
            :placeholder="t('app.comments.placeholder')"
            compact
          />
          <div class="mt-2 flex justify-end gap-2">
            <Button type="button" size="sm" variant="outline" @click="cancelEditing">
              {{ t('common.action.cancel') }}
            </Button>
            <Button
              type="button"
              size="sm"
              :disabled="offlineLocked || !editingBody.trim() || updateMutation.isPending.value"
              @click="updateMutation.mutate({ id: comment.id, body: editingBody })"
            >
              {{ t('common.action.save') }}
            </Button>
          </div>
        </template>
        <MarkdownBody v-else :text="comment.body" />
      </li>
    </ol>

    <form
      v-if="!offlineLocked"
      class="flex flex-col gap-2"
      @submit.prevent="createMutation.mutate(newBody)"
    >
      <MarkdownEditor v-model="newBody" :placeholder="t('app.comments.placeholder')" compact />
      <div class="flex justify-end">
        <Button
          type="submit"
          size="sm"
          :disabled="!newBody.trim() || createMutation.isPending.value"
        >
          {{ t('app.comments.add') }}
        </Button>
      </div>
    </form>
  </section>
</template>
