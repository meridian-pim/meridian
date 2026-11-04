<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQueryClient } from '@tanstack/vue-query'

import { isApiError } from '@/api/client'
import {
  fetchHighlightSettings,
  type HighlightSettings,
  type HighlightSettingsValues,
  type HighlightTemplateKind,
  updateHighlightSettings,
} from '@/api/highlights'
import { queryKeys } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const settings = ref<HighlightSettings | null>(null)
const draft = ref<HighlightSettingsValues | null>(null)
const pastWindowDraft = ref('')
const futureWindowDraft = ref('')
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const savedSnapshot = ref('')

const templateKinds: { key: HighlightTemplateKind; labelKey: string }[] = [
  { key: 'birthday', labelKey: 'app.settings.highlights.birthday' },
  { key: 'anniversary', labelKey: 'app.settings.highlights.anniversary' },
  { key: 'custom', labelKey: 'app.settings.highlights.custom' },
]

function copySettings(value: HighlightSettingsValues): HighlightSettingsValues {
  return JSON.parse(JSON.stringify(value)) as HighlightSettingsValues
}

function snapshot(): string {
  if (!draft.value) return ''
  return JSON.stringify({
    ...draft.value,
    past_window_years: pastWindowDraft.value,
    future_window_years: futureWindowDraft.value,
  })
}

const hasUnsavedChanges = computed(() => draft.value !== null && snapshot() !== savedSnapshot.value)

function setDraft(value: HighlightSettingsValues): void {
  draft.value = copySettings(value)
  pastWindowDraft.value = String(value.past_window_years)
  futureWindowDraft.value = String(value.future_window_years)
}

function isValidWindow(value: string): boolean {
  const number = Number(value)
  return Number.isSafeInteger(number) && number >= 0 && number <= 50
}

function variableSyntax(name: string): string {
  return `{{ ${name} }}`
}

const canSave = computed(
  () =>
    hasUnsavedChanges.value &&
    !saving.value &&
    isValidWindow(pastWindowDraft.value) &&
    isValidWindow(futureWindowDraft.value),
)

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const loaded = await fetchHighlightSettings()
    settings.value = loaded
    setDraft(loaded.values)
    savedSnapshot.value = snapshot()
  } catch (cause) {
    error.value = isApiError(cause) ? cause.message : t('common.error.generic')
  } finally {
    loading.value = false
  }
}

function restoreDefaults(): void {
  if (!settings.value || saving.value) return
  setDraft(settings.value.defaults)
  error.value = ''
}

async function save(): Promise<void> {
  if (!draft.value || !canSave.value) return
  saving.value = true
  error.value = ''
  try {
    const saved = await updateHighlightSettings({
      ...draft.value,
      past_window_years: Number(pastWindowDraft.value),
      future_window_years: Number(futureWindowDraft.value),
    })
    settings.value = saved
    setDraft(saved.values)
    savedSnapshot.value = snapshot()
    toasts.success(t('app.settings.highlights.saved'))
    void queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
    void queryClient.invalidateQueries({ queryKey: queryKeys.highlights.all })
    void queryClient.invalidateQueries({ queryKey: queryKeys.widget.all })
  } catch (cause) {
    error.value = isApiError(cause) ? cause.message : t('common.error.generic')
  } finally {
    saving.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <section class="flex flex-col gap-8">
    <header class="flex flex-col gap-2">
      <h2 class="text-content text-base font-medium">
        {{ t('app.settings.highlights.title') }}
      </h2>
      <p class="text-content-muted max-w-3xl text-sm leading-6">
        {{ t('app.settings.highlights.description') }}
      </p>
    </header>

    <div
      v-if="loading"
      class="flex flex-col gap-5"
      aria-busy="true"
      :aria-label="t('common.loading')"
    >
      <section class="border-border-subtle flex flex-col gap-4 border-y py-5">
        <Skeleton class="h-4 w-40" />
        <Skeleton class="h-3 w-64 max-w-full" />
        <Skeleton class="h-10 w-48" />
      </section>
      <section class="flex flex-col gap-4">
        <Skeleton class="h-4 w-32" />
        <Skeleton class="h-3 w-56 max-w-full" />
        <Skeleton class="h-24 w-full" />
        <Skeleton class="h-24 w-full" />
      </section>
    </div>

    <div v-else-if="error && !settings" class="flex flex-col items-start gap-3" role="alert">
      <p class="text-danger text-sm">{{ error }}</p>
      <Button variant="outline" size="sm" @click="load">{{ t('common.action.retry') }}</Button>
    </div>

    <template v-else-if="settings && draft">
      <section class="border-border-subtle flex flex-col gap-4 border-y py-5">
        <div class="flex flex-col gap-1">
          <h3 class="text-content text-sm font-semibold">
            {{ t('app.settings.highlights.windowTitle') }}
          </h3>
          <p class="text-content-muted text-sm leading-6">
            {{ t('app.settings.highlights.windowHint') }}
          </p>
        </div>

        <div class="grid gap-4 sm:grid-cols-2">
          <div class="flex flex-col gap-2">
            <Label for="highlights-past-years">
              {{ t('app.settings.highlights.pastYears') }}
            </Label>
            <Input
              id="highlights-past-years"
              :model-value="pastWindowDraft"
              type="number"
              min="0"
              max="50"
              step="1"
              inputmode="numeric"
              :disabled="saving"
              @update:model-value="pastWindowDraft = String($event)"
            />
          </div>
          <div class="flex flex-col gap-2">
            <Label for="highlights-future-years">
              {{ t('app.settings.highlights.futureYears') }}
            </Label>
            <Input
              id="highlights-future-years"
              :model-value="futureWindowDraft"
              type="number"
              min="0"
              max="50"
              step="1"
              inputmode="numeric"
              :disabled="saving"
              @update:model-value="futureWindowDraft = String($event)"
            />
          </div>
        </div>

        <p class="text-content-muted text-xs leading-5">
          {{ t('app.settings.highlights.windowRange') }}
        </p>
      </section>

      <section class="flex flex-col gap-6">
        <div class="flex flex-col gap-1">
          <h3 class="text-content text-sm font-semibold">
            {{ t('app.settings.highlights.templatesTitle') }}
          </h3>
          <p class="text-content-muted text-sm leading-6">
            {{ t('app.settings.highlights.templatesHint') }}
          </p>
        </div>

        <section
          v-for="(kind, index) in templateKinds"
          :key="kind.key"
          class="flex flex-col gap-4"
          :class="index < templateKinds.length - 1 ? 'border-border-subtle border-b pb-6' : ''"
        >
          <h4 class="text-content text-sm font-semibold">{{ t(kind.labelKey) }}</h4>

          <div class="flex flex-col gap-2">
            <Label :for="`highlights-${kind.key}-summary`">
              {{ t('app.settings.highlights.summaryTemplate') }}
            </Label>
            <Textarea
              :id="`highlights-${kind.key}-summary`"
              :model-value="draft.templates[kind.key].summary_template"
              rows="2"
              maxlength="4096"
              :disabled="saving"
              :aria-describedby="`highlights-${kind.key}-summary-hint`"
              @update:model-value="draft.templates[kind.key].summary_template = String($event)"
            />
            <p
              :id="`highlights-${kind.key}-summary-hint`"
              class="text-content-muted text-xs leading-5"
            >
              {{ t('app.settings.highlights.summaryHint') }}
            </p>
          </div>

          <div class="flex flex-col gap-2">
            <Label :for="`highlights-${kind.key}-description`">
              {{ t('app.settings.highlights.descriptionTemplate') }}
            </Label>
            <Textarea
              :id="`highlights-${kind.key}-description`"
              :model-value="draft.templates[kind.key].description_template"
              rows="3"
              maxlength="4096"
              :disabled="saving"
              :aria-describedby="`highlights-${kind.key}-description-hint`"
              @update:model-value="draft.templates[kind.key].description_template = String($event)"
            />
            <p
              :id="`highlights-${kind.key}-description-hint`"
              class="text-content-muted text-xs leading-5"
            >
              {{ t('app.settings.highlights.descriptionHint') }}
            </p>
          </div>
        </section>
      </section>

      <section class="border-border-subtle flex flex-col gap-3 border-t pt-5">
        <h3 class="text-content text-sm font-semibold">
          {{ t('app.settings.highlights.variablesTitle') }}
        </h3>
        <p class="text-content-muted text-sm leading-6">
          {{ t('app.settings.highlights.variablesHint') }}
        </p>
        <ul class="grid gap-x-6 gap-y-2 sm:grid-cols-2">
          <li
            v-for="variable in settings.variables"
            :key="variable.name"
            class="text-content-muted text-sm leading-5"
          >
            <code class="text-content text-xs">{{ variableSyntax(variable.name) }}</code>
            <span class="ml-2">{{ t(`app.settings.highlights.variable.${variable.name}`) }}</span>
          </li>
        </ul>
        <p class="text-content-muted text-sm leading-6">
          {{ t('app.settings.highlights.example') }}
        </p>
      </section>

      <div class="flex flex-col items-start gap-3 sm:flex-row sm:items-center">
        <Button :disabled="!canSave" @click="save">
          {{ saving ? t('app.settings.highlights.saving') : t('app.settings.highlights.save') }}
        </Button>
        <Button variant="outline" :disabled="saving" @click="restoreDefaults">
          {{ t('app.settings.highlights.restoreDefaults') }}
        </Button>
        <p v-if="error" class="text-danger text-sm sm:ml-auto" role="alert" aria-live="polite">
          {{ error }}
        </p>
        <p v-else-if="hasUnsavedChanges" class="text-content-muted text-sm sm:ml-auto">
          {{ t('app.settings.highlights.unsaved') }}
        </p>
      </div>
    </template>
  </section>
</template>
