<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { useRoute } from 'vue-router'

import SettingsPasswordForm from '@/components/settings/SettingsPasswordForm.vue'
import SettingsProfileForm from '@/components/settings/SettingsProfileForm.vue'
import OverviewPrefsForm from '@/components/settings/OverviewPrefsForm.vue'
import { useUiStore } from '@/stores/ui'
import type { Theme } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const route = useRoute()
const section = computed(() => String(route.meta.settingsSection ?? 'appearance'))

const themes: { value: Theme; labelKey: string }[] = [
  { value: 'auto', labelKey: 'app.settings.theme.auto' },
  { value: 'light', labelKey: 'app.settings.theme.light' },
  { value: 'dark', labelKey: 'app.settings.theme.dark' },
]

const sections = ['appearance', 'today', 'account', 'plugins'] as const

function sectionRoute(sectionName: (typeof sections)[number]): string {
  return sectionName === 'plugins' ? 'app-plugin-settings' : `app-settings-${sectionName}`
}
</script>

<template>
  <section class="mx-auto flex w-full max-w-2xl flex-col gap-8 px-6 py-8">
    <h1 class="text-content text-xl font-semibold">{{ t('app.settings.title') }}</h1>

    <nav class="border-border-subtle flex flex-wrap gap-2 border-b pb-3" aria-label="Settings">
      <RouterLink
        v-for="item in sections"
        :key="item"
        :to="{ name: sectionRoute(item) }"
        class="rounded-md px-3 py-1.5 text-sm"
        :class="section === item ? 'bg-brand text-brand-contrast' : 'text-content-muted'"
      >{{ t(`app.settings.section.${item}`) }}</RouterLink>
    </nav>

    <div v-if="section === 'appearance'">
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

    <OverviewPrefsForm v-if="section === 'today'" />

    <div v-if="section === 'appearance'">
      <h2 class="text-content text-base font-medium">{{ t('app.tags.title') }}</h2>
      <p class="text-content-muted mt-2 text-xs">{{ t('app.tags.settingsHint') }}</p>
      <div class="mt-3 flex flex-wrap gap-2">
        <RouterLink :to="{ name: 'app-tags' }">{{ t('app.tags.manage') }}</RouterLink>
        <RouterLink :to="{ name: 'app-calendars' }">{{ t('app.calendar.manage.link') }}</RouterLink>
      </div>
    </div>

    <div v-if="section === 'plugins'">
      <h2 class="text-content text-base font-medium">{{ t('app.settings.plugins.title') }}</h2>
      <p class="text-content-muted mt-2 text-xs">{{ t('app.settings.plugins.hint') }}</p>
      <div class="mt-3 flex flex-wrap gap-2">
        <RouterLink :to="{ name: 'app-plugin-settings' }">{{ t('app.settings.plugins.manage') }}</RouterLink>
      </div>
    </div>

    <SettingsProfileForm v-if="section === 'account'" />
    <SettingsPasswordForm v-if="section === 'account'" />
  </section>
</template>
