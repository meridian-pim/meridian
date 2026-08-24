<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Lock } from '@lucide/vue'

import type { ContactListItemOut } from '@/api/contacts'
import { contactPhotoPath } from '@/api/contacts'
import { isReadonlyCollection, type Collection } from '@/api/collections'
import { groupContacts, contactInitials, LETTER_INDEX } from '@/components/contacts/grouping'
import ItemContextMenu from '@/components/common/ItemContextMenu.vue'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useTagColors } from '@/composables/useTagColors'
import { tagBadgeStyle } from '@/lib/tags'

const props = defineProps<{
  items: ContactListItemOut[]
  selectedId: number | null
  collections: Collection[]
}>()

const emit = defineEmits<{
  select: [id: number]
  edit: [id: number]
  delete: [id: number]
  history: [id: number]
}>()

const { t } = useI18n()
const { colorFor } = useTagColors()
const groups = computed(() => groupContacts(props.items))
const presentLetters = computed(() => new Set(groups.value.map((group) => group.letter)))
const showCollection = computed(() => props.collections.length > 1)

function collectionFor(id: number): Collection | undefined {
  return props.collections.find((item) => item.id === id)
}

function isReadonly(item: ContactListItemOut): boolean {
  const collection = collectionFor(item.collection_id)
  return collection ? isReadonlyCollection(collection) : false
}

function scrollToLetter(letter: string): void {
  document.getElementById(`contact-letter-${letter}`)?.scrollIntoView({ block: 'start' })
}

function displayName(item: ContactListItemOut): string {
  return item.display_name || t('app.contacts.title')
}

function secondaryLabel(item: ContactListItemOut): string | null {
  const name = displayName(item)
  const nameFold = name.toLowerCase()

  const nickname = item.nickname?.trim()
  if (nickname && nickname.toLowerCase() !== nameFold) return nickname

  const organization = item.organization?.split(';')[0]?.trim()
  if (organization && organization.toLowerCase() !== nameFold) return organization

  const email = item.email?.trim()
  if (email) {
    const local = email.split('@')[0]?.trim()
    if (local && local.toLowerCase() !== nameFold) return local
  }

  return null
}

function notesFirstLine(notes: string | null | undefined): string | null {
  if (!notes) return null
  for (const line of notes.split(/\r?\n/)) {
    const trimmed = line.trim()
    if (trimmed) return trimmed
  }
  return null
}

function orgJobLine(item: ContactListItemOut): string | null {
  const parts = [item.job_title, item.organization?.split(';')[0]?.trim()].filter(Boolean)
  return parts.length ? parts.join(' · ') : null
}

function rowNotesPreview(item: ContactListItemOut): string | null {
  return notesFirstLine(item.notes)
}

function rowRightLabel(item: ContactListItemOut): string | null {
  const notes = rowNotesPreview(item)
  if (notes) return notes
  if (showCollection.value) return collectionFor(item.collection_id)?.name ?? null
  return null
}
</script>

<template>
  <div class="relative flex min-h-0 flex-1">
    <div class="min-h-0 min-w-0 flex-1 overflow-y-auto">
      <div v-for="group in groups" :key="group.letter">
        <h3
          :id="`contact-letter-${group.letter}`"
          class="bg-surface-sunken text-content-muted sticky top-0 z-sticky px-4 py-1 text-xs font-medium"
        >
          {{ group.letter }}
        </h3>
        <ul :aria-labelledby="`contact-letter-${group.letter}`">
          <li v-for="item in group.items" :key="item.id">
            <ItemContextMenu
              :can-edit="!isReadonly(item)"
              :can-delete="!isReadonly(item)"
              has-history
              @details="emit('select', item.id)"
              @edit="emit('edit', item.id)"
              @delete="emit('delete', item.id)"
              @history="emit('history', item.id)"
            >
              <Tooltip>
                <TooltipTrigger as-child>
                  <button
                    :id="`contact-row-${item.id}`"
                    type="button"
                    class="hover:bg-surface-sunken flex h-10 w-full items-center gap-3 px-4 text-left text-sm"
                    :class="
                      item.id === selectedId && 'bg-surface-sunken text-brand ring-2 ring-inset ring-brand'
                    "
                    :aria-current="item.id === selectedId ? 'true' : undefined"
                    @click="emit('select', item.id)"
                  >
                    <Avatar class="size-6">
                      <AvatarImage
                        v-if="item.has_photo"
                        :src="contactPhotoPath(item.id, item.photo_hash ?? undefined)"
                        :alt="displayName(item)"
                      />
                      <AvatarFallback class="text-xs">{{
                        contactInitials(item.display_name)
                      }}</AvatarFallback>
                    </Avatar>
                    <span class="min-w-0 flex-1 truncate">
                      {{ displayName(item) }}<span
                        v-if="secondaryLabel(item)"
                        class="text-content-muted"
                      >
                        ({{ secondaryLabel(item) }})</span
                      >
                    </span>
                    <span
                      v-if="rowRightLabel(item)"
                      class="text-content-muted max-w-[40%] shrink-0 truncate text-xs"
                    >
                      {{ rowRightLabel(item) }}
                    </span>
                    <Lock v-if="isReadonly(item)" class="text-readonly size-3 shrink-0" />
                  </button>
                </TooltipTrigger>
                <TooltipContent class="max-w-xs">
                  <div class="flex flex-col gap-0.5 text-left">
                    <p class="line-clamp-2 font-medium">
                      {{ displayName(item) }}<span
                        v-if="secondaryLabel(item)"
                        class="text-content-muted font-normal"
                      >
                        ({{ secondaryLabel(item) }})</span
                      >
                    </p>
                    <p v-if="orgJobLine(item)" class="line-clamp-2">{{ orgJobLine(item) }}</p>
                    <p v-if="item.phone">{{ item.phone }}</p>
                    <p v-if="item.email">{{ item.email }}</p>
                    <p v-if="notesFirstLine(item.notes)" class="line-clamp-2">
                      {{ notesFirstLine(item.notes) }}
                    </p>
                    <div v-if="item.tags?.length" class="flex flex-wrap gap-1 pt-0.5">
                      <Badge
                        v-for="name in item.tags"
                        :key="name"
                        variant="secondary"
                        :style="tagBadgeStyle(colorFor(name))"
                      >
                        #{{ name }}
                      </Badge>
                    </div>
                  </div>
                </TooltipContent>
              </Tooltip>
            </ItemContextMenu>
          </li>
        </ul>
      </div>
    </div>
    <nav
      class="text-content-muted flex w-4 min-h-0 max-h-full shrink-0 flex-col items-center gap-0 overflow-y-auto py-2 text-xs"
      :aria-label="t('app.contacts.letterIndex')"
    >
      <span class="sr-only">{{ t('app.contacts.letterIndexLoaded') }}</span>
      <button
        v-for="letter in LETTER_INDEX"
        :key="letter"
        type="button"
        class="leading-tight"
        :class="!presentLetters.has(letter) && 'text-content-muted/40'"
        :disabled="!presentLetters.has(letter)"
        @click="scrollToLetter(letter)"
      >
        {{ letter }}
      </button>
    </nav>
  </div>
</template>
