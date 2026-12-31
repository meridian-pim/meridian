import { onBeforeUnmount, watch } from 'vue'

import { useUiStore } from '@/stores/ui'

/** 仅为已切换的视图区添加入场反馈，翻页或偏好改变时只打断自己的动画。 */
export function usePageMotion() {
  const ui = useUiStore()
  let current: Animation | undefined

  function cancel(): void {
    current?.cancel()
    current = undefined
  }

  watch(() => ui.effectiveMotionLevel, cancel, { flush: 'sync' })
  onBeforeUnmount(cancel)

  return (element: HTMLElement | null | undefined, direction?: number) => {
    cancel()
    if (!element?.animate || ui.effectiveMotionLevel === 'minimal') return
    const styles = getComputedStyle(element)
    // 生产 CSS 会将 180ms 压缩为 .18s，Web Animations 的数值单位固定为毫秒。
    const token = styles.getPropertyValue('--duration-base').trim()
    const time = /^(\d*\.?\d+)(ms|s)$/.exec(token)
    if (!time) return
    const duration = Number(time[1]) * (time[2] === 's' ? 1000 : 1)
    if (duration <= 0) return

    // 主内容只淡入，避免 transform 改变固定定位子元素的包含块。
    const from: Keyframe = { opacity: ui.effectiveMotionLevel === 'expressive' ? 0.78 : 0.9 }
    const to: Keyframe = { opacity: 1 }
    if (direction && ui.effectiveMotionLevel === 'expressive') {
      const distance = Number.parseFloat(styles.getPropertyValue('--motion-distance'))
      to.transform = 'translateX(0)'
      from.transform = `translateX(${direction * distance}px)`
    }
    current = element.animate([from, to], {
      duration,
      easing: styles.getPropertyValue('--ease-enter').trim() || 'ease-out',
    })
  }
}
