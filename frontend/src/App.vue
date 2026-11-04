<script setup lang="ts">
import { computed, onMounted, onUnmounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import DevWatermark from '@/components/common/DevWatermark.vue'
import { Toaster } from '@/components/ui/sonner'
import { resolveLocalePreference } from '@/i18n'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'

const { t, locale } = useI18n()
const auth = useAuthStore()
const ui = useUiStore()

watch(
  () => auth.user?.locale_preference ?? 'auto',
  (preference) => {
    const resolved = resolveLocalePreference(preference)
    locale.value = resolved
    document.documentElement.lang = resolved
  },
  { immediate: true },
)

onMounted(() => ui.startThemeSync())
onUnmounted(() => ui.stopThemeSync())

const toasterTheme = computed(() => {
  if (ui.theme === 'light' || ui.theme === 'dark') return ui.theme
  return 'system'
})
</script>

<template>
  <Toaster
    class="z-toast duration-base"
    :theme="toasterTheme"
    position="bottom-right"
    :duration="5000"
    :container-aria-label="t('common.toast.container')"
    :mobile-offset="{
      bottom:
        'calc(var(--mobile-tabbar-height) + var(--safe-bottom) + var(--fab-clearance) + 0.75rem)',
    }"
    :style="{ zIndex: 'var(--z-toast)' }"
    :toast-options="{
      classes: { toast: 'duration-base' },
      closeButtonAriaLabel: t('common.action.close'),
    }"
  />
  <ConfirmDialog />
  <DevWatermark />
  <RouterView />
</template>
