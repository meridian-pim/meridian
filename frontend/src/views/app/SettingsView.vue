<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import SettingsPasswordForm from '@/components/settings/SettingsPasswordForm.vue'
import SettingsProfileForm from '@/components/settings/SettingsProfileForm.vue'
import { useUiStore } from '@/stores/ui'
import type { Theme } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()

const themes: { value: Theme; labelKey: string }[] = [
  { value: 'auto', labelKey: 'app.settings.theme.auto' },
  { value: 'light', labelKey: 'app.settings.theme.light' },
  { value: 'dark', labelKey: 'app.settings.theme.dark' },
]
</script>

<template>
  <section class="mx-auto flex w-full max-w-2xl flex-col gap-8 px-6 py-8">
    <h1 class="text-content text-xl font-semibold">{{ t('app.settings.title') }}</h1>

    <div>
      <h2 class="text-content text-base font-medium">{{ t('app.settings.appearance') }}</h2>
      <div class="mt-3 flex gap-2">
        <button
          v-for="item in themes"
          :key="item.value"
          type="button"
          class="border-border-subtle rounded-md border px-3 py-1.5 text-sm transition-colors"
          :class="
            ui.theme === item.value
              ? 'bg-brand text-brand-contrast border-transparent'
              : 'text-content-muted hover:text-content'
          "
          @click="ui.setTheme(item.value)"
        >
          {{ t(item.labelKey) }}
        </button>
      </div>
      <p class="text-content-muted mt-2 text-xs">{{ t('app.settings.appearanceHint') }}</p>
    </div>

    <SettingsProfileForm />
    <SettingsPasswordForm />
  </section>
</template>
