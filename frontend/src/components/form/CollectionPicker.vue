<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { Check, ChevronsUpDown, Lock } from '@lucide/vue'

import { fetchAddressbooks, fetchCalendars, isReadonlyCollection } from '@/api/collections'
import type { Collection } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '@/components/ui/command'
import { Label } from '@/components/ui/label'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

const selectedId = defineModel<number | null>({ default: null })

const props = withDefaults(
  defineProps<{
    kind: 'calendar' | 'addressbook'
    mode?: 'write' | 'filter'
    collections?: Collection[]
    invalid?: boolean
    describedBy?: string
    component?: string
    /** 仅日历创建：允许选只读日历作为 overlay-add 目标。通讯录 mode=write 仍跳过只读。 */
    allowReadonlyCalendars?: boolean
    /** 为 true 时列表完全隐藏非可写集合（用于插件设置「只选可写集合」）。 */
    hideNonWritable?: boolean
    disabled?: boolean
    hideLabel?: boolean
  }>(),
  {
    mode: 'write',
    allowReadonlyCalendars: false,
    hideNonWritable: false,
    disabled: false,
    hideLabel: false,
  },
)

const { t } = useI18n()
const open = ref(false)
const triggerId = useId()

const queryKey = computed(() =>
  props.kind === 'calendar' ? queryKeys.collections.calendar : queryKeys.collections.addressbook,
)

const query = useQuery({
  queryKey,
  queryFn: ({ signal }) =>
    props.kind === 'calendar' ? fetchCalendars(signal) : fetchAddressbooks(signal),
  enabled: computed(() => !props.collections),
})

function supportsComponent(collection: Collection): boolean {
  if (!props.component) return true
  if (collection.supported_components.length === 0) return true
  return collection.supported_components.includes(props.component)
}

const items = computed(() => {
  let all = props.collections ?? query.data.value?.items ?? []
  if (props.hideNonWritable) {
    all = all.filter((item) => !isReadonlyCollection(item))
  }
  if (!props.component) return all
  return all.filter((item) => item.id === selectedId.value || supportsComponent(item))
})

const selected = computed(() => items.value.find((item) => item.id === selectedId.value) ?? null)

const showReadonlyHint = computed(
  () =>
    items.value.some(isReadonlyCollection) ||
    (selected.value != null && isReadonlyCollection(selected.value)),
)

const fieldLabel = computed(() =>
  props.kind === 'calendar' ? t('form.collection.label') : t('form.collection.addressbookLabel'),
)

const hintText = computed(() => {
  if (props.allowReadonlyCalendars && props.kind === 'calendar') {
    return t('app.calendar.overlayCreateHint')
  }
  return t('form.collection.readonlyHint')
})

function canSelect(collection: Collection): boolean {
  if (props.disabled) return false
  if (props.mode === 'filter') return true
  if (isReadonlyCollection(collection)) {
    if (props.allowReadonlyCalendars && props.kind === 'calendar')
      return supportsComponent(collection)
    return false
  }
  return supportsComponent(collection)
}

function onSelect(collection: Collection): void {
  if (!canSelect(collection)) return
  selectedId.value = collection.id
  open.value = false
}
</script>

<template>
  <div class="flex flex-col gap-1">
    <Label v-if="!hideLabel" :for="triggerId">{{ fieldLabel }}</Label>
    <Popover v-model:open="open" modal>
      <PopoverTrigger as-child>
        <Button
          :id="triggerId"
          type="button"
          variant="outline"
          :disabled="disabled"
          class="h-auto min-h-9 w-full min-w-0 justify-between py-2 font-normal"
          :aria-invalid="invalid ? true : undefined"
          :aria-describedby="describedBy"
        >
          <span class="flex min-w-0 items-center gap-2">
            <span
              v-if="selected"
              class="size-2 shrink-0 rounded-full"
              :class="selected && isReadonlyCollection(selected) && 'readonly-stripe'"
              :style="selected?.color ? { backgroundColor: selected.color } : undefined"
            />
            <span class="min-w-0 text-left wrap-anywhere whitespace-normal">{{
              selected?.name ?? t('form.collection.placeholder')
            }}</span>
            <Lock v-if="selected && isReadonlyCollection(selected)" class="text-readonly size-3" />
          </span>
          <ChevronsUpDown class="size-4 opacity-50" />
        </Button>
      </PopoverTrigger>
      <PopoverContent class="w-[min(21rem,calc(100vw-1.5rem))] p-0" align="start">
        <Command>
          <CommandInput :placeholder="t('form.collection.search')" />
          <CommandList>
            <CommandEmpty>{{ t('form.collection.empty') }}</CommandEmpty>
            <CommandGroup>
              <CommandItem
                v-for="item in items"
                :key="item.id"
                :value="`${item.name} ${item.slug}`"
                :disabled="!canSelect(item)"
                @select="onSelect(item)"
              >
                <span
                  class="size-2 shrink-0 rounded-full"
                  :class="isReadonlyCollection(item) && 'readonly-stripe'"
                  :style="item.color ? { backgroundColor: item.color } : undefined"
                />
                <span class="min-w-0 flex-1 wrap-anywhere whitespace-normal">{{ item.name }}</span>
                <Lock v-if="isReadonlyCollection(item)" class="text-readonly size-3" />
                <Check v-if="item.id === selectedId" class="size-4" />
                <span v-if="isReadonlyCollection(item)" class="sr-only">{{
                  t('form.collection.readonly')
                }}</span>
              </CommandItem>
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
    <p v-if="showReadonlyHint" class="text-content-muted text-xs">{{ hintText }}</p>
  </div>
</template>
