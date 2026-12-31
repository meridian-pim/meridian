import { useWindowSize } from '@vueuse/core'
import { computed, ref, type Ref } from 'vue'

/** 用布局尺寸约束手动定位的菜单。入场缩放会改变 getBoundingClientRect 的读数。 */
export function useMenuPosition(open: Ref<boolean | undefined>, point: { x: number; y: number }) {
  const menuRef = ref<HTMLElement | null>(null)
  const { width, height } = useWindowSize()
  const menuStyle = computed(() => {
    const menu = menuRef.value
    const left = Math.max(8, Math.min(point.x, width.value - (menu?.offsetWidth ?? 0) - 8))
    const top = Math.max(8, Math.min(point.y, height.value - (menu?.offsetHeight ?? 0) - 8))
    return {
      left: `${left}px`,
      top: `${top}px`,
      pointerEvents: open.value ? 'auto' : 'none',
    } as const
  })
  return { menuRef, menuStyle }
}
