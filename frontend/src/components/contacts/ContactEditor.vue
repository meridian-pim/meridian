<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import type { ContactOut } from '@/api/contacts'
import { createContact, deleteContactPhoto, patchContact, uploadContactPhoto } from '@/api/contacts'
import { ApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import ContactForm from '@/components/contacts/ContactForm.vue'
import {
  contactToDraft,
  dateRowError,
  draftToCreate,
  draftToPatch,
  emptyDraft,
  formatDraftStash,
  typeMapsFromI18n,
  type ContactDraft,
} from '@/components/contacts/fields'
import { Button } from '@/components/ui/button'
import { DrawerFooter, DrawerHeader } from '@/components/ui/drawer'
import { Spinner } from '@/components/ui/spinner'
import { useUnsavedPrompt } from '@/composables/useUnsavedGuard'
import { useToast } from '@/composables/useToast'
import { focusFirstInvalid } from '@/lib/focusInvalid'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  mode: 'create' | 'edit'
  contact?: ContactOut | null
  defaultAddressbookId?: number | null
}>()

const emit = defineEmits<{
  saved: [id: number]
  dismiss: []
}>()

const { t } = useI18n()
const { confirmLeave } = useUnsavedPrompt()
const toasts = useToast()
const queryClient = useQueryClient()

const draft = ref<ContactDraft>(emptyDraft())
const baseline = ref('')
const fnError = ref('')
const dateError = ref('')
const stash = ref('')
const submitting = ref(false)
/** 本次打开期间已创建成功的联系人。头像失败后也切到编辑，避免再点保存又建一条。 */
const bound = ref<{ id: number; etag: string } | null>(null)

const typeMaps = computed(() => typeMapsFromI18n(t))
const defaultPhoneLabel = computed(() => t('app.contacts.types.cell'))
const effectiveMode = computed(() => (bound.value ? 'edit' : props.mode))
/** 创建成功后父级会先把 mode 切到 edit，此时 contact 仍可能是列表里上一条。 */
const formContact = computed(() => {
  const contact = props.contact ?? null
  if (!bound.value) return contact
  if (contact && contact.id === bound.value.id) return contact
  return null
})

const title = computed(() =>
  effectiveMode.value === 'create' ? t('app.contacts.create') : t('app.contacts.edit'),
)

function snapshot(value: ContactDraft): string {
  const { pendingPhoto, ...rest } = value
  return JSON.stringify({ ...rest, hasPending: Boolean(pendingPhoto) })
}

function fieldSnapshot(value: ContactDraft): string {
  return snapshot({ ...value, pendingPhoto: null })
}

function resetToCreate(): void {
  bound.value = null
  draft.value = emptyDraft(props.defaultAddressbookId ?? null, defaultPhoneLabel.value)
  baseline.value = snapshot(draft.value)
  fnError.value = ''
  dateError.value = ''
}

function resetFromProps(): void {
  bound.value = null
  if (props.mode === 'edit' && props.contact) {
    draft.value = contactToDraft(props.contact, typeMaps.value, defaultPhoneLabel.value)
  } else {
    draft.value = emptyDraft(props.defaultAddressbookId ?? null, defaultPhoneLabel.value)
  }
  baseline.value = snapshot(draft.value)
  fnError.value = ''
  dateError.value = ''
}

const dirty = computed(() => snapshot(draft.value) !== baseline.value)
const addressbookError = computed(() =>
  effectiveMode.value === 'create' && draft.value.addressbookId == null
    ? t('app.contacts.addressbookRequired')
    : '',
)

watch(
  () => [open.value, props.mode] as const,
  () => {
    if (!open.value) return
    if (bound.value) return
    stash.value = ''
    if (props.mode === 'create') resetToCreate()
    else resetFromProps()
  },
  { immediate: true },
)

watch(
  () => [props.contact?.id, props.contact?.etag] as const,
  ([id], prev) => {
    if (!open.value || effectiveMode.value !== 'edit' || !props.contact) return
    if (bound.value) {
      if (bound.value.id === props.contact.id) {
        bound.value = { id: props.contact.id, etag: props.contact.etag }
      }
      return
    }
    if (prev?.[0] === id && dirty.value) return
    draft.value = contactToDraft(props.contact, typeMaps.value, defaultPhoneLabel.value)
    baseline.value = snapshot(draft.value)
    fnError.value = ''
    dateError.value = ''
  },
)

function isDirty(): boolean {
  return dirty.value
}

async function beginCreate(): Promise<boolean> {
  if (submitting.value) return false
  if (dirty.value) {
    const ok = await confirmLeave({ isDirty: () => dirty.value, save })
    if (!ok) return false
  }
  resetToCreate()
  return true
}

async function requestClose(): Promise<boolean> {
  if (submitting.value) return false
  if (!dirty.value) return true
  return confirmLeave({ isDirty: () => dirty.value, save })
}

async function onDismiss(): Promise<void> {
  if (await requestClose()) emit('dismiss')
}

defineExpose({ requestClose, beginCreate, isDirty, save })

function onEditorKeydown(event: KeyboardEvent): void {
  if (
    (event.metaKey || event.ctrlKey) &&
    (event.key === 'Enter' || event.key.toLowerCase() === 's')
  ) {
    event.preventDefault()
    void save()
  }
}

function stubOriginal(id: number, etag: string, value: ContactDraft): ContactOut {
  return {
    id,
    uid: '',
    href: '',
    etag,
    collection_id: value.addressbookId ?? 0,
    display_name: value.fn,
    sort_name: value.fn,
    has_photo: false,
    fn: value.fn,
    family_name: value.family_name || null,
    given_name: value.given_name || null,
    additional: value.additional || null,
    prefix: value.prefix || null,
    suffix: value.suffix || null,
    nickname: value.nickname || null,
    organization: value.organization || null,
    job_title: value.job_title || null,
    notes: value.notes || null,
    emails: [],
    phones: [],
    addresses: [],
    dates: [],
    categories: value.tags,
    custom_fields: {},
    raw_data: '',
    unstructured_properties: [],
  }
}

function adoptCreated(id: number, etag: string): void {
  bound.value = { id, etag }
  baseline.value = fieldSnapshot(draft.value)
}

async function persistPendingPhoto(id: number, etag: string): Promise<string | null> {
  const blob = draft.value.pendingPhoto
  if (!blob) return etag
  try {
    const photo = await uploadContactPhoto(id, blob, etag)
    draft.value = { ...draft.value, pendingPhoto: null }
    if (bound.value?.id === id) bound.value = { id, etag: photo.etag }
    return photo.etag
  } catch {
    toasts.error(t('app.contacts.photoSaveFailed'))
    return null
  }
}

async function refreshContact(id: number): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: queryKeys.contacts.all })
  await queryClient.invalidateQueries({ queryKey: queryKeys.contacts.detail(id) })
}

async function save(): Promise<boolean> {
  if (submitting.value) return false
  submitting.value = true
  try {
    if (!draft.value.fn.trim()) {
      fnError.value = t('app.contacts.fnRequired')
      document.getElementById('contact-fn')?.focus()
      return false
    }
    const creating = effectiveMode.value === 'create'
    if (creating && draft.value.addressbookId == null) {
      return false
    }
    fnError.value = ''
    const dateIssue = draft.value.dates.map(dateRowError).find((item) => item != null)
    if (dateIssue) {
      dateError.value =
        dateIssue === 'incomplete'
          ? t('app.contacts.dateIncomplete')
          : t('app.contacts.dateInvalid')
      await nextTick()
      focusFirstInvalid()
      return false
    }
    dateError.value = ''

    if (creating) {
      const created = await createContact(draftToCreate(draft.value, typeMaps.value))
      adoptCreated(created.id, created.etag)
      await refreshContact(created.id)
      emit('saved', created.id)
      const photoEtag = await persistPendingPhoto(created.id, created.etag)
      if (photoEtag == null) return true
      baseline.value = snapshot(draft.value)
      open.value = false
      return true
    }

    const contact = formContact.value
    const id = bound.value?.id ?? contact?.id
    let etag = bound.value?.etag ?? contact?.etag
    if (id == null || etag == null) return false

    const fieldsChanged = fieldSnapshot(draft.value) !== baseline.value
    const original = contact && contact.id === id ? contact : stubOriginal(id, etag, draft.value)
    if (fieldsChanged || !bound.value) {
      const written = await patchContact(
        id,
        draftToPatch(draft.value, original, typeMaps.value),
        etag,
      )
      etag = written.etag
      if (bound.value) bound.value = { id, etag }
      baseline.value = fieldSnapshot(draft.value)
    }
    if (draft.value.removePhoto && original.has_photo) {
      await deleteContactPhoto(id, etag)
    } else {
      const photoEtag = await persistPendingPhoto(id, etag)
      if (photoEtag == null) return false
      etag = photoEtag
    }
    await refreshContact(id)
    open.value = false
    emit('saved', id)
    return true
  } catch (error) {
    if (error instanceof ApiError && error.isConflict) {
      const snapshotDraft = formatDraftStash(draft.value)
      toasts.conflict(t('common.error.conflict'), {
        label: t('common.action.reload'),
        onClick: () => {
          stash.value = snapshotDraft
          void queryClient.invalidateQueries({ queryKey: queryKeys.contacts.all })
        },
      })
      return false
    }
    const message = error instanceof ApiError ? error.message : t('common.error.generic')
    toasts.error(message)
    return false
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div
    class="flex h-full min-h-0 flex-col overflow-hidden"
    data-testid="item-editor"
    @keydown="onEditorKeydown"
  >
    <DrawerHeader class="shrink-0 flex-row items-center">
      <h2 class="text-foreground font-semibold">{{ title }}</h2>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        class="ml-auto"
        :disabled="submitting"
        @click="onDismiss"
      >
        {{ t('common.action.close') }}
      </Button>
    </DrawerHeader>
    <div class="min-h-0 flex-1 overflow-y-auto px-4">
      <ContactForm
        v-model="draft"
        :mode="effectiveMode"
        :contact="formContact"
        :fn-error="fnError"
        :addressbook-error="addressbookError"
        :date-error="dateError"
        :stash="stash"
        :submitting="submitting"
        @submit="save"
      />
    </div>
    <DrawerFooter class="shrink-0 flex-row justify-end">
      <Button type="button" variant="outline" :disabled="submitting" @click="onDismiss">
        {{ t('common.action.cancel') }}
      </Button>
      <Button
        type="button"
        :disabled="submitting || (effectiveMode === 'create' && draft.addressbookId == null)"
        aria-keyshortcuts="Control+S Meta+S"
        @click="save"
      >
        <Spinner v-if="submitting" />
        {{ t('common.action.save') }}
      </Button>
    </DrawerFooter>
  </div>
</template>
