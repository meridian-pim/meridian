<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'

import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarSeparator,
  useSidebar,
} from '@/components/ui/sidebar'
import type { ShellNavItem } from '@/components/shell/nav'
import { useHotkeys } from '@/composables/useHotkeys'

const props = withDefaults(
  defineProps<{
    variant: 'app' | 'admin'
    primary: readonly ShellNavItem[]
    footer: readonly ShellNavItem[]
    collectionsLabelKey?: string
  }>(),
  { collectionsLabelKey: 'app.shell.calendars' },
)

const { t } = useI18n()
const route = useRoute()
const { toggleSidebar } = useSidebar()

useHotkeys({ sidebar: () => toggleSidebar() }, { asDefault: true })

const isActive = (name: string) => route.name === name

const headerLabel = computed(() =>
  props.variant === 'admin' ? t('admin.shell.brand') : t('common.brand'),
)
</script>

<template>
  <Sidebar collapsible="icon" class="top-(--shell-offset) bottom-0 h-auto">
    <SidebarHeader class="md:hidden">
      <p class="text-content px-2 text-sm font-medium">{{ headerLabel }}</p>
    </SidebarHeader>

    <SidebarContent>
      <SidebarGroup>
        <SidebarGroupContent>
          <SidebarMenu>
            <SidebarMenuItem v-for="item in primary" :key="item.name">
              <SidebarMenuButton
                as-child
                :is-active="isActive(item.name)"
                :tooltip="t(item.titleKey)"
              >
                <RouterLink :to="{ name: item.name }">
                  <component :is="item.icon" class="size-4" />
                  <span>{{ t(item.titleKey) }}</span>
                </RouterLink>
              </SidebarMenuButton>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarGroupContent>
      </SidebarGroup>

      <SidebarGroup v-if="$slots.collections">
        <SidebarSeparator />
        <SidebarGroupLabel class="flex items-center justify-between gap-2 pr-2">
          <span class="truncate">{{ t(collectionsLabelKey) }}</span>
          <slot name="collections-select-all" />
        </SidebarGroupLabel>
        <SidebarGroupContent>
          <slot name="collections" />
        </SidebarGroupContent>
      </SidebarGroup>
    </SidebarContent>

    <SidebarFooter>
      <SidebarSeparator />
      <SidebarMenu>
        <SidebarMenuItem v-for="item in footer" :key="item.name">
          <SidebarMenuButton as-child :is-active="isActive(item.name)" :tooltip="t(item.titleKey)">
            <RouterLink :to="{ name: item.name }">
              <component :is="item.icon" class="size-4" />
              <span>{{ t(item.titleKey) }}</span>
            </RouterLink>
          </SidebarMenuButton>
        </SidebarMenuItem>
      </SidebarMenu>
    </SidebarFooter>
  </Sidebar>
</template>
