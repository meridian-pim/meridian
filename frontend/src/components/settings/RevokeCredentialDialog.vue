<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { TriangleAlert } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'

const props = defineProps<{ kind: string; name: string; number: string }>()
const emit = defineEmits<{ cancel: []; revoke: [] }>()
const { t } = useI18n()
const second = ref(false)
const composing = ref(false)
const input = ref('')
const field = ref<InstanceType<typeof Input>>()
const suffix = computed(() => props.number.slice(-4))
const valid = computed(
  () =>
    !composing.value &&
    /^[0-9]{4}$/.test(suffix.value) &&
    input.value.trim().replace(/[０-９]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xfee0)) ===
      suffix.value,
)
function proceed() {
  if (second.value) return
  second.value = true
  void nextTick(() => field.value?.$el.focus())
}
function guard(e: KeyboardEvent) {
  if (e.key !== 'Enter' && e.key !== ' ') return
  if (e.isComposing || composing.value || e.keyCode === 229) {
    e.stopPropagation()
    return
  }
  if (e.repeat || (e.key === 'Enter' && e.target instanceof HTMLInputElement)) {
    e.preventDefault()
    e.stopPropagation()
  }
}
</script>
<template>
  <Dialog
    :open="true"
    @update:open="
      (v) => {
        if (!v) emit('cancel')
      }
    "
  >
    <DialogContent class="sm:max-w-md" @keydown.capture="guard">
      <DialogHeader>
        <DialogTitle class="text-destructive flex gap-2 items-center">
          <TriangleAlert class="size-5 shrink-0" aria-hidden="true" />
          {{
            t(
              second
                ? 'app.settings.credentials.finalRevoke'
                : 'app.settings.credentials.warnRevoke',
            )
          }}
        </DialogTitle>
        <DialogDescription class="text-foreground font-medium">
          {{ t('app.settings.credentials.revokeDescription', { kind }) }}
        </DialogDescription>
      </DialogHeader>
      <div
        class="border-destructive/60 bg-destructive/10 space-y-1 rounded-md border p-3 [overflow-wrap:anywhere]"
      >
        <p>
          {{ kind }} · <bdi>{{ name }}</bdi>
        </p>
        <p>
          {{ t('app.settings.credentials.number') }} ·
          <span dir="ltr" class="font-mono"
            >{{ number.slice(0, -4)
            }}<strong class="bg-destructive text-white rounded px-1 text-lg">{{
              suffix
            }}</strong></span
          >
        </p>
      </div>
      <label v-if="second" class="flex flex-col gap-2 text-sm font-medium">
        <span>{{ t('app.settings.credentials.typeSuffix', { suffix }) }}</span>
        <Input
          ref="field"
          v-model="input"
          inputmode="numeric"
          autocomplete="off"
          type="text"
          @compositionstart="composing = true"
          @compositionend="composing = false"
        />
      </label>
      <DialogFooter>
        <Button type="button" variant="outline" @click="emit('cancel')">{{
          t('common.action.cancel')
        }}</Button>
        <Button v-if="!second" key="next" type="button" variant="destructive" @click="proceed">{{
          t('app.settings.credentials.continueRevoke')
        }}</Button>
        <Button
          v-else
          key="final"
          type="button"
          variant="destructive"
          :disabled="!valid"
          @click="valid && emit('revoke')"
          >{{ t('app.settings.credentials.finalRevoke') }}</Button
        >
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
