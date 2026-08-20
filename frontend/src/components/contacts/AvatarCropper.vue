<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Minus, Plus } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  source: Blob | null
}>()

const emit = defineEmits<{
  confirm: [blob: Blob]
}>()

const { t } = useI18n()

const VIEW = 256
const OUTPUT = 512

const objectUrl = ref<string | null>(null)
const natural = ref({ w: 0, h: 0 })
const minScale = ref(1)
const scale = ref(1)
const offset = ref({ x: 0, y: 0 })
const dragging = ref(false)
const lastPointer = ref({ x: 0, y: 0 })

watch(
  () => props.source,
  (blob) => {
    if (objectUrl.value) URL.revokeObjectURL(objectUrl.value)
    objectUrl.value = blob ? URL.createObjectURL(blob) : null
    scale.value = 1
    offset.value = { x: 0, y: 0 }
  },
  { immediate: true },
)

onUnmounted(() => {
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value)
})

function onImageLoad(event: Event): void {
  const image = event.target as HTMLImageElement
  natural.value = { w: image.naturalWidth, h: image.naturalHeight }
  const fitted = Math.max(VIEW / image.naturalWidth, VIEW / image.naturalHeight)
  minScale.value = fitted
  scale.value = fitted
  offset.value = { x: 0, y: 0 }
}

function clampOffset(next: { x: number; y: number }, nextScale: number): { x: number; y: number } {
  const dispW = natural.value.w * nextScale
  const dispH = natural.value.h * nextScale
  const maxX = Math.max(0, (dispW - VIEW) / 2)
  const maxY = Math.max(0, (dispH - VIEW) / 2)
  return {
    x: Math.min(maxX, Math.max(-maxX, next.x)),
    y: Math.min(maxY, Math.max(-maxY, next.y)),
  }
}

function setScale(next: number): void {
  const clamped = Math.min(minScale.value * 4, Math.max(minScale.value, next))
  scale.value = clamped
  offset.value = clampOffset(offset.value, clamped)
}

function onPointerDown(event: PointerEvent): void {
  dragging.value = true
  lastPointer.value = { x: event.clientX, y: event.clientY }
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}

function onPointerMove(event: PointerEvent): void {
  if (!dragging.value) return
  offset.value = clampOffset(
    {
      x: offset.value.x + (event.clientX - lastPointer.value.x),
      y: offset.value.y + (event.clientY - lastPointer.value.y),
    },
    scale.value,
  )
  lastPointer.value = { x: event.clientX, y: event.clientY }
}

function onPointerUp(): void {
  dragging.value = false
}

function onWheel(event: WheelEvent): void {
  event.preventDefault()
  setScale(scale.value * (event.deltaY < 0 ? 1.08 : 0.92))
}

async function confirm(): Promise<void> {
  if (!objectUrl.value || natural.value.w === 0) return
  const image = new Image()
  image.src = objectUrl.value
  await image.decode()
  const canvas = document.createElement('canvas')
  canvas.width = OUTPUT
  canvas.height = OUTPUT
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const dispW = natural.value.w * scale.value
  const dispH = natural.value.h * scale.value
  const left = (VIEW - dispW) / 2 + offset.value.x
  const top = (VIEW - dispH) / 2 + offset.value.y
  const sx = -left / scale.value
  const sy = -top / scale.value
  const size = VIEW / scale.value
  ctx.drawImage(image, sx, sy, size, size, 0, 0, OUTPUT, OUTPUT)
  const blob = await new Promise<Blob | null>((resolve) => {
    canvas.toBlob((value) => resolve(value), 'image/jpeg', 0.9)
  })
  if (blob) {
    emit('confirm', blob)
    open.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="z-overlay sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>{{ t('app.contacts.photoCropTitle') }}</DialogTitle>
        <DialogDescription>{{ t('app.contacts.photoCropHint') }}</DialogDescription>
      </DialogHeader>
      <div class="flex flex-col items-center gap-3">
        <div
          class="bg-surface-sunken relative size-64 overflow-hidden rounded-full"
          @pointerdown="onPointerDown"
          @pointermove="onPointerMove"
          @pointerup="onPointerUp"
          @pointercancel="onPointerUp"
          @wheel="onWheel"
        >
          <img
            v-if="objectUrl"
            :src="objectUrl"
            alt=""
            draggable="false"
            class="pointer-events-none absolute top-1/2 left-1/2 max-w-none origin-center select-none"
            :style="{
              width: `${natural.w}px`,
              height: `${natural.h}px`,
              transform: `translate(-50%, -50%) translate(${offset.x}px, ${offset.y}px) scale(${scale})`,
            }"
            @load="onImageLoad"
          />
        </div>
        <div class="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="icon-sm"
            :aria-label="t('app.contacts.zoomOut')"
            @click="setScale(scale * 0.92)"
          >
            <Minus class="size-4" />
          </Button>
          <Button
            type="button"
            variant="outline"
            size="icon-sm"
            :aria-label="t('app.contacts.zoomIn')"
            @click="setScale(scale * 1.08)"
          >
            <Plus class="size-4" />
          </Button>
        </div>
      </div>
      <DialogFooter>
        <Button type="button" variant="outline" @click="open = false">
          {{ t('common.action.cancel') }}
        </Button>
        <Button type="button" @click="confirm">{{ t('app.contacts.photoConfirm') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
