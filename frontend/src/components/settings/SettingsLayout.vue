<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { RouterLink, useRouter } from 'vue-router'

const props = defineProps<{ section: string }>()
const { t } = useI18n()
const router = useRouter()

const groups = [
  { title: 'identity', items: ['account', 'security', 'data'] },
  { title: 'calendar', items: ['external-sync', 'sync', 'highlights', 'reminders'] },
  { title: 'display', items: ['appearance', 'today'] },
  { title: 'extensions', items: ['plugins'] },
] as const

function sectionRoute(item: string): string {
  return item === 'plugins' ? 'app-plugin-settings' : `app-settings-${item}`
}

function sectionTitle(item: string): string {
  return t(item === 'sync' ? 'app.settings.section.sync.title' : `app.settings.section.${item}`)
}

function navigate(event: Event): void {
  const select = event.target as HTMLSelectElement
  const destination = select.value
  // 导航可能被未保存表单拦截，选项始终以实际路由为准。
  select.value = sectionRoute(props.section)
  void router.push({ name: destination })
}
</script>

<template>
  <section class="mx-auto w-full max-w-6xl px-4 py-5 sm:px-6 sm:py-8">
    <h1 class="text-content text-xl font-semibold">{{ t('app.settings.title') }}</h1>
    <div class="mt-5 grid min-w-0 gap-6 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-10">
      <nav :aria-label="t('app.settings.title')">
        <select
          :aria-label="t('app.settings.title')"
          :value="sectionRoute(section)"
          class="bg-surface border-border-subtle text-content h-11 w-full rounded-md border px-3 text-sm lg:hidden"
          @change="navigate"
        >
          <optgroup
            v-for="group in groups"
            :key="group.title"
            :label="t(`app.settings.group.${group.title}`)"
          >
            <option v-for="item in group.items" :key="item" :value="sectionRoute(item)">
              {{ sectionTitle(item) }}
            </option>
          </optgroup>
        </select>
        <div class="hidden flex-col gap-6 lg:flex">
          <div v-for="group in groups" :key="group.title" class="flex flex-col gap-1.5">
            <h2 class="text-content-muted mb-0.5 text-xs font-medium">
              {{ t(`app.settings.group.${group.title}`) }}
            </h2>
            <RouterLink
              v-for="item in group.items"
              :key="item"
              :to="{ name: sectionRoute(item) }"
              class="focus-visible:ring-ring ml-3 flex min-h-11 items-center rounded-md border px-3 py-2 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:outline-none"
              :class="
                section === item
                  ? 'border-brand bg-brand text-brand-contrast'
                  : 'border-border-subtle text-content hover:border-brand hover:bg-surface-sunken'
              "
            >
              {{ sectionTitle(item) }}
            </RouterLink>
          </div>
        </div>
      </nav>
      <div
        class="flex min-w-0 flex-col gap-8"
        :class="!['data', 'external-sync'].includes(section) && 'max-w-2xl'"
      >
        <slot />
      </div>
    </div>
  </section>
</template>
