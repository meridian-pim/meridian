<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Lock } from '@lucide/vue'

import type { AdminSettingOut, SettingScalar } from '@/api/admin'
import { draftFromSetting, isSettingOverridden, parseSettingDraft } from '@/components/admin/settings'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'

const props = defineProps<{
  setting: AdminSettingOut
  saving?: boolean
}>()

const emit = defineEmits<{
  save: [value: SettingScalar | null]
  restore: []
}>()

const { t } = useI18n()

const overridden = computed(() => isSettingOverridden(props.setting))
const draft = ref(draftFromSetting(props.setting))

watch(
  () => [props.setting.key, props.setting.value, props.setting.default, props.setting.overridden],
  () => {
    draft.value = draftFromSetting(props.setting)
  },
)

const isBool = computed(() => props.setting.type === 'bool' || props.setting.type === 'boolean')
const choices = computed(() => props.setting.allowed_values ?? null)

const boolValue = computed({
  get: () => draft.value === 'true',
  set: (value: boolean) => {
    draft.value = value ? 'true' : 'false'
  },
})

function onSave(): void {
  if (isBool.value) {
    emit('save', boolValue.value)
    return
  }
  emit('save', parseSettingDraft(props.setting, draft.value))
}

function displayDefault(): string {
  if (props.setting.secret) return t('admin.settings.secretPlaceholder')
  if (props.setting.default == null) return '—'
  return String(props.setting.default)
}
</script>

<template>
  <div class="border-border-subtle flex flex-col gap-3 border-b py-4 last:border-b-0">
    <div class="flex flex-wrap items-start gap-3">
      <div class="min-w-0 flex-1">
        <div class="flex flex-wrap items-center gap-2">
          <code class="text-xs">{{ setting.key }}</code>
          <Badge v-if="overridden" variant="secondary">{{ t('admin.settings.overridden') }}</Badge>
          <span
            v-if="setting.restart_required"
            class="text-warning inline-flex items-center gap-1 text-xs"
          >
            <Lock class="size-3" />
            {{ t('admin.settings.restartRequired') }}
          </span>
        </div>
        <p class="text-content-muted mt-1 text-xs">{{ setting.description }}</p>
        <p v-if="setting.notes" class="text-content-muted mt-1 text-xs">{{ setting.notes }}</p>
      </div>
      <div class="flex w-full flex-col gap-2 sm:w-80">
        <p class="text-content-muted text-xs">
          {{ t('admin.settings.default') }}:
          <span class="text-content font-mono">{{ displayDefault() }}</span>
        </p>
        <Switch
          v-if="isBool"
          :model-value="boolValue"
          :disabled="setting.secret"
          @update:model-value="boolValue = $event"
        />
        <Select
          v-else-if="choices"
          :model-value="draft"
          @update:model-value="draft = String($event ?? '')"
        >
          <SelectTrigger class="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="choice in choices" :key="choice" :value="choice">{{ choice }}</SelectItem>
          </SelectContent>
        </Select>
        <Input
          v-else
          v-model="draft"
          :type="setting.secret ? 'password' : 'text'"
          :placeholder="setting.secret ? t('admin.settings.secretPlaceholder') : ''"
          :min="setting.minimum ?? undefined"
          :max="setting.maximum ?? undefined"
        />
        <div class="flex gap-2">
          <Button type="button" size="sm" :disabled="saving" @click="onSave">
            {{ saving ? t('admin.common.saving') : t('common.action.save') }}
          </Button>
          <Button
            v-if="overridden"
            type="button"
            size="sm"
            variant="outline"
            :disabled="saving"
            @click="emit('restore')"
          >
            {{ t('admin.action.restoreDefault') }}
          </Button>
        </div>
      </div>
    </div>
  </div>
</template>
