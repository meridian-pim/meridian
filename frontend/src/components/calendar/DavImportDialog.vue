<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import {
  discoverDavCalendars,
  importDavCalendar,
  type DavImportCalendar,
  type DavImportConflict,
  type DavImportResult,
} from '@/api/davImport'
import { isReadonlyCollection, type Collection } from '@/api/collections'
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
  success: [payload: { result: DavImportResult; createdNew: boolean }]
}>()

const { t } = useI18n()
const toasts = useToast()

const step = ref(1)
const baseUrl = ref('')
const username = ref('')
const password = ref('')
const remoteCalendars = ref<DavImportCalendar[]>([])
const selectedHref = ref('')
const targetMode = ref<'existing' | 'create'>('create')
const collectionId = ref<string>('')
const createName = ref('')
const onConflict = ref<DavImportConflict>('skip')
const discovering = ref(false)
const importing = ref(false)

const writableCalendars = computed(() =>
  props.calendars.filter((item) => !isReadonlyCollection(item)),
)

const selectedRemote = computed(
  () => remoteCalendars.value.find((item) => item.href === selectedHref.value) ?? null,
)

const canDiscover = computed(() => baseUrl.value.trim().length > 0 && !discovering.value)
const canPickRemote = computed(() => selectedHref.value.length > 0)
const canPickTarget = computed(() => {
  if (targetMode.value === 'create') return createName.value.trim().length > 0
  return collectionId.value.length > 0
})

function reset(): void {
  step.value = 1
  baseUrl.value = ''
  username.value = ''
  password.value = ''
  remoteCalendars.value = []
  selectedHref.value = ''
  targetMode.value = writableCalendars.value.length > 0 ? 'existing' : 'create'
  collectionId.value = writableCalendars.value[0] ? String(writableCalendars.value[0].id) : ''
  createName.value = ''
  onConflict.value = 'skip'
  discovering.value = false
  importing.value = false
}

watch(open, (value) => {
  if (value) reset()
})

function writeError(error: unknown): void {
  toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
}

function defaultCreateName(remote: DavImportCalendar | null): string {
  const name = remote?.display_name?.trim()
  return name || t('app.calendar.manage.davImport.defaultName')
}

async function runDiscover(): Promise<void> {
  if (!canDiscover.value) return
  discovering.value = true
  try {
    const result = await discoverDavCalendars({
      base_url: baseUrl.value.trim(),
      username: username.value.trim() || null,
      password: password.value || null,
    })
    remoteCalendars.value = result.calendars
    selectedHref.value = result.calendars[0]?.href ?? ''
    if (result.calendars.length === 0) {
      toasts.warning(t('app.calendar.manage.davImport.noCalendars'))
      return
    }
    step.value = 2
  } catch (error) {
    writeError(error)
  } finally {
    discovering.value = false
  }
}

function goTarget(): void {
  if (!canPickRemote.value) return
  createName.value = defaultCreateName(selectedRemote.value)
  if (writableCalendars.value.length === 0) {
    targetMode.value = 'create'
  } else if (!collectionId.value) {
    collectionId.value = String(writableCalendars.value[0]!.id)
    targetMode.value = 'existing'
  }
  step.value = 3
}

function goConflict(): void {
  if (!canPickTarget.value) return
  step.value = 4
}

async function runImport(): Promise<void> {
  if (importing.value || !selectedHref.value) return
  const createdNew = targetMode.value === 'create'
  if (createdNew && !createName.value.trim()) return
  if (!createdNew && !collectionId.value) return

  importing.value = true
  try {
    const result = await importDavCalendar({
      base_url: baseUrl.value.trim(),
      username: username.value.trim() || null,
      password: password.value || null,
      remote_href: selectedHref.value,
      on_conflict: onConflict.value,
      collection_id: createdNew ? null : Number(collectionId.value),
      create_collection_name: createdNew ? createName.value.trim() : null,
    })
    toasts.success(
      t('app.calendar.manage.davImport.success', {
        created: result.created,
        skipped: result.skipped,
        overwritten: result.overwritten,
        duplicated: result.duplicated,
        failed: result.failed,
      }),
    )
    if (result.truncated) {
      toasts.warning(t('app.calendar.manage.davImport.truncated'))
    }
    open.value = false
    emit('success', { result, createdNew })
  } catch (error) {
    writeError(error)
  } finally {
    importing.value = false
  }
}

function remoteLabel(item: DavImportCalendar): string {
  const name = item.display_name?.trim()
  return name || item.href
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="z-overlay sm:max-w-md" data-testid="dav-import-dialog">
      <DialogHeader>
        <DialogTitle>{{ t('app.calendar.manage.davImport.title') }}</DialogTitle>
        <DialogDescription>
          {{ t('app.calendar.manage.davImport.stepHint', { step }) }}
        </DialogDescription>
      </DialogHeader>

      <form
        v-if="step === 1"
        class="flex flex-col gap-3"
        @submit.prevent="runDiscover"
      >
        <div class="flex flex-col gap-1">
          <Label for="dav-import-url">{{ t('app.calendar.manage.davImport.baseUrl') }}</Label>
          <Input
            id="dav-import-url"
            v-model="baseUrl"
            type="url"
            autocomplete="url"
            data-testid="dav-import-url"
          />
        </div>
        <div class="flex flex-col gap-1">
          <Label for="dav-import-username">{{ t('app.calendar.manage.davImport.username') }}</Label>
          <Input
            id="dav-import-username"
            v-model="username"
            autocomplete="username"
            data-testid="dav-import-username"
          />
        </div>
        <div class="flex flex-col gap-1">
          <Label for="dav-import-password">{{ t('app.calendar.manage.davImport.password') }}</Label>
          <Input
            id="dav-import-password"
            v-model="password"
            type="password"
            autocomplete="current-password"
            data-testid="dav-import-password"
          />
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="open = false">
            {{ t('common.action.cancel') }}
          </Button>
          <Button type="submit" :disabled="!canDiscover" data-testid="dav-import-discover">
            {{
              discovering
                ? t('app.calendar.manage.davImport.discovering')
                : t('app.calendar.manage.davImport.discover')
            }}
          </Button>
        </DialogFooter>
      </form>

      <div v-else-if="step === 2" class="flex flex-col gap-3">
        <p class="text-content-muted text-sm">{{ t('app.calendar.manage.davImport.pickRemote') }}</p>
        <RadioGroup v-model="selectedHref" class="gap-2">
          <label
            v-for="item in remoteCalendars"
            :key="item.href"
            class="border-border-subtle flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2 text-sm"
          >
            <RadioGroupItem :value="item.href" class="mt-0.5" />
            <span class="min-w-0">
              <span class="text-content block truncate">{{ remoteLabel(item) }}</span>
              <span v-if="item.display_name?.trim()" class="text-content-muted block truncate font-mono text-xs">
                {{ item.href }}
              </span>
            </span>
          </label>
        </RadioGroup>
        <DialogFooter>
          <Button type="button" variant="outline" @click="step = 1">
            {{ t('app.calendar.manage.davImport.back') }}
          </Button>
          <Button
            type="button"
            :disabled="!canPickRemote"
            data-testid="dav-import-next-remote"
            @click="goTarget"
          >
            {{ t('app.calendar.manage.davImport.next') }}
          </Button>
        </DialogFooter>
      </div>

      <div v-else-if="step === 3" class="flex flex-col gap-3">
        <p class="text-content-muted text-sm">{{ t('app.calendar.manage.davImport.pickTarget') }}</p>
        <RadioGroup v-model="targetMode" class="gap-3">
          <label
            v-if="writableCalendars.length > 0"
            class="flex items-start gap-2 text-sm"
          >
            <RadioGroupItem value="existing" class="mt-0.5" />
            <span class="flex min-w-0 flex-1 flex-col gap-2">
              <span>{{ t('app.calendar.manage.davImport.targetExisting') }}</span>
              <Select
                :model-value="collectionId"
                :disabled="targetMode !== 'existing'"
                @update:model-value="collectionId = String($event ?? '')"
              >
                <SelectTrigger class="w-full" data-testid="dav-import-collection">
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
              <span>{{ t('app.calendar.manage.davImport.targetCreate') }}</span>
              <Input
                v-model="createName"
                :disabled="targetMode !== 'create'"
                autocomplete="off"
                data-testid="dav-import-create-name"
              />
            </span>
          </label>
        </RadioGroup>
        <DialogFooter>
          <Button type="button" variant="outline" @click="step = 2">
            {{ t('app.calendar.manage.davImport.back') }}
          </Button>
          <Button
            type="button"
            :disabled="!canPickTarget"
            data-testid="dav-import-next-target"
            @click="goConflict"
          >
            {{ t('app.calendar.manage.davImport.next') }}
          </Button>
        </DialogFooter>
      </div>

      <div v-else class="flex flex-col gap-3">
        <div class="flex flex-col gap-1">
          <Label>{{ t('app.calendar.manage.davImport.onConflict') }}</Label>
          <Select
            :model-value="onConflict"
            @update:model-value="onConflict = ($event as DavImportConflict) ?? 'skip'"
          >
            <SelectTrigger class="w-full" data-testid="dav-import-conflict">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="skip">{{ t('app.calendar.manage.davImport.conflictSkip') }}</SelectItem>
              <SelectItem value="overwrite">
                {{ t('app.calendar.manage.davImport.conflictOverwrite') }}
              </SelectItem>
              <SelectItem value="duplicate">
                {{ t('app.calendar.manage.davImport.conflictDuplicate') }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>
        <p class="text-content-muted text-xs">{{ t('app.calendar.manage.davImport.conflictHint') }}</p>
        <DialogFooter>
          <Button type="button" variant="outline" :disabled="importing" @click="step = 3">
            {{ t('app.calendar.manage.davImport.back') }}
          </Button>
          <Button
            type="button"
            :disabled="importing"
            data-testid="dav-import-run"
            @click="runImport"
          >
            {{
              importing
                ? t('app.calendar.manage.davImport.importing')
                : t('app.calendar.manage.davImport.run')
            }}
          </Button>
        </DialogFooter>
      </div>
    </DialogContent>
  </Dialog>
</template>
