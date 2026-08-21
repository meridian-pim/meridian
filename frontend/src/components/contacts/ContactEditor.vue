<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import type { ContactOut } from '@/api/contacts'
import {
  createContact,
  deleteContactPhoto,
  patchContact,
  uploadContactPhoto,
} from '@/api/contacts'
import { ApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import ContactForm from '@/components/contacts/ContactForm.vue'
import {
  contactToDraft,
  draftToCreate,
  draftToPatch,
  emptyDraft,
  formatDraftStash,
  typeMapsFromI18n,
  type ContactDraft,
} from '@/components/contacts/fields'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerFooter,
  DrawerHeader,
  DrawerTitle,
} from '@/components/ui/drawer'
import { Spinner } from '@/components/ui/spinner'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  mode: 'create' | 'edit'
  contact?: ContactOut | null
  defaultAddressbookId?: number | null
}>()

const emit = defineEmits<{
  saved: [id: number]
}>()

const { t } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()
const isMd = useMediaQuery('(min-width: 768px)')

const draft = ref<ContactDraft>(emptyDraft())
const baseline = ref('')
const fnError = ref('')
const stash = ref('')
const submitting = ref(false)

const typeMaps = computed(() => typeMapsFromI18n(t))
const defaultPhoneLabel = computed(() => t('app.contacts.types.cell'))

const title = computed(() =>
  props.mode === 'create' ? t('app.contacts.create') : t('app.contacts.edit'),
)

function snapshot(value: ContactDraft): string {
  const { pendingPhoto, ...rest } = value
  return JSON.stringify({ ...rest, hasPending: Boolean(pendingPhoto) })
}

function resetFromProps(): void {
  if (props.mode === 'edit' && props.contact) {
    draft.value = contactToDraft(props.contact, typeMaps.value, defaultPhoneLabel.value)
  } else {
    draft.value = emptyDraft(props.defaultAddressbookId ?? null, defaultPhoneLabel.value)
  }
  baseline.value = snapshot(draft.value)
  fnError.value = ''
}

const dirty = computed(() => snapshot(draft.value) !== baseline.value)

watch(open, (value) => {
  if (value) {
    stash.value = ''
    resetFromProps()
  }
})

watch(
  () => props.contact?.etag,
  () => {
    if (open.value && props.mode === 'edit' && props.contact) {
      draft.value = contactToDraft(props.contact, typeMaps.value, defaultPhoneLabel.value)
      baseline.value = snapshot(draft.value)
    }
  },
)

async function requestClose(): Promise<void> {
  if (!dirty.value || submitting.value) {
    open.value = false
    return
  }
  const ok = await confirm({
    title: t('app.contacts.unsavedTitle'),
    description: t('app.contacts.unsavedBody'),
    confirmLabel: t('app.contacts.discard'),
    cancelLabel: t('app.contacts.keepEditing'),
    destructive: true,
  })
  if (ok) open.value = false
}

function onOpenChange(next: boolean): void {
  if (next) {
    open.value = true
    return
  }
  void requestClose()
}

async function save(): Promise<void> {
  if (!draft.value.fn.trim()) {
    fnError.value = t('app.contacts.fnRequired')
    document.getElementById('contact-fn')?.focus()
    return
  }
  if (props.mode === 'create' && draft.value.addressbookId == null) {
    fnError.value = t('app.contacts.noWritableAddressbook')
    return
  }
  fnError.value = ''
  submitting.value = true
  try {
    if (props.mode === 'create') {
      const created = await createContact(draftToCreate(draft.value, typeMaps.value))
      if (draft.value.pendingPhoto) {
        await uploadContactPhoto(created.id, draft.value.pendingPhoto, created.etag)
      }
      await queryClient.invalidateQueries({ queryKey: queryKeys.contacts.all })
      await queryClient.invalidateQueries({ queryKey: queryKeys.contacts.detail(created.id) })
      open.value = false
      emit('saved', created.id)
      return
    }
    const contact = props.contact
    if (!contact) return
    const written = await patchContact(
      contact.id,
      draftToPatch(draft.value, contact, typeMaps.value),
      contact.etag,
    )
    let etag = written.etag
    if (draft.value.removePhoto && contact.has_photo) {
      await deleteContactPhoto(contact.id, etag)
    } else if (draft.value.pendingPhoto) {
      const photo = await uploadContactPhoto(contact.id, draft.value.pendingPhoto, etag)
      etag = photo.etag
    }
    await queryClient.invalidateQueries({ queryKey: queryKeys.contacts.all })
    await queryClient.invalidateQueries({ queryKey: queryKeys.contacts.detail(contact.id) })
    open.value = false
    emit('saved', contact.id)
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
      return
    }
    const message = error instanceof ApiError ? error.message : t('common.error.generic')
    toasts.error(message)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Dialog v-if="isMd" :open="open" @update:open="onOpenChange">
    <DialogContent class="z-overlay max-h-dvh overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>{{ title }}</DialogTitle>
        <DialogDescription class="sr-only">{{ title }}</DialogDescription>
      </DialogHeader>
      <ContactForm
        v-model="draft"
        :mode="mode"
        :contact="contact"
        :fn-error="fnError"
        :stash="stash"
        @submit="save"
      />
      <DialogFooter>
        <Button type="button" variant="outline" :disabled="submitting" @click="onOpenChange(false)">
          {{ t('common.action.cancel') }}
        </Button>
        <Button
          type="button"
          :disabled="submitting"
          aria-keyshortcuts="Control+S Meta+S"
          @click="save"
        >
          <Spinner v-if="submitting" />
          {{ t('common.action.save') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
  <Drawer v-else :open="open" direction="bottom" @update:open="onOpenChange">
    <DrawerContent class="z-overlay max-h-[80dvh]">
      <DrawerHeader>
        <DrawerTitle>{{ title }}</DrawerTitle>
        <DrawerDescription class="sr-only">{{ title }}</DrawerDescription>
      </DrawerHeader>
      <div class="min-h-0 flex-1 overflow-y-auto px-4">
        <ContactForm
          v-model="draft"
          :mode="mode"
          :contact="contact"
          :fn-error="fnError"
          :stash="stash"
          @submit="save"
        />
      </div>
      <DrawerFooter>
        <Button type="button" variant="outline" :disabled="submitting" @click="onOpenChange(false)">
          {{ t('common.action.cancel') }}
        </Button>
        <Button
          type="button"
          :disabled="submitting"
          aria-keyshortcuts="Control+S Meta+S"
          @click="save"
        >
          <Spinner v-if="submitting" />
          {{ t('common.action.save') }}
        </Button>
      </DrawerFooter>
    </DrawerContent>
  </Drawer>
</template>
