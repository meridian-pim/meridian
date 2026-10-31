<script setup lang="ts" generic="T extends string | number">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Check, ChevronDown, Search } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

export interface MultiSelectOption<T extends string | number> {
  value: T
  label: string
  searchText?: string
}

const props = withDefaults(
  defineProps<{
    modelValue: T[]
    options: MultiSelectOption<T>[]
    label: string
    searchable?: boolean
    allLabel?: string
    searchPlaceholder?: string
    emptyLabel?: string
  }>(),
  { searchable: false, allLabel: '', searchPlaceholder: '', emptyLabel: '' },
)

const emit = defineEmits<{ 'update:modelValue': [value: T[]] }>()
const { t } = useI18n()
const open = ref(false)
const search = ref('')

const filtered = computed(() => {
  const needle = search.value.trim().toLocaleLowerCase()
  if (!needle) return props.options
  return props.options.filter((item) =>
    `${item.label} ${item.searchText ?? ''}`.toLocaleLowerCase().includes(needle),
  )
})

const triggerLabel = computed(() => {
  if (props.modelValue.length === 0) return props.allLabel || props.label
  if (props.modelValue.length === props.options.length && props.modelValue.length > 1) {
    return props.allLabel || props.label
  }
  if (props.modelValue.length === 1) {
    return props.options.find((item) => item.value === props.modelValue[0])?.label ?? props.label
  }
  return t('app.filters.selectedCount', { n: props.modelValue.length })
})

function selected(value: T): boolean {
  return props.modelValue.includes(value)
}

watch(open, (value) => {
  if (!value) search.value = ''
})

function toggle(value: T): void {
  const selectedValues = new Set(props.modelValue)
  if (selectedValues.has(value)) selectedValues.delete(value)
  else selectedValues.add(value)
  const next = [...selectedValues]
  emit('update:modelValue', next.length === props.options.length ? [] : next)
}

function clear(): void {
  emit('update:modelValue', [])
}
</script>

<template>
  <Popover v-model:open="open">
    <PopoverTrigger as-child>
      <Button type="button" size="sm" variant="outline" class="w-full min-w-0 justify-between">
        <span class="truncate">{{ triggerLabel }}</span>
        <ChevronDown class="ml-2 size-4 shrink-0 opacity-50" />
      </Button>
    </PopoverTrigger>
    <PopoverContent align="start" class="w-[min(20rem,calc(100vw-2rem))] p-2">
      <div v-if="searchable" class="relative mb-2">
        <Search class="text-content-muted absolute top-2.5 left-2 size-4" />
        <Input
          v-model="search"
          class="h-9 pl-8"
          :placeholder="searchPlaceholder || t('app.filters.searchOptions')"
        />
      </div>
      <button
        v-if="modelValue.length > 0"
        type="button"
        class="text-content-muted hover:bg-surface-subtle flex w-full items-center rounded-sm px-2 py-1.5 text-left text-sm"
        @click="clear"
      >
        {{ allLabel || t('common.action.clear') }}
      </button>
      <div class="max-h-56 overflow-y-auto overscroll-contain">
        <button
          v-for="option in filtered"
          :key="String(option.value)"
          type="button"
          role="checkbox"
          :aria-checked="selected(option.value)"
          class="hover:bg-surface-subtle flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          @click="toggle(option.value)"
        >
          <span class="flex size-4 shrink-0 items-center justify-center rounded-[3px] border">
            <Check v-if="selected(option.value)" class="size-3" />
          </span>
          <span class="min-w-0 flex-1 truncate">{{ option.label }}</span>
        </button>
        <p v-if="filtered.length === 0" class="text-content-muted px-2 py-4 text-center text-sm">
          {{ emptyLabel || t('common.empty.noResults') }}
        </p>
      </div>
    </PopoverContent>
  </Popover>
</template>
