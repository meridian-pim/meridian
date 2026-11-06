<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import { isReadonlyCollection, type Collection } from '@/api/collections'
import {
  createIcsSubscription,
  importIcsFile,
  importIcsUrl,
  type IcsImportConflict,
  type IcsImportResult,
} from '@/api/icsImport'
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
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useToast } from '@/composables/useToast'

const open = defineModel<boolean>({ default: false })
const props = defineProps<{ calendars: Collection[] }>()
const emit = defineEmits<{
  success: [payload: { collectionId: number; createdNew: boolean; subscribed: boolean }]
}>()

type ImportMode = 'file' | 'url' | 'subscription'
const MAX_SYNC_INTERVAL_SECONDS = 2_147_483_647

const { t } = useI18n()
const toasts = useToast()

const mode = ref<ImportMode>('file')
const selectedFile = ref<File | null>(null)
const url = ref('')
const subscriptionName = ref('')
const syncInterval = ref('3600')
const targetMode = ref<'existing' | 'create'>('create')
const collectionId = ref('')
const createName = ref('')
const onConflict = ref<IcsImportConflict>('skip')
const busy = ref(false)

const writableCalendars = computed(() =>
  props.calendars.filter((item) => !isReadonlyCollection(item)),
)
const intervalValue = computed(() => Number(syncInterval.value))
const validInterval = computed(
  () =>
    Number.isSafeInteger(intervalValue.value) &&
    intervalValue.value >= 1 &&
    intervalValue.value <= MAX_SYNC_INTERVAL_SECONDS,
)
const httpUrl = computed(() => /^http:\/\//i.test(url.value.trim()))
const canChooseTarget = computed(() =>
  targetMode.value === 'existing'
    ? writableCalendars.value.some((item) => String(item.id) === collectionId.value)
    : createName.value.trim().length > 0,
)
const canSubmit = computed(() => {
  if (busy.value || !canChooseTarget.value) return false
  if (mode.value === 'file') return selectedFile.value !== null
  if (!isSupportedUrl(url.value)) return false
  return (
    mode.value !== 'subscription' ||
    (subscriptionName.value.trim().length > 0 && validInterval.value)
  )
})

function isSupportedUrl(value: string): boolean {
  try {
    const parsed = new URL(value.trim())
    return ['http:', 'https:', 'webcal:'].includes(parsed.protocol.toLowerCase())
  } catch {
    return false
  }
}

function reset(): void {
  mode.value = 'file'
  selectedFile.value = null
  url.value = ''
  subscriptionName.value = ''
  syncInterval.value = '3600'
  targetMode.value = writableCalendars.value.length > 0 ? 'existing' : 'create'
  collectionId.value = writableCalendars.value[0] ? String(writableCalendars.value[0].id) : ''
  createName.value = t('app.calendar.manage.icsImport.defaultCalendarName')
  onConflict.value = 'skip'
  busy.value = false
}

watch(open, (value) => {
  if (value) reset()
})

watch(writableCalendars, (calendars) => {
  if (calendars.length === 0) {
    targetMode.value = 'create'
    collectionId.value = ''
    return
  }
  if (!calendars.some((item) => String(item.id) === collectionId.value)) {
    collectionId.value = String(calendars[0]!.id)
  }
})

function writeError(error: unknown): void {
  if (!(error instanceof ApiError)) {
    toasts.error(t('common.error.generic'))
    return
  }
  // 服务端错误可能引用请求地址；即使 URL 带密钥，也不在界面中回显。
  const message = error.message.replace(
    /(?:https?|webcal):\/\/[^\s"'<>]+/gi,
    t('app.calendar.manage.icsImport.hiddenUrl'),
  )
  toasts.error(message)
}

function selectFile(event: Event): void {
  const input = event.target
  selectedFile.value = input instanceof HTMLInputElement ? (input.files?.[0] ?? null) : null
}

function targetBody(): { collection_id?: number; create_collection_name?: string } {
  return targetMode.value === 'create'
    ? { create_collection_name: createName.value.trim() }
    : { collection_id: Number(collectionId.value) }
}

function showImportResult(result: IcsImportResult): void {
  toasts.success(
    t('app.calendar.manage.icsImport.success', {
      created: result.created,
      skipped: result.skipped,
      overwritten: result.overwritten,
      duplicated: result.duplicated,
      failed: result.failed,
    }),
  )
  if (result.truncated) toasts.warning(t('app.calendar.manage.icsImport.truncated'))
  emit('success', {
    collectionId: result.collection_id,
    createdNew: targetMode.value === 'create',
    subscribed: false,
  })
  open.value = false
}

async function submit(): Promise<void> {
  if (busy.value) return
  if (mode.value === 'file' && !selectedFile.value) {
    toasts.error(t('app.calendar.manage.icsImport.fileRequired'))
    return
  }
  if (mode.value !== 'file' && !isSupportedUrl(url.value)) {
    toasts.error(t('app.calendar.manage.icsImport.urlRequired'))
    return
  }
  if (!canChooseTarget.value) {
    toasts.error(t('app.calendar.manage.icsImport.targetRequired'))
    return
  }
  if (mode.value === 'subscription') {
    if (!subscriptionName.value.trim()) {
      toasts.error(t('app.calendar.manage.icsImport.nameRequired'))
      return
    }
    if (!validInterval.value) {
      toasts.error(t('app.calendar.manage.icsImport.intervalInvalid'))
      return
    }
  }

  busy.value = true
  try {
    if (mode.value === 'file') {
      const result = await importIcsFile(selectedFile.value!, targetBody(), onConflict.value)
      showImportResult(result)
      return
    }

    if (mode.value === 'url') {
      const result = await importIcsUrl({
        url: url.value.trim(),
        ...targetBody(),
        on_conflict: onConflict.value,
      })
      showImportResult(result)
      return
    }

    const created = await createIcsSubscription({
      name: subscriptionName.value.trim(),
      url: url.value.trim(),
      ...targetBody(),
      sync_interval_seconds: intervalValue.value,
      on_conflict: onConflict.value,
    })
    toasts.success(t('app.calendar.manage.icsImport.subscriptionCreated'))
    emit('success', {
      collectionId: created.collection_id,
      createdNew: targetMode.value === 'create',
      subscribed: true,
    })
    open.value = false
  } catch (error) {
    writeError(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="z-overlay sm:max-w-xl" data-testid="ics-import-dialog">
      <DialogHeader>
        <DialogTitle>{{ t('app.calendar.manage.icsImport.title') }}</DialogTitle>
        <DialogDescription>{{ t('app.calendar.manage.icsImport.urlHint') }}</DialogDescription>
      </DialogHeader>

      <div class="flex flex-col gap-4">
        <RadioGroup v-model="mode" :disabled="busy" class="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <label
            v-for="option in [
              { value: 'file', label: t('app.calendar.manage.icsImport.modeFile') },
              { value: 'url', label: t('app.calendar.manage.icsImport.modeUrl') },
              { value: 'subscription', label: t('app.calendar.manage.icsImport.modeSubscription') },
            ]"
            :key="option.value"
            class="border-border-subtle flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm"
          >
            <RadioGroupItem :value="option.value" />
            <span>{{ option.label }}</span>
          </label>
        </RadioGroup>

        <div v-if="mode === 'file'" class="flex flex-col gap-1">
          <Label for="ics-import-file">{{ t('app.calendar.manage.icsImport.file') }}</Label>
          <Input
            id="ics-import-file"
            type="file"
            accept=".ics,text/calendar"
            :disabled="busy"
            data-testid="ics-import-file"
            @change="selectFile"
          />
        </div>

        <template v-else>
          <div class="flex flex-col gap-1">
            <Label for="ics-import-url">{{ t('app.calendar.manage.icsImport.url') }}</Label>
            <Input
              id="ics-import-url"
              v-model="url"
              type="text"
              inputmode="url"
              autocomplete="url"
              :disabled="busy"
              data-testid="ics-import-url"
            />
            <p v-if="httpUrl" class="text-danger text-xs" role="alert">
              {{ t('app.calendar.manage.icsImport.httpWarning') }}
            </p>
            <p
              v-else-if="url.trim() && !isSupportedUrl(url)"
              class="text-danger text-xs"
              role="alert"
            >
              {{ t('app.calendar.manage.icsImport.urlRequired') }}
            </p>
          </div>
          <div v-if="mode === 'subscription'" class="grid gap-3 sm:grid-cols-2">
            <div class="flex flex-col gap-1">
              <Label for="ics-subscription-name">
                {{ t('app.calendar.manage.icsImport.subscriptionName') }}
              </Label>
              <Input
                id="ics-subscription-name"
                v-model="subscriptionName"
                :placeholder="t('app.calendar.manage.icsImport.subscriptionNamePlaceholder')"
                :disabled="busy"
                autocomplete="off"
              />
            </div>
            <div class="flex flex-col gap-1">
              <Label for="ics-sync-interval">{{
                t('app.calendar.manage.icsImport.interval')
              }}</Label>
              <Input
                id="ics-sync-interval"
                v-model="syncInterval"
                type="number"
                min="1"
                :max="MAX_SYNC_INTERVAL_SECONDS"
                step="1"
                :disabled="busy"
                :aria-invalid="!validInterval"
              />
              <p v-if="!validInterval" class="text-danger text-xs" role="alert">
                {{ t('app.calendar.manage.icsImport.intervalInvalid') }}
              </p>
              <p class="text-content-muted text-xs">
                {{ t('app.calendar.manage.icsImport.intervalHint') }}
              </p>
            </div>
          </div>
        </template>

        <div class="flex flex-col gap-2">
          <Label>{{ t('app.calendar.manage.icsImport.target') }}</Label>
          <RadioGroup v-model="targetMode" :disabled="busy" class="gap-3">
            <label v-if="writableCalendars.length > 0" class="flex items-start gap-2 text-sm">
              <RadioGroupItem value="existing" class="mt-0.5" />
              <span class="flex min-w-0 flex-1 flex-col gap-2">
                <span>{{ t('app.calendar.manage.icsImport.targetExisting') }}</span>
                <Select
                  :model-value="collectionId"
                  :disabled="busy || targetMode !== 'existing'"
                  @update:model-value="collectionId = String($event ?? '')"
                >
                  <SelectTrigger class="w-full" data-testid="ics-import-collection">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem
                      v-for="item in writableCalendars"
                      :key="item.id"
                      :value="String(item.id)"
                    >
                      {{ item.name }}
                    </SelectItem>
                  </SelectContent>
                </Select>
              </span>
            </label>
            <label class="flex items-start gap-2 text-sm">
              <RadioGroupItem value="create" class="mt-0.5" />
              <span class="flex min-w-0 flex-1 flex-col gap-2">
                <span>{{ t('app.calendar.manage.icsImport.targetCreate') }}</span>
                <Input
                  v-model="createName"
                  :disabled="busy || targetMode !== 'create'"
                  :aria-label="t('app.calendar.manage.icsImport.createName')"
                  autocomplete="off"
                  data-testid="ics-import-create-name"
                />
              </span>
            </label>
          </RadioGroup>
        </div>

        <div class="flex flex-col gap-1">
          <Label for="ics-import-conflict">{{
            t('app.calendar.manage.icsImport.onConflict')
          }}</Label>
          <Select
            :model-value="onConflict"
            :disabled="busy"
            @update:model-value="onConflict = ($event as IcsImportConflict) ?? 'skip'"
          >
            <SelectTrigger
              id="ics-import-conflict"
              class="w-full"
              data-testid="ics-import-conflict"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="skip">{{
                t('app.calendar.manage.icsImport.conflictSkip')
              }}</SelectItem>
              <SelectItem value="overwrite">
                {{ t('app.calendar.manage.icsImport.conflictOverwrite') }}
              </SelectItem>
              <SelectItem value="duplicate">
                {{ t('app.calendar.manage.icsImport.conflictDuplicate') }}
              </SelectItem>
            </SelectContent>
          </Select>
          <p class="text-content-muted text-xs">
            {{ t('app.calendar.manage.icsImport.conflictHint') }}
          </p>
        </div>
      </div>

      <DialogFooter>
        <Button type="button" variant="outline" :disabled="busy" @click="open = false">
          {{ t('common.action.cancel') }}
        </Button>
        <Button
          type="button"
          :disabled="!canSubmit"
          data-testid="ics-import-submit"
          @click="submit"
        >
          <template v-if="busy">
            {{
              mode === 'subscription'
                ? t('app.calendar.manage.icsImport.creatingSubscription')
                : t('app.calendar.manage.icsImport.importing')
            }}
          </template>
          <template v-else>
            {{
              mode === 'file'
                ? t('app.calendar.manage.icsImport.runFile')
                : mode === 'url'
                  ? t('app.calendar.manage.icsImport.runUrl')
                  : t('app.calendar.manage.icsImport.createSubscription')
            }}
          </template>
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
