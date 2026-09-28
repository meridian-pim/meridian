<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { fetchAddressbooks, fetchCalendars } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { Checkbox } from '@/components/ui/checkbox'
import { useAddressbookFilterStore } from '@/stores/addressbookFilter'
import { useCalendarFilterStore } from '@/stores/calendarFilter'

const props = defineProps<{
  kind: 'calendar' | 'addressbook'
}>()

const { t } = useI18n()
const calendarFilter = useCalendarFilterStore()
const addressbookFilter = useAddressbookFilterStore()

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
  enabled: computed(() => props.kind === 'calendar'),
})

const addressbooksQuery = useQuery({
  queryKey: queryKeys.collections.addressbook,
  queryFn: ({ signal }) => fetchAddressbooks(signal),
  enabled: computed(() => props.kind === 'addressbook'),
})

const ids = computed(() => {
  const items =
    props.kind === 'calendar'
      ? (calendarsQuery.data.value?.items ?? [])
      : (addressbooksQuery.data.value?.items ?? [])
  return items.map((item) => item.id)
})

const filter = computed(() => (props.kind === 'calendar' ? calendarFilter : addressbookFilter))

const model = computed(() => filter.value.visibilityState(ids.value))

const ariaLabel = computed(() =>
  props.kind === 'calendar'
    ? t('app.shell.selectAllCalendars')
    : t('app.shell.selectAllAddressbooks'),
)

function onChange(value: boolean | 'indeterminate'): void {
  if (value === 'indeterminate') return
  filter.value.setAllVisible(ids.value, value === true)
}
</script>

<template>
  <Checkbox
    data-testid="collections-select-all"
    :model-value="model"
    :aria-label="ariaLabel"
    class="shrink-0"
    @update:model-value="onChange"
    @click.stop
  />
</template>
