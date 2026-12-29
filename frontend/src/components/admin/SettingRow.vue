<script setup lang="ts">
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Lock, Plus } from '@lucide/vue'

import type { AdminSettingOut, SettingScalar } from '@/api/admin'
import { ApiError } from '@/api/client'
import { createAddressbook, createCalendar } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import {
  draftFromSetting,
  isSettingOverridden,
  parseSettingDraft,
} from '@/components/admin/settings'
import CollectionPicker from '@/components/form/CollectionPicker.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { useToast } from '@/composables/useToast'

const props = defineProps<{
  setting: AdminSettingOut
  fieldError?: string
  secretDraft?: string
  collectionKind?: 'calendar' | 'addressbook' | null
  collectionWritableOnly?: boolean
  saving?: boolean
  showSave?: boolean
  restorePending?: boolean
}>()

const emit = defineEmits<{
  save: [value: SettingScalar | null]
  restore: []
  draft: [value: SettingScalar | null]
}>()

const { t } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()

const overridden = computed(() => isSettingOverridden(props.setting))
const draft = ref(draftFromSetting(props.setting))
const selectedCollectionId = ref<number | null>(null)
const createOpen = ref(false)
const createName = ref('')
const lastEmittedDraft = ref<SettingScalar | null>(null)

const controls = ref<HTMLElement | null>(null)
const rowId = useId()
const controlId = rowId + '-control'
const errorId = rowId + '-error'
const descriptionId = rowId + '-description'
const isGrant = computed(
  () => props.setting.group === 'plugin' && /^sdk_grant_[0-9a-f]{20}$/.test(props.setting.key),
)
const label = computed(() =>
  isGrant.value
    ? t('app.settings.plugins.personalGrant')
    : props.setting.description || props.setting.key,
)
const controlAttrs = computed(() => ({
  id: controlId,
  'aria-label': label.value,
  'aria-invalid': props.fieldError ? ('true' as const) : undefined,
  'aria-describedby':
    [isGrant.value && descriptionId, props.fieldError && errorId].filter(Boolean).join(' ') ||
    undefined,
}))
watch(
  () => [props.fieldError, props.saving],
  () => {
    if (!props.fieldError || props.saving) return
    const control = controls.value?.querySelector<HTMLElement>('[aria-invalid="true"]')
    control?.focus({ preventScroll: true })
    control?.scrollIntoView?.({ block: 'center' })
  },
  { flush: 'post' },
)

const isBool = computed(() => props.setting.type === 'bool' || props.setting.type === 'boolean')
const isCollection = computed(() => props.setting.type === 'collection')
const choices = computed(() => props.setting.allowed_values ?? null)

const boolValue = computed({
  get: () => draft.value === 'true',
  set: (value: boolean) => {
    draft.value = value ? 'true' : 'false'
  },
})

function collectionValueFromSetting(setting: AdminSettingOut): number | null {
  const value = setting.value
  if (value === null || value === undefined || value === 0) return null
  return typeof value === 'number' ? value : null
}

function currentDraftScalar(): SettingScalar | null {
  if (isBool.value) return boolValue.value
  if (isCollection.value) return selectedCollectionId.value ?? 0
  if (choices.value) return draft.value
  return parseSettingDraft(props.setting, draft.value)
}

function maybeEmitDraft(): void {
  const value = currentDraftScalar()
  if (value === lastEmittedDraft.value) return
  lastEmittedDraft.value = value
  emit('draft', value)
}

watch(
  () => [
    props.setting.key,
    props.setting.value,
    props.setting.default,
    props.setting.overridden,
    props.secretDraft,
  ],
  () => {
    draft.value = props.secretDraft ?? draftFromSetting(props.setting)
    selectedCollectionId.value = collectionValueFromSetting(props.setting)
    lastEmittedDraft.value = currentDraftScalar()
  },
  { immediate: true },
)

watch(draft, maybeEmitDraft)
watch(selectedCollectionId, maybeEmitDraft)

function onSave(): void {
  if (isBool.value) {
    emit('save', boolValue.value)
    return
  }
  if (isCollection.value) {
    emit('save', selectedCollectionId.value ?? 0)
    return
  }
  emit('save', parseSettingDraft(props.setting, draft.value))
}

function displayDefault(): string {
  if (props.setting.secret) return t('admin.settings.secretPlaceholder')
  if (props.setting.default == null) return '—'
  return String(props.setting.default)
}

function createCollectionLabel(): string {
  return props.collectionKind === 'addressbook'
    ? t('app.settings.plugins.collection.createAddressbook')
    : t('app.settings.plugins.collection.createCalendar')
}

const createMutation = useMutation({
  mutationFn: () => {
    const body = { name: createName.value.trim() }
    if (props.collectionKind === 'addressbook') {
      return createAddressbook(body)
    }
    return createCalendar(body)
  },
  onSuccess: (row) => {
    const key =
      props.collectionKind === 'addressbook'
        ? queryKeys.collections.addressbook
        : queryKeys.collections.calendar
    void queryClient.invalidateQueries({ queryKey: key })
    createOpen.value = false
    createName.value = ''
    selectedCollectionId.value = row.id
    emit('save', row.id)
  },
  onError: (error: unknown) => {
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

function submitCreate(): void {
  if (!createName.value.trim() || createMutation.isPending.value) return
  createMutation.mutate()
}
</script>

<template>
  <div
    class="border-border-subtle @container flex min-w-0 flex-col gap-3 border-b py-4 last:border-b-0"
  >
    <div class="flex flex-wrap items-start gap-3">
      <div class="min-w-0 flex-1 [overflow-wrap:anywhere]">
        <div class="flex flex-wrap items-center gap-2">
          <span v-if="isGrant" class="text-sm font-medium">{{ label }}</span>
          <code v-else class="max-w-full text-xs [overflow-wrap:anywhere]">{{ setting.key }}</code>
          <Badge v-if="overridden" variant="secondary">{{ t('admin.settings.overridden') }}</Badge>
          <span
            v-if="setting.restart_required"
            class="text-warning inline-flex items-center gap-1 text-xs"
          >
            <Lock class="size-3" />
            {{ t('admin.settings.restartRequired') }}
          </span>
        </div>
        <p :id="descriptionId" class="text-content-muted mt-1 text-xs">{{ setting.description }}</p>
        <p v-if="setting.notes" class="text-content-muted mt-1 text-xs">{{ setting.notes }}</p>
      </div>
      <div
        ref="controls"
        class="flex w-full min-w-0 flex-col gap-2 [overflow-wrap:anywhere] @lg:w-80"
      >
        <p class="text-content-muted text-xs">
          {{ t('admin.settings.default') }}:
          <span class="text-content font-mono">{{ displayDefault() }}</span>
        </p>
        <Switch
          v-if="isBool"
          v-bind="controlAttrs"
          :model-value="boolValue"
          :disabled="setting.secret || saving"
          @update:model-value="boolValue = $event"
        />
        <div v-else-if="isCollection && collectionKind" class="flex items-end gap-2">
          <CollectionPicker
            :invalid="Boolean(fieldError)"
            :described-by="fieldError ? errorId : undefined"
            :kind="collectionKind"
            mode="filter"
            v-model="selectedCollectionId"
            :hide-non-writable="collectionWritableOnly"
            hide-label
            class="min-w-0 flex-1 [overflow-wrap:anywhere]"
            :disabled="saving"
          />
          <Button
            type="button"
            size="icon"
            variant="outline"
            :disabled="saving"
            @click="createOpen = true"
          >
            <Plus class="size-4" />
            <span class="sr-only">{{ createCollectionLabel() }}</span>
          </Button>
        </div>
        <Select
          v-else-if="choices"
          :model-value="draft"
          @update:model-value="draft = String($event ?? '')"
        >
          <SelectTrigger v-bind="controlAttrs" class="w-full" :disabled="saving">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="choice in choices" :key="choice" :value="choice">{{
              choice
            }}</SelectItem>
          </SelectContent>
        </Select>
        <Input
          v-else
          v-model="draft"
          v-bind="controlAttrs"
          :type="setting.secret ? 'password' : 'text'"
          :placeholder="setting.secret ? t('admin.settings.secretPlaceholder') : ''"
          :min="setting.minimum ?? undefined"
          :max="setting.maximum ?? undefined"
          :disabled="saving"
        />
        <p v-if="fieldError" :id="errorId" class="text-danger text-sm" role="alert">
          {{ fieldError }}
        </p>
        <div v-if="props.showSave !== false || overridden" class="flex gap-2">
          <Button
            v-if="props.showSave !== false"
            type="button"
            size="sm"
            :disabled="saving"
            @click="onSave"
          >
            {{ saving ? t('admin.common.saving') : t('common.action.save') }}
          </Button>
          <Button
            v-if="overridden"
            type="button"
            size="sm"
            variant="outline"
            :disabled="saving || restorePending"
            @click="emit('restore')"
          >
            {{
              restorePending ? t('admin.settings.restorePending') : t('admin.action.restoreDefault')
            }}
          </Button>
        </div>
      </div>
    </div>
  </div>

  <Dialog v-if="isCollection && collectionKind" v-model:open="createOpen">
    <DialogContent class="z-overlay sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>{{ createCollectionLabel() }}</DialogTitle>
        <DialogDescription class="sr-only">{{ createCollectionLabel() }}</DialogDescription>
      </DialogHeader>
      <form class="flex flex-col gap-3" @submit.prevent="submitCreate">
        <div class="flex flex-col gap-1">
          <Label for="plugin-setting-create-collection-name">{{ t('form.collection.name') }}</Label>
          <Input
            id="plugin-setting-create-collection-name"
            v-model="createName"
            autocomplete="off"
          />
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="createOpen = false">
            {{ t('common.action.cancel') }}
          </Button>
          <Button type="submit" :disabled="!createName.trim() || createMutation.isPending.value">
            {{ t('common.action.create') }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
