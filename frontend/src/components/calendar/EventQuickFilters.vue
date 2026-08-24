<script setup lang="ts">
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { ChevronDown, ListFilter } from '@lucide/vue'

import { fetchCalendars } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { fetchTags } from '@/api/tags'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet'

const calendarIds = defineModel<number[]>('calendarIds', { default: () => [] })
const tags = defineModel<string[]>('tags', { default: () => [] })

const { t } = useI18n()
const filtersExpanded = ref(false)
const filtersOpen = ref(false)

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})
const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const calendars = computed(() => calendarsQuery.data.value?.items ?? [])
const tagItems = computed(() => tagsQuery.data.value?.items ?? [])

function toggleCalendar(id: number, checked: boolean): void {
  const next = new Set(calendarIds.value)
  if (checked) next.add(id)
  else next.delete(id)
  calendarIds.value = [...next].sort((a, b) => a - b)
}

function toggleTag(name: string, checked: boolean): void {
  const next = new Set(tags.value)
  if (checked) next.add(name)
  else next.delete(name)
  tags.value = [...next].sort((a, b) => a.localeCompare(b))
}

function clearCalendars(): void {
  calendarIds.value = []
}

function clearTags(): void {
  tags.value = []
}

function clearFilters(): void {
  calendarIds.value = []
  tags.value = []
}

const hasFilters = computed(
  () => calendarIds.value.length > 0 || tags.value.length > 0,
)

const calendarLabel = computed(() => {
  const selected = calendarIds.value
  if (selected.length === 0) return t('app.calendar.filter.calendarAll')
  if (selected.length === 1) {
    return calendars.value.find((item) => item.id === selected[0])?.name ?? t('app.calendar.filter.calendar')
  }
  return t('app.calendar.filter.calendarCount', { n: selected.length })
})

const tagLabel = computed(() => {
  const selected = tags.value
  if (selected.length === 0) return t('app.calendar.filter.tagAll')
  if (selected.length === 1) return `#${selected[0]}`
  return t('app.calendar.filter.tagCount', { n: selected.length })
})
</script>

<template>
  <div class="flex w-full min-w-0 flex-col gap-2">
    <div class="flex min-w-0 items-center gap-2">
      <slot />
      <Button
        type="button"
        size="icon-sm"
        variant="outline"
        class="relative hidden shrink-0 md:inline-flex"
        :aria-expanded="filtersExpanded"
        :aria-label="t('app.calendar.filter.button')"
        @click="filtersExpanded = !filtersExpanded"
      >
        <ListFilter class="size-4" />
        <span
          v-if="hasFilters"
          class="bg-danger absolute -top-0.5 -right-0.5 size-1.5 rounded-full"
        />
      </Button>
      <Sheet v-model:open="filtersOpen">
        <SheetTrigger as-child>
          <Button type="button" size="sm" variant="outline" class="relative shrink-0 md:hidden">
            {{ t('app.calendar.filter.button') }}
            <span
              v-if="hasFilters"
              class="bg-danger absolute -top-0.5 -right-0.5 size-1.5 rounded-full"
            />
          </Button>
        </SheetTrigger>
        <SheetContent class="z-overlay flex flex-col gap-3">
          <SheetHeader>
            <SheetTitle>{{ t('app.calendar.filter.button') }}</SheetTitle>
          </SheetHeader>
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button type="button" size="sm" variant="outline" class="w-full justify-between">
                <span class="truncate">{{ calendarLabel }}</span>
                <ChevronDown class="size-4 opacity-50" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem @select="clearCalendars">
                {{ t('app.calendar.filter.calendarAll') }}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuCheckboxItem
                v-for="item in calendars"
                :key="item.id"
                :model-value="calendarIds.includes(item.id)"
                @update:model-value="toggleCalendar(item.id, $event)"
              >
                {{ item.name }}
              </DropdownMenuCheckboxItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button type="button" size="sm" variant="outline" class="w-full justify-between">
                <span class="truncate">{{ tagLabel }}</span>
                <ChevronDown class="size-4 opacity-50" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem @select="clearTags">
                {{ t('app.calendar.filter.tagAll') }}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuCheckboxItem
                v-for="item in tagItems"
                :key="item.name"
                :model-value="tags.includes(item.name)"
                @update:model-value="toggleTag(item.name, $event)"
              >
                #{{ item.display_name }}
              </DropdownMenuCheckboxItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <Button v-if="hasFilters" type="button" size="sm" variant="ghost" @click="clearFilters">
            {{ t('app.calendar.filter.clear') }}
          </Button>
        </SheetContent>
      </Sheet>
    </div>
    <div v-if="filtersExpanded" class="hidden items-center gap-2 md:flex">
      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button type="button" size="sm" variant="outline" class="h-8 max-w-40">
            <span class="truncate">{{ calendarLabel }}</span>
            <ChevronDown class="size-4 opacity-50" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem @select="clearCalendars">
            {{ t('app.calendar.filter.calendarAll') }}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuCheckboxItem
            v-for="item in calendars"
            :key="item.id"
            :model-value="calendarIds.includes(item.id)"
            @update:model-value="toggleCalendar(item.id, $event)"
          >
            {{ item.name }}
          </DropdownMenuCheckboxItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button type="button" size="sm" variant="outline" class="h-8 max-w-40">
            <span class="truncate">{{ tagLabel }}</span>
            <ChevronDown class="size-4 opacity-50" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem @select="clearTags">
            {{ t('app.calendar.filter.tagAll') }}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuCheckboxItem
            v-for="item in tagItems"
            :key="item.name"
            :model-value="tags.includes(item.name)"
            @update:model-value="toggleTag(item.name, $event)"
          >
            #{{ item.display_name }}
          </DropdownMenuCheckboxItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <Button v-if="hasFilters" type="button" size="sm" variant="ghost" @click="clearFilters">
        {{ t('app.calendar.filter.clear') }}
      </Button>
    </div>
  </div>
</template>
