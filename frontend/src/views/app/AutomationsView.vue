<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Copy, History, Pencil, Play, Plus, Trash2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import {
  createAutomation,
  deleteAutomation,
  fetchAutomationRuns,
  fetchAutomations,
  runAutomation,
  updateAutomation,
  type AutomationCreated,
  type AutomationRule,
  type AutomationRuleInput,
  type AutomationRun,
  type AutomationTriggerType,
} from '@/api/automations'
import { queryKeys } from '@/api/queryKeys'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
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
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'

type ComponentSelection = 'both' | 'VEVENT' | 'VTODO' | 'none'

const ACKNOWLEDGEMENT_KEY = 'meridian.automation.warning.acknowledged.v1'
const TRIGGER_TYPES: AutomationTriggerType[] = [
  'manual',
  'webhook',
  'on_change',
  'interval',
  'cron',
]

const { t, locale } = useI18n()
const auth = useAuthStore()
const toasts = useToast()
const queryClient = useQueryClient()
const currentUserId = computed(() => auth.user?.id ?? null)

const rulesQuery = useQuery({
  queryKey: computed(() => queryKeys.automations.account(currentUserId.value)),
  queryFn: ({ signal }) => fetchAutomations(signal),
  enabled: computed(() => currentUserId.value !== null),
})

const rules = computed(() =>
  currentUserId.value === null ? [] : (rulesQuery.data.value ?? []),
)
const listError = computed(() =>
  rulesQuery.error.value instanceof ApiError
    ? rulesQuery.error.value.message
    : t('app.automations.loadError'),
)

const runRuleId = ref<number | null>(null)
watch(
  currentUserId,
  () => {
    runRuleId.value = null
  },
  { flush: 'sync' },
)
const runsQuery = useQuery({
  queryKey: computed(() =>
    queryKeys.automations.runs(currentUserId.value, runRuleId.value ?? 0),
  ),
  queryFn: ({ signal }) => fetchAutomationRuns(runRuleId.value as number, signal),
  enabled: computed(() => currentUserId.value !== null && runRuleId.value != null),
})
const runs = computed(() => runsQuery.data.value ?? [])
const runsError = computed(() =>
  runsQuery.error.value instanceof ApiError
    ? runsQuery.error.value.message
    : t('app.automations.runsError'),
)

const busyRuleId = ref<number | null>(null)
const runningRuleId = ref<number | null>(null)
const editorOpen = ref(false)
const saving = ref(false)
const formError = ref('')
const editingRule = ref<AutomationRule | null>(null)
const nameDraft = ref('')
const enabledDraft = ref(true)
const triggerTypeDraft = ref<AutomationTriggerType>('manual')
const componentSelectionDraft = ref<ComponentSelection>('both')
const intervalSecondsDraft = ref('300')
const cronExpressionDraft = ref('0 9 * * 1-5')
const timezoneDraft = ref('UTC')
const matchDraft = ref('{}')
const scriptDraft = ref('')

const firstUseWarningOpen = ref(false)
const acknowledgementKey = ref<string | null>(null)
watch(
  () => auth.user?.id,
  (userId) => {
    if (userId == null) return
    acknowledgementKey.value = ACKNOWLEDGEMENT_KEY + ':' + userId
    firstUseWarningOpen.value = localStorage.getItem(acknowledgementKey.value) !== 'acknowledged'
  },
  { immediate: true },
)

const issuedSecret = ref('')
const issuedSecretRuleName = ref('')
const secretDialogOpen = ref(false)

function acknowledgeFirstUse(): void {
  if (acknowledgementKey.value) {
    localStorage.setItem(acknowledgementKey.value, 'acknowledged')
  }
  firstUseWarningOpen.value = false
}

function onFirstUseWarningOpenChange(open: boolean): void {
  firstUseWarningOpen.value = open
  if (!open) acknowledgeFirstUse()
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function componentSelection(rule: AutomationRule): ComponentSelection {
  const configured = rule.trigger_config.components
  if (!Array.isArray(configured)) return 'both'
  const components = configured.filter(
    (value): value is 'VEVENT' | 'VTODO' => value === 'VEVENT' || value === 'VTODO',
  )
  if (components.length === 0) return 'none'
  if (components.includes('VEVENT') && components.includes('VTODO')) return 'both'
  return components[0] ?? 'none'
}

function componentName(value: 'VEVENT' | 'VTODO'): string {
  return value === 'VEVENT'
    ? t('app.automations.triggerSummary.components.VEVENT')
    : t('app.automations.triggerSummary.components.VTODO')
}

function componentSelectionName(value: ComponentSelection): string {
  switch (value) {
    case 'both':
      return t('app.automations.componentSelection.both')
    case 'VEVENT':
      return t('app.automations.componentSelection.VEVENT')
    case 'VTODO':
      return t('app.automations.componentSelection.VTODO')
    case 'none':
      return t('app.automations.componentSelection.none')
  }
}

function triggerTypeName(value: AutomationTriggerType): string {
  switch (value) {
    case 'manual':
      return t('app.automations.triggerType.manual')
    case 'webhook':
      return t('app.automations.triggerType.webhook')
    case 'on_change':
      return t('app.automations.triggerType.on_change')
    case 'interval':
      return t('app.automations.triggerType.interval')
    case 'cron':
      return t('app.automations.triggerType.cron')
  }
}

function triggerSummary(rule: AutomationRule): string {
  switch (rule.trigger_type) {
    case 'manual':
      return t('app.automations.triggerSummary.manual')
    case 'webhook':
      return t('app.automations.triggerSummary.webhook')
    case 'on_change': {
      const configured = rule.trigger_config.components
      const components = Array.isArray(configured)
        ? configured
            .filter((value): value is 'VEVENT' | 'VTODO' => value === 'VEVENT' || value === 'VTODO')
            .map(componentName)
        : [componentName('VEVENT'), componentName('VTODO')]
      return t('app.automations.triggerSummary.onChange', {
        components: components.join(', ') || t('app.automations.triggerSummary.components.none'),
      })
    }
    case 'interval': {
      const seconds = rule.trigger_config.seconds
      return typeof seconds === 'number'
        ? t('app.automations.triggerSummary.interval', { seconds })
        : t('app.automations.triggerSummary.unknown')
    }
    case 'cron': {
      const expression = rule.trigger_config.expression
      const timezone = rule.trigger_config.timezone
      return typeof expression === 'string'
        ? t('app.automations.triggerSummary.cron', {
            expression,
            timezone: typeof timezone === 'string' ? timezone : 'UTC',
          })
        : t('app.automations.triggerSummary.unknown')
    }
  }
}

function formatTimestamp(value: string | null | undefined): string {
  if (!value) return t('app.automations.unknownTime')
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'short',
    timeStyle: 'short',
  }).format(date)
}

function runStateLabel(run: AutomationRun): string {
  const state = run.status ?? run.state
  switch (state) {
    case 'queued':
    case 'pending':
      return t('app.automations.runState.queued')
    case 'running':
      return t('app.automations.runState.running')
    case 'done':
    case 'success':
    case 'succeeded':
      return t('app.automations.runState.succeeded')
    case 'failed':
      return t('app.automations.runState.failed')
    case 'cancelled':
      return t('app.automations.runState.cancelled')
    default:
      return t('app.automations.runState.unknown', { state })
  }
}

function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : t('common.error.generic')
}

function resetDraft(): void {
  editingRule.value = null
  nameDraft.value = ''
  enabledDraft.value = true
  triggerTypeDraft.value = 'manual'
  componentSelectionDraft.value = 'both'
  intervalSecondsDraft.value = '300'
  cronExpressionDraft.value = '0 9 * * 1-5'
  timezoneDraft.value = 'UTC'
  matchDraft.value = '{}'
  scriptDraft.value = ''
  formError.value = ''
}

function openCreate(): void {
  resetDraft()
  editorOpen.value = true
}

function openEdit(rule: AutomationRule): void {
  editingRule.value = rule
  nameDraft.value = rule.name
  enabledDraft.value = rule.enabled
  triggerTypeDraft.value = rule.trigger_type
  componentSelectionDraft.value = componentSelection(rule)
  intervalSecondsDraft.value =
    typeof rule.trigger_config.seconds === 'number' ? String(rule.trigger_config.seconds) : '300'
  cronExpressionDraft.value =
    typeof rule.trigger_config.expression === 'string'
      ? rule.trigger_config.expression
      : '0 9 * * 1-5'
  timezoneDraft.value =
    typeof rule.trigger_config.timezone === 'string' ? rule.trigger_config.timezone : 'UTC'
  matchDraft.value = JSON.stringify(rule.match, null, 2)
  scriptDraft.value = rule.script
  formError.value = ''
  editorOpen.value = true
}

function onEditorOpenChange(open: boolean): void {
  if (!open && saving.value) return
  editorOpen.value = open
  if (!open) resetDraft()
}

function updateTriggerType(value: unknown): void {
  if (typeof value !== 'string' || !TRIGGER_TYPES.includes(value as AutomationTriggerType)) return
  triggerTypeDraft.value = value as AutomationTriggerType
  formError.value = ''
}

function updateComponentSelection(value: unknown): void {
  if (value === 'both' || value === 'VEVENT' || value === 'VTODO' || value === 'none') {
    componentSelectionDraft.value = value
  }
}

function buildRuleInput(): AutomationRuleInput | null {
  const name = nameDraft.value.trim()
  if (!name) {
    formError.value = t('app.automations.nameRequired')
    return null
  }
  if (!scriptDraft.value.trim()) {
    formError.value = t('app.automations.scriptRequired')
    return null
  }

  let triggerConfig: Record<string, unknown> = {}
  let match: Record<string, unknown> = {}

  if (triggerTypeDraft.value === 'on_change') {
    const selectedComponents =
      componentSelectionDraft.value === 'both'
        ? ['VEVENT', 'VTODO']
        : componentSelectionDraft.value === 'none'
          ? []
          : [componentSelectionDraft.value]
    triggerConfig = { components: selectedComponents }
    try {
      const parsed: unknown = JSON.parse(matchDraft.value.trim() || '{}')
      if (!isRecord(parsed)) throw new TypeError('match must be an object')
      match = parsed
    } catch {
      formError.value = t('app.automations.matchJsonError')
      return null
    }
  } else if (editingRule.value?.trigger_type === triggerTypeDraft.value) {
    match = editingRule.value.match
  }

  if (triggerTypeDraft.value === 'interval') {
    const seconds = Number(intervalSecondsDraft.value)
    if (!Number.isInteger(seconds) || seconds < 60 || seconds > 31_536_000) {
      formError.value = t('app.automations.intervalInvalid')
      return null
    }
    triggerConfig = { seconds }
  } else if (triggerTypeDraft.value === 'cron') {
    if (!cronExpressionDraft.value.trim() || !timezoneDraft.value.trim()) {
      formError.value = t('app.automations.cronRequired')
      return null
    }
    triggerConfig = {
      expression: cronExpressionDraft.value.trim(),
      timezone: timezoneDraft.value.trim(),
    }
  } else if (triggerTypeDraft.value === 'manual' && editingRule.value?.trigger_type === 'manual') {
    triggerConfig = editingRule.value.trigger_config
  }

  return {
    name,
    enabled: enabledDraft.value,
    trigger_type: triggerTypeDraft.value,
    trigger_config: triggerConfig,
    match,
    script: scriptDraft.value,
  }
}

async function saveRule(): Promise<void> {
  if (saving.value) return
  formError.value = ''
  const body = buildRuleInput()
  if (!body) return

  saving.value = true
  const existingId = editingRule.value?.id
  const isEditing = existingId != null
  let created: AutomationCreated | null = null
  try {
    if (existingId != null) {
      await updateAutomation(existingId, body)
    } else {
      created = await createAutomation(body)
    }
    await queryClient.invalidateQueries({
      queryKey: queryKeys.automations.account(currentUserId.value),
    })
    editorOpen.value = false
    resetDraft()
    toasts.success(t(isEditing ? 'app.automations.ruleUpdated' : 'app.automations.ruleCreated'))
    if (created?.webhook_secret) {
      issuedSecretRuleName.value = created.name
      issuedSecret.value = created.webhook_secret
      secretDialogOpen.value = true
    }
  } catch (error) {
    formError.value = errorMessage(error)
  } finally {
    saving.value = false
  }
}

async function setRuleEnabled(rule: AutomationRule, enabled: boolean): Promise<void> {
  if (busyRuleId.value != null) return
  busyRuleId.value = rule.id
  try {
    await updateAutomation(rule.id, {
      name: rule.name,
      enabled,
      trigger_type: rule.trigger_type,
      trigger_config: rule.trigger_config,
      match: rule.match,
      script: rule.script,
    })
    await queryClient.invalidateQueries({
      queryKey: queryKeys.automations.account(currentUserId.value),
    })
    toasts.success(t(enabled ? 'app.automations.ruleEnabled' : 'app.automations.ruleDisabled'))
  } catch (error) {
    toasts.error(errorMessage(error))
  } finally {
    busyRuleId.value = null
  }
}

async function deleteRule(rule: AutomationRule): Promise<void> {
  if (busyRuleId.value != null) return
  const accepted = await confirm({
    title: t('app.automations.deleteTitle'),
    description: t('app.automations.deleteDescription'),
    confirmLabel: t('app.automations.deleteAction'),
    destructive: true,
  })
  if (!accepted) return

  busyRuleId.value = rule.id
  try {
    await deleteAutomation(rule.id)
    if (runRuleId.value === rule.id) runRuleId.value = null
    await queryClient.invalidateQueries({
      queryKey: queryKeys.automations.account(currentUserId.value),
    })
    toasts.success(t('app.automations.ruleDeleted'))
  } catch (error) {
    toasts.error(errorMessage(error))
  } finally {
    busyRuleId.value = null
  }
}

async function runRule(rule: AutomationRule): Promise<void> {
  if (!rule.enabled || runningRuleId.value != null) return
  runningRuleId.value = rule.id
  try {
    await runAutomation(rule.id)
    toasts.success(t('app.automations.runQueued'))
    await queryClient.invalidateQueries({
      queryKey: queryKeys.automations.runs(currentUserId.value, rule.id),
    })
  } catch (error) {
    toasts.error(errorMessage(error))
  } finally {
    runningRuleId.value = null
  }
}

function toggleRuns(rule: AutomationRule): void {
  runRuleId.value = runRuleId.value === rule.id ? null : rule.id
}

function closeSecretDialog(): void {
  secretDialogOpen.value = false
  issuedSecret.value = ''
  issuedSecretRuleName.value = ''
}

function onSecretDialogOpenChange(open: boolean): void {
  if (!open) closeSecretDialog()
  else secretDialogOpen.value = true
}

async function copySecret(): Promise<void> {
  if (!issuedSecret.value) return
  try {
    await navigator.clipboard.writeText(issuedSecret.value)
    toasts.success(t('app.automations.secret.copied'))
  } catch {
    toasts.error(t('app.automations.secret.copyFailed'))
  }
}
</script>

<template>
  <div class="mx-auto flex w-full max-w-5xl flex-col gap-5 p-4 md:gap-6 md:p-6">
    <header class="flex flex-wrap items-start justify-between gap-4">
      <div class="min-w-0">
        <h1 class="text-content text-2xl font-semibold">{{ t('app.automations.title') }}</h1>
        <p class="text-content-muted mt-1 max-w-2xl text-sm">
          {{ t('app.automations.description') }}
        </p>
      </div>
      <Button type="button" class="shrink-0" @click="openCreate">
        <Plus data-icon="inline-start" />
        {{ t('app.automations.create') }}
      </Button>
    </header>

    <ErrorState
      v-if="rulesQuery.isError.value"
      :message="listError"
      @retry="() => void rulesQuery.refetch()"
    />
    <p
      v-else-if="rulesQuery.isPending.value && rules.length === 0"
      class="text-content-muted py-12 text-center text-sm"
      role="status"
    >
      {{ t('common.loading') }}
    </p>
    <EmptyState
      v-else-if="rules.length === 0"
      :description="t('app.automations.emptyHint')"
      :action-label="t('app.automations.create')"
      :icon="History"
      @action="openCreate"
    />
    <section v-else class="flex flex-col gap-3" :aria-label="t('app.automations.title')">
      <Card v-for="rule in rules" :key="rule.id">
        <CardHeader class="flex flex-row flex-wrap items-start justify-between gap-3">
          <div class="min-w-0">
            <CardTitle class="break-words">{{ rule.name }}</CardTitle>
            <CardDescription class="mt-1">{{ triggerSummary(rule) }}</CardDescription>
            <p v-if="rule.next_run_at" class="text-content-muted mt-2 text-xs">
              {{ t('app.automations.nextRun', { time: formatTimestamp(rule.next_run_at) }) }}
            </p>
          </div>
          <label class="text-content-muted flex shrink-0 items-center gap-2 text-xs">
            <span>{{
              rule.enabled ? t('app.automations.enable') : t('app.automations.disable')
            }}</span>
            <Switch
              :model-value="rule.enabled"
              :disabled="busyRuleId === rule.id"
              :aria-label="t('app.automations.toggleRule', { name: rule.name })"
              @update:model-value="(value) => setRuleEnabled(rule, value === true)"
            />
          </label>
        </CardHeader>
        <CardContent v-if="runRuleId === rule.id" class="border-border-subtle border-t pt-4">
          <p
            v-if="runsQuery.isPending.value && runs.length === 0"
            class="text-content-muted text-sm"
            role="status"
          >
            {{ t('app.automations.runsLoading') }}
          </p>
          <ErrorState
            v-else-if="runsQuery.isError.value"
            :message="runsError"
            @retry="() => void runsQuery.refetch()"
          />
          <p v-else-if="runs.length === 0" class="text-content-muted text-sm">
            {{ t('app.automations.runsEmpty') }}
          </p>
          <ol v-else class="flex flex-col divide-y divide-border-subtle">
            <li
              v-for="run in runs"
              :key="run.queue_id"
              class="flex flex-col gap-1 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between sm:gap-4"
            >
              <div class="min-w-0">
                <p class="text-content text-sm font-medium">{{ runStateLabel(run) }}</p>
                <p class="text-content-muted mt-1 text-xs">
                  {{
                    t('app.automations.runTime', {
                      time: formatTimestamp(run.finished_at ?? run.started_at),
                    })
                  }}
                  · {{ t('app.automations.attempts', { count: run.attempt }) }}
                </p>
                <p v-if="run.error" class="text-danger mt-2 break-words text-xs" role="alert">
                  {{ t('app.automations.runError', { message: run.error }) }}
                </p>
              </div>
              <p class="text-content-muted shrink-0 font-mono text-xs">#{{ run.queue_id }}</p>
            </li>
          </ol>
        </CardContent>
        <CardFooter class="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" @click="toggleRuns(rule)">
            <History data-icon="inline-start" />
            {{
              runRuleId === rule.id
                ? t('app.automations.hideHistory')
                : t('app.automations.history')
            }}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            :disabled="!rule.enabled || runningRuleId === rule.id"
            @click="runRule(rule)"
          >
            <Play data-icon="inline-start" />
            {{ t('app.automations.run') }}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            :disabled="busyRuleId === rule.id"
            @click="openEdit(rule)"
          >
            <Pencil data-icon="inline-start" />
            {{ t('app.automations.editAction') }}
          </Button>
          <Button
            type="button"
            variant="destructive"
            size="sm"
            :disabled="busyRuleId === rule.id"
            @click="deleteRule(rule)"
          >
            <Trash2 data-icon="inline-start" />
            {{ t('app.automations.deleteAction') }}
          </Button>
        </CardFooter>
      </Card>
    </section>

    <Dialog :open="editorOpen" @update:open="onEditorOpenChange">
      <DialogContent class="z-overlay max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>
            {{ editingRule ? t('app.automations.edit') : t('app.automations.create') }}
          </DialogTitle>
          <DialogDescription>{{ t('app.automations.description') }}</DialogDescription>
        </DialogHeader>

        <form class="flex flex-col gap-5" @submit.prevent="saveRule">
          <div class="flex flex-col gap-2">
            <Label for="automation-name">{{ t('app.automations.name') }}</Label>
            <Input
              id="automation-name"
              v-model="nameDraft"
              :placeholder="t('app.automations.namePlaceholder')"
              maxlength="200"
              required
            />
          </div>

          <div class="flex flex-col gap-2">
            <Label for="automation-trigger">{{ t('app.automations.trigger') }}</Label>
            <Select
              :model-value="triggerTypeDraft"
              :disabled="editingRule?.trigger_type === 'webhook'"
              @update:model-value="updateTriggerType"
            >
              <SelectTrigger id="automation-trigger" class="w-full">
                <SelectValue>{{ triggerTypeName(triggerTypeDraft) }}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectGroup>
                  <SelectItem
                    v-for="trigger in TRIGGER_TYPES"
                    :key="trigger"
                    :value="trigger"
                    :disabled="
                      editingRule != null &&
                      trigger === 'webhook' &&
                      editingRule.trigger_type !== 'webhook'
                    "
                  >
                    {{ triggerTypeName(trigger) }}
                  </SelectItem>
                </SelectGroup>
              </SelectContent>
            </Select>
            <p v-if="editingRule" class="text-content-muted text-xs">
              {{ t('app.automations.triggerTypeLocked') }}
            </p>
          </div>

          <div v-if="triggerTypeDraft === 'on_change'" class="flex flex-col gap-4">
            <div class="flex flex-col gap-2">
              <Label for="automation-components">{{ t('app.automations.components') }}</Label>
              <Select
                :model-value="componentSelectionDraft"
                @update:model-value="updateComponentSelection"
              >
                <SelectTrigger id="automation-components" class="w-full">
                  <SelectValue>{{ componentSelectionName(componentSelectionDraft) }}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    <SelectItem value="both">{{ componentSelectionName('both') }}</SelectItem>
                    <SelectItem value="VEVENT">{{ componentSelectionName('VEVENT') }}</SelectItem>
                    <SelectItem value="VTODO">{{ componentSelectionName('VTODO') }}</SelectItem>
                    <SelectItem value="none">{{ componentSelectionName('none') }}</SelectItem>
                  </SelectGroup>
                </SelectContent>
              </Select>
            </div>
            <div class="flex flex-col gap-2">
              <Label for="automation-match">{{ t('app.automations.match') }}</Label>
              <Textarea
                id="automation-match"
                v-model="matchDraft"
                class="min-h-24 font-mono text-xs"
                spellcheck="false"
              />
              <p class="text-content-muted text-xs">{{ t('app.automations.matchHint') }}</p>
            </div>
          </div>

          <div v-if="triggerTypeDraft === 'interval'" class="flex flex-col gap-2">
            <Label for="automation-interval">{{ t('app.automations.intervalSeconds') }}</Label>
            <Input
              id="automation-interval"
              v-model="intervalSecondsDraft"
              type="number"
              min="60"
              max="31536000"
              step="1"
            />
            <p class="text-content-muted text-xs">{{ t('app.automations.intervalHint') }}</p>
          </div>

          <div v-if="triggerTypeDraft === 'cron'" class="grid gap-4 sm:grid-cols-2">
            <div class="flex flex-col gap-2">
              <Label for="automation-cron">{{ t('app.automations.cronExpression') }}</Label>
              <Input id="automation-cron" v-model="cronExpressionDraft" />
              <p class="text-content-muted text-xs">{{ t('app.automations.cronHint') }}</p>
            </div>
            <div class="flex flex-col gap-2">
              <Label for="automation-timezone">{{ t('app.automations.timezone') }}</Label>
              <Input id="automation-timezone" v-model="timezoneDraft" />
              <p class="text-content-muted text-xs">{{ t('app.automations.timezoneHint') }}</p>
            </div>
          </div>

          <div class="flex flex-col gap-2">
            <Label for="automation-script">{{ t('app.automations.script') }}</Label>
            <Textarea
              id="automation-script"
              v-model="scriptDraft"
              class="min-h-56 font-mono text-xs leading-5"
              :maxlength="65536"
              :placeholder="t('app.automations.scriptPlaceholder')"
              spellcheck="false"
              required
            />
            <p class="text-content-muted text-xs">{{ t('app.automations.scriptHint') }}</p>
          </div>

          <label class="flex items-center gap-3">
            <Switch v-model="enabledDraft" />
            <span class="text-sm">{{ t('app.automations.enabled') }}</span>
          </label>

          <p v-if="formError" class="text-danger text-sm" role="alert">{{ formError }}</p>
          <DialogFooter class="flex-row flex-wrap justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              :disabled="saving"
              @click="onEditorOpenChange(false)"
            >
              {{ t('common.action.cancel') }}
            </Button>
            <Button type="submit" :disabled="saving">
              {{ saving ? t('common.loading') : t('app.automations.save') }}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>

    <Dialog :open="secretDialogOpen" @update:open="onSecretDialogOpenChange">
      <DialogContent class="z-overlay sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{{ t('app.automations.secret.title') }}</DialogTitle>
          <DialogDescription>
            {{ t('app.automations.secret.description') }}
            <span v-if="issuedSecretRuleName" class="text-content font-medium">
              {{ issuedSecretRuleName }}
            </span>
          </DialogDescription>
        </DialogHeader>
        <code
          class="bg-surface-sunken text-content block max-h-40 overflow-auto rounded-md border border-border-subtle px-3 py-3 font-mono text-xs break-all select-all"
          >{{ issuedSecret }}</code
        >
        <DialogFooter>
          <Button type="button" variant="outline" @click="copySecret">
            <Copy data-icon="inline-start" />
            {{ t('app.automations.secret.copy') }}
          </Button>
          <Button type="button" @click="closeSecretDialog">
            {{ t('app.automations.secret.close') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <AlertDialog :open="firstUseWarningOpen" @update:open="onFirstUseWarningOpenChange">
      <AlertDialogContent class="z-overlay sm:max-w-xl">
        <AlertDialogHeader>
          <AlertDialogTitle>{{ t('app.automations.firstUse.title') }}</AlertDialogTitle>
          <AlertDialogDescription>
            {{ t('app.automations.firstUse.description') }}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogAction @click="acknowledgeFirstUse">
            {{ t('app.automations.firstUse.acknowledge') }}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </div>
</template>
