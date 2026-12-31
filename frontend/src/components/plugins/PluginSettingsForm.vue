<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type {
  PluginSettingOut,
  PluginSettingValue,
  PluginSettingWriteIn,
  SettingScalar,
} from '@/api/plugins'
import CatalogGrant from './CatalogGrant.vue'
import ProjectGrant from './ProjectGrant.vue'
import SettingRow from '@/components/admin/SettingRow.vue'
import OrderedCollectionSettingRow from '@/components/plugins/OrderedCollectionSettingRow.vue'
import {
  type PluginSaveError,
  isPluginSettingVisible,
  nextSettingDrafts,
  pluginSettingToRow,
  serverSettingValue,
} from '@/components/plugins/pluginSettings'
import { Button } from '@/components/ui/button'
import { useConfirm } from '@/composables/useConfirm'

const props = withDefaults(
  defineProps<{
    catalogPlugin?: string
    catalogVersion?: number
    items: readonly PluginSettingOut[]
    saving?: boolean
    emptyDescription: string
    variant?: 'admin' | 'user'
    saveChanges?: (items: PluginSettingWriteIn[]) => Promise<boolean | PluginSaveError>
  }>(),
  { variant: 'user' },
)

const { t } = useI18n()
const { confirm: confirmAction } = useConfirm()
const draftValues = reactive<Record<string, SettingScalar | null>>({})
const serverValues = reactive<Record<string, SettingScalar | null>>({})
const collectionDrafts = reactive<Record<string, number[]>>({})
const collectionServer = reactive<Record<string, number[]>>({})
const saveError = ref<PluginSaveError | null>(null)
const errorSummary = ref<HTMLElement | null>(null)
const pendingUnsets = reactive(new Set<string>())
let draftRevision = 0

function effectiveCollectionValue(item: PluginSettingOut): number[] {
  const value = Array.isArray(item.value)
    ? item.value
    : Array.isArray(item.default)
      ? item.default
      : []
  return value.filter((id): id is number => typeof id === 'number')
}

function equal(left: unknown, right: unknown): boolean {
  return JSON.stringify(left) === JSON.stringify(right)
}

function resetDrafts(): void {
  const merged = nextSettingDrafts(props.items, draftValues, serverValues)
  for (const key of Object.keys(draftValues)) {
    if (!Object.prototype.hasOwnProperty.call(merged.drafts, key)) delete draftValues[key]
  }
  for (const key of Object.keys(serverValues)) {
    if (!Object.prototype.hasOwnProperty.call(merged.server, key)) delete serverValues[key]
  }
  Object.assign(draftValues, merged.drafts)
  Object.assign(serverValues, merged.server)

  const nextCollectionServer: Record<string, number[]> = {}
  for (const item of props.items.filter((candidate) => candidate.type === 'collection_list')) {
    const next = effectiveCollectionValue(item)
    const previous = collectionServer[item.key]
    const current = collectionDrafts[item.key]
    collectionDrafts[item.key] =
      previous === undefined ||
      current === undefined ||
      equal(current, previous) ||
      !equal(next, previous)
        ? [...next]
        : [...current]
    nextCollectionServer[item.key] = [...next]
  }
  for (const key of Object.keys(collectionDrafts)) {
    if (!Object.prototype.hasOwnProperty.call(nextCollectionServer, key))
      delete collectionDrafts[key]
  }
  for (const key of Object.keys(collectionServer)) {
    if (!Object.prototype.hasOwnProperty.call(nextCollectionServer, key))
      delete collectionServer[key]
  }
  Object.assign(collectionServer, nextCollectionServer)
}

watch(
  () => props.items,
  () => {
    draftRevision += 1
    saveError.value = null
    resetDrafts()
  },
  { immediate: true },
)

const visibleItems = computed(() =>
  props.items.filter((item) => isPluginSettingVisible(props.items, draftValues, item)),
)
const orderedCollectionItems = computed(() =>
  visibleItems.value.filter((item) => item.type === 'collection_list'),
)
const scalarItems = computed(() =>
  visibleItems.value.filter((item) => item.type !== 'collection_list'),
)

function onDraft(key: string, value: SettingScalar | null): void {
  if (saveError.value?.field === key) saveError.value = null
  draftValues[key] = value
}

function onCollectionDraft(key: string, value: number[]): void {
  if (saveError.value?.field === key && !equal(value, collectionDrafts[key])) saveError.value = null
  collectionDrafts[key] = [...value]
}

function settingWithDraft(setting: PluginSettingOut): PluginSettingOut {
  if (pendingUnsets.has(setting.key)) return { ...setting, value: setting.default }
  if (setting.secret) return setting
  const draft = draftValues[setting.key]
  if (draft !== undefined) return { ...setting, value: draft }
  return setting
}

async function onRestore(setting: PluginSettingOut): Promise<void> {
  const prefix = props.variant === 'admin' ? 'admin.settings' : 'app.settings.plugins'
  const ok = await confirmAction({
    title: t(`${prefix}.restoreTitle`, { key: setting.key }),
    description: t(`${prefix}.restoreBody`),
    confirmLabel: t('admin.action.restoreDefault'),
    destructive: true,
  })
  if (!ok) return
  if (saveError.value?.field === setting.key) saveError.value = null
  pendingUnsets.add(setting.key)
  if (setting.type === 'collection_list') {
    collectionDrafts[setting.key] = effectiveCollectionValue({ ...setting, value: setting.default })
  } else {
    const row = pluginSettingToRow({ ...setting, value: setting.default })
    draftValues[setting.key] =
      serverSettingValue({ ...setting, value: setting.default }) ??
      (typeof row.default === 'boolean' ||
      typeof row.default === 'string' ||
      typeof row.default === 'number'
        ? row.default
        : null)
  }
}

function collectChanges(): PluginSettingWriteIn[] {
  const changes: PluginSettingWriteIn[] = []
  for (const setting of props.items) {
    if (pendingUnsets.has(setting.key)) {
      changes.push({ key: setting.key, unset: true })
      continue
    }
    if (setting.type === 'collection_list') {
      const value = collectionDrafts[setting.key] ?? effectiveCollectionValue(setting)
      if (!equal(value, collectionServer[setting.key] ?? effectiveCollectionValue(setting))) {
        changes.push({ key: setting.key, value: [...value], unset: false })
      }
      continue
    }
    const value = Object.prototype.hasOwnProperty.call(draftValues, setting.key)
      ? draftValues[setting.key]
      : serverSettingValue(setting)
    if (value !== serverValues[setting.key]) {
      changes.push({ key: setting.key, value: value as PluginSettingValue, unset: false })
    }
  }
  return changes
}

function isDirty(): boolean {
  return collectChanges().length > 0
}

async function save(): Promise<boolean> {
  if (readOnly.value) return false
  const changes = collectChanges()
  if (changes.length === 0) return true
  saveError.value = null
  const revision = draftRevision
  const result = await props.saveChanges?.(changes)
  if (result !== true) {
    if (result && typeof result === 'object' && revision === draftRevision) {
      saveError.value = result
      await nextTick()
      if (revision === draftRevision) {
        errorSummary.value?.focus({ preventScroll: true })
        errorSummary.value?.scrollIntoView?.({ block: 'center' })
      }
    }
    return false
  }
  // 密文只返回脱敏占位，无法靠服务器值变化区分已保存的凭据和未保存草稿。
  for (const change of changes) {
    if (props.items.some((item) => item.key === change.key && item.secret)) {
      delete draftValues[change.key]
    }
  }
  pendingUnsets.clear()
  resetDrafts()
  return true
}

function discard(): void {
  draftRevision += 1
  saveError.value = null
  pendingUnsets.clear()
  for (const key of Object.keys(draftValues)) delete draftValues[key]
  for (const key of Object.keys(collectionDrafts)) delete collectionDrafts[key]
  resetDrafts()
}

defineExpose({ isDirty, save, discard })
</script>

<template>
  <p v-if="visibleItems.length === 0" class="text-content-muted text-sm">{{ emptyDescription }}</p>
  <div v-else class="flex flex-col gap-4">
    <OrderedCollectionSettingRow
      v-for="setting in orderedCollectionItems"
      :key="setting.key"
      :setting="setting"
      :draft-value="collectionDrafts[setting.key]"
      :saving="saving"
      :show-save="false"
      :restore-pending="pendingUnsets.has(setting.key)"
      @draft="(value) => onCollectionDraft(setting.key, value)"
      @restore="onRestore(setting)"
    />
    <template v-for="setting in scalarItems" :key="setting.key">
      <ProjectGrant
        v-if="variant === 'user' && setting.key === 'sdk_page_projects'"
        :label="setting.description"
        :disabled="saving"
        :value="String(draftValues[setting.key] ?? '')"
        @draft="onDraft(setting.key, $event)"
      />
      <p
        v-else-if="catalogPlugin === '' && setting.key === 'sdk_catalog_projects'"
        class="text-content-muted text-sm"
      >
        {{ t('app.taskBridge.inactive') }}
      </p>
      <CatalogGrant
        v-else-if="catalogPlugin && setting.key === 'sdk_catalog_projects'"
        :key="catalogPlugin"
        :plugin="catalogPlugin"
        :version="catalogVersion ?? 0"
        :disabled="saving"
        :projects="String(draftValues.sdk_catalog_projects ?? '')"
        :tags="String(draftValues.sdk_catalog_tags ?? '')"
        @draft="(kind, value) => onDraft('sdk_catalog_' + kind, value)"
      />
      <SettingRow
        v-else-if="catalogPlugin === undefined || setting.key !== 'sdk_catalog_tags'"
        :setting="pluginSettingToRow(settingWithDraft(setting))"
        :field-error="saveError?.field === setting.key ? saveError.message : undefined"
        :secret-draft="setting.secret ? String(draftValues[setting.key] ?? '') : undefined"
        :collection-kind="setting.collection_kind ?? null"
        :collection-writable-only="setting.collection_writable_only ?? false"
        :saving="saving"
        :show-save="false"
        :restore-pending="pendingUnsets.has(setting.key)"
        @restore="onRestore(setting)"
        @draft="(value) => onDraft(setting.key, value)"
      />
    </template>
    <p v-if="saveError?.field === 'sdk_page_projects'" role="alert" class="text-danger text-sm">
      {{ saveError.message }}
    </p>
    <p
      v-if="
        saveError &&
        (saveError.field?.startsWith('sdk_catalog_') ||
          !scalarItems.some((item) => item.key === saveError?.field))
      "
      ref="errorSummary"
      tabindex="-1"
      role="alert"
      class="text-danger text-sm [overflow-wrap:anywhere]"
    >
      {{ saveError.message }}
    </p>
    <div class="flex justify-end border-t pt-4">
      <Button type="button" :disabled="readOnly || saving || !isDirty()" @click="save">
        {{ saving ? t('common.saving') : t('common.action.save') }}
      </Button>
    </div>
  </div>
</template>
