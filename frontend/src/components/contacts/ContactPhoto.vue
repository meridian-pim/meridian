<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Camera, Trash2 } from '@lucide/vue'

import { contactPhotoPath } from '@/api/contacts'
import AvatarCropper from '@/components/contacts/AvatarCropper.vue'
import { contactInitials } from '@/components/contacts/grouping'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { useToast } from '@/composables/useToast'

const props = defineProps<{
  name: string
  contactId?: number | null
  hasPhoto: boolean
  etag?: string
  pendingPhoto: Blob | null
  editable: boolean
}>()

const emit = defineEmits<{
  'update:pendingPhoto': [blob: Blob | null]
  remove: []
}>()

const { t } = useI18n()
const toasts = useToast()
const fileInput = ref<HTMLInputElement | null>(null)
const cropOpen = ref(false)
const cropSource = ref<Blob | null>(null)
const localPreview = ref<string | null>(null)

const previewSrc = computed(() => {
  if (localPreview.value) return localPreview.value
  if (props.contactId && props.hasPhoto) {
    return contactPhotoPath(props.contactId, props.etag)
  }
  return undefined
})

const ACCEPTED = new Set(['image/jpeg', 'image/jpg', 'image/png', 'image/webp'])

function pick(): void {
  fileInput.value?.click()
}

function onFile(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  const mime = file.type.toLowerCase()
  if (!ACCEPTED.has(mime)) {
    toasts.error(t('app.contacts.photoInvalidType'))
    return
  }
  cropSource.value = file
  cropOpen.value = true
}

function onCropped(blob: Blob): void {
  if (localPreview.value) URL.revokeObjectURL(localPreview.value)
  localPreview.value = URL.createObjectURL(blob)
  emit('update:pendingPhoto', blob)
}

function removePhoto(): void {
  if (localPreview.value) URL.revokeObjectURL(localPreview.value)
  localPreview.value = null
  emit('update:pendingPhoto', null)
  emit('remove')
}
</script>

<template>
  <div class="flex items-center gap-3">
    <Avatar class="size-16">
      <AvatarImage v-if="previewSrc" :src="previewSrc" :alt="name" />
      <AvatarFallback>{{ contactInitials(name) }}</AvatarFallback>
    </Avatar>
    <div v-if="editable" class="flex flex-col gap-1">
      <input
        ref="fileInput"
        type="file"
        class="sr-only"
        accept="image/jpeg,image/png,image/webp"
        :aria-label="t('app.contacts.photoChoose')"
        @change="onFile"
      />
      <Button type="button" variant="outline" size="sm" @click="pick">
        <Camera class="size-4" />
        {{ hasPhoto || pendingPhoto ? t('app.contacts.photoChange') : t('app.contacts.photoChoose') }}
      </Button>
      <Button
        v-if="hasPhoto || pendingPhoto"
        type="button"
        variant="ghost"
        size="sm"
        @click="removePhoto"
      >
        <Trash2 class="size-4" />
        {{ t('app.contacts.photoRemove') }}
      </Button>
    </div>
    <AvatarCropper v-model:open="cropOpen" :source="cropSource" @confirm="onCropped" />
  </div>
</template>
