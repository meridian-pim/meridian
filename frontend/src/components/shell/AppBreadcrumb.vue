<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'

import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from '@/components/ui/breadcrumb'

export interface ShellCrumb {
  label: string
  to?: { name: string }
}

const { t } = useI18n()
const route = useRoute()

const crumbs = computed<ShellCrumb[]>(() => {
  const items: ShellCrumb[] = []
  const isAdmin = route.path.startsWith('/admin')
  items.push({
    label: isAdmin ? t('admin.shell.brand') : t('common.brand'),
    to: { name: isAdmin ? 'admin-system' : 'app-overview' },
  })
  const titleKey = route.meta.titleKey
  if (titleKey) {
    items.push({ label: t(titleKey) })
  }
  return items
})
</script>

<template>
  <Breadcrumb class="min-w-0">
    <BreadcrumbList class="text-xs">
      <template v-for="(crumb, index) in crumbs" :key="`${crumb.label}-${index}`">
        <BreadcrumbSeparator v-if="index > 0" />
        <BreadcrumbItem>
          <BreadcrumbPage v-if="index === crumbs.length - 1">
            {{ crumb.label }}
          </BreadcrumbPage>
          <BreadcrumbLink v-else-if="crumb.to" as-child>
            <RouterLink :to="crumb.to">{{ crumb.label }}</RouterLink>
          </BreadcrumbLink>
          <span v-else>{{ crumb.label }}</span>
        </BreadcrumbItem>
      </template>
    </BreadcrumbList>
  </Breadcrumb>
</template>
