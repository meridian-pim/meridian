<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { Check, ChevronsUpDown } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Label } from '@/components/ui/label'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

const tzid = defineModel<string>({ default: 'UTC' })

const { t } = useI18n()
const open = ref(false)
const triggerId = useId()

interface ZoneGroup {
  region: string
  zones: string[]
}

function listTimeZones(): string[] {
  try {
    return Intl.supportedValuesOf('timeZone')
  } catch {
    return ['UTC', 'Asia/Shanghai', 'America/New_York', 'Europe/London']
  }
}

const groups = computed<ZoneGroup[]>(() => {
  const zones = listTimeZones()
  const map = new Map<string, string[]>()
  for (const zone of zones) {
    const slash = zone.indexOf('/')
    const region = slash === -1 ? t('form.timezone.label') : zone.slice(0, slash)
    const list = map.get(region) ?? []
    list.push(zone)
    map.set(region, list)
  }
  return [...map.entries()].map(([region, grouped]) => ({ region, zones: grouped }))
})

function onSelect(zone: string): void {
  tzid.value = zone
  open.value = false
}
</script>

<template>
  <div class="flex flex-col gap-1">
    <Label :for="triggerId">{{ t('form.timezone.label') }}</Label>
    <Popover v-model:open="open" modal>
      <PopoverTrigger as-child>
        <Button :id="triggerId" type="button" variant="outline" class="w-full justify-between font-normal">
          <span class="truncate">{{ tzid || t('form.timezone.placeholder') }}</span>
          <ChevronsUpDown class="size-4 opacity-50" />
        </Button>
      </PopoverTrigger>
      <PopoverContent class="w-80 p-0" align="start">
        <Command>
          <CommandInput :placeholder="t('form.timezone.search')" />
          <CommandList>
            <CommandEmpty>{{ t('form.timezone.empty') }}</CommandEmpty>
            <CommandGroup v-for="group in groups" :key="group.region" :heading="group.region">
              <CommandItem v-for="zone in group.zones" :key="zone" :value="zone" @select="onSelect(zone)">
                <span class="flex-1 truncate">{{ zone }}</span>
                <Check v-if="zone === tzid" class="size-4" />
              </CommandItem>
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  </div>
</template>
