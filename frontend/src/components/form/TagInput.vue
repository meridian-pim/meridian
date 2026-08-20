<script setup lang="ts">
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { X } from '@lucide/vue'

import { fetchTags } from '@/api/tags'
import { queryKeys } from '@/api/queryKeys'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Command, CommandEmpty, CommandGroup, CommandItem, CommandList } from '@/components/ui/command'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { extractHashtags, normalizeTagName } from '@/lib/tags'

const tags = defineModel<string[]>({ default: () => [] })

const { t } = useI18n()
const draft = ref('')
const open = ref(false)

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const suggestions = computed(() => {
  const q = normalizeTagName(draft.value.replace(/^#/, ''))
  const items = tagsQuery.data.value?.items ?? []
  const taken = new Set(tags.value.map(normalizeTagName))
  return items.filter((tag) => {
    if (taken.has(tag.name)) return false
    if (!q) return true
    return tag.name.includes(q) || tag.display_name.toLowerCase().includes(q)
  })
})

function addTag(raw: string): void {
  const name = raw.replace(/^#/, '').trim()
  const normalized = normalizeTagName(name)
  if (!normalized) return
  if (tags.value.some((item) => normalizeTagName(item) === normalized)) return
  tags.value = [...tags.value, name]
  draft.value = ''
}

function removeTag(raw: string): void {
  const normalized = normalizeTagName(raw)
  tags.value = tags.value.filter((item) => normalizeTagName(item) !== normalized)
}

function onEnter(event: KeyboardEvent): void {
  const { text, tags: trailing } = extractHashtags(draft.value)
  if (trailing.length > 0) {
    event.preventDefault()
    for (const tag of trailing) addTag(tag)
    draft.value = text
    return
  }
  if (draft.value.trim()) {
    event.preventDefault()
    addTag(draft.value)
  }
}

function onBackspace(): void {
  if (draft.value.length > 0) return
  const last = tags.value[tags.value.length - 1]
  if (last) removeTag(last)
}
</script>

<template>
  <div class="flex flex-col gap-2">
    <Label>{{ t('form.tags.label') }}</Label>
    <div class="flex flex-wrap items-center gap-1">
      <Badge v-for="tag in tags" :key="normalizeTagName(tag)" variant="secondary" class="gap-1">
        {{ tag.startsWith('#') ? tag : `#${tag}` }}
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          :aria-label="t('form.tags.remove', { name: tag })"
          @click="removeTag(tag)"
        >
          <X class="size-3" />
        </Button>
      </Badge>
      <Popover v-model:open="open">
        <PopoverTrigger as-child>
          <Input
            v-model="draft"
            class="h-8 min-w-32 flex-1"
            :placeholder="t('form.tags.placeholder')"
            :aria-label="t('form.tags.label')"
            @focus="open = true"
            @keydown.enter="onEnter"
            @keydown.backspace="onBackspace"
          />
        </PopoverTrigger>
        <PopoverContent class="w-64 p-0" align="start">
          <Command>
            <CommandList>
              <CommandEmpty>{{ t('form.tags.empty') }}</CommandEmpty>
              <CommandGroup>
                <CommandItem
                  v-for="item in suggestions"
                  :key="item.name"
                  :value="item.name"
                  @select="addTag(item.display_name)"
                >
                  #{{ item.display_name }}
                </CommandItem>
                <CommandItem
                  v-if="draft.replace(/^#/, '').trim()"
                  :value="draft"
                  @select="addTag(draft)"
                >
                  {{ t('form.tags.add', { name: draft.replace(/^#/, '').trim() }) }}
                </CommandItem>
              </CommandGroup>
            </CommandList>
          </Command>
        </PopoverContent>
      </Popover>
    </div>
  </div>
</template>
