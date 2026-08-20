<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Lock } from '@lucide/vue'

import type { ContactListItemOut } from '@/api/contacts'
import { contactPhotoPath } from '@/api/contacts'
import { isReadonlyCollection, type Collection } from '@/api/collections'
import { groupContacts, contactInitials } from '@/components/contacts/grouping'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'

const props = defineProps<{
  items: ContactListItemOut[]
  selectedId: number | null
  collections: Collection[]
}>()

const emit = defineEmits<{
  select: [id: number]
}>()

const { t } = useI18n()
const groups = computed(() => groupContacts(props.items))
const letters = computed(() => groups.value.map((group) => group.letter))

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
            <button
              type="button"
              class="hover:bg-surface-sunken flex h-10 w-full items-center gap-3 px-4 text-left text-sm"
              :class="item.id === selectedId && 'bg-surface-sunken text-brand'"
              @click="emit('select', item.id)"
            >
              <Avatar class="size-6">
                <AvatarImage
                  v-if="item.has_photo"
                  :src="contactPhotoPath(item.id)"
                  :alt="displayName(item)"
                />
                <AvatarFallback class="text-xs">{{ contactInitials(item.display_name) }}</AvatarFallback>
              </Avatar>
              <span class="min-w-0 flex-1 truncate">{{ displayName(item) }}</span>
              <Lock v-if="isReadonly(item)" class="text-readonly size-3 shrink-0" />
            </button>
          </li>
        </ul>
      </div>
    </div>
    <nav
      v-if="letters.length > 1"
      class="text-content-muted flex w-4 shrink-0 flex-col items-center justify-center gap-0 py-2 text-xs"
      :aria-label="t('app.contacts.letterIndex')"
    >
      <button
        v-for="letter in letters"
        :key="letter"
        type="button"
        class="leading-tight"
        @click="scrollToLetter(letter)"
      >
        {{ letter }}
      </button>
    </nav>
  </div>
</template>
