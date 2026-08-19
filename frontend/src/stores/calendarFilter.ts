import { defineStore } from 'pinia'
import { ref } from 'vue'

/**
 * 侧栏勾选哪些日历叠加显示。纯本地、不写 localStorage（docs/11 11.3）。
 */
export const useCalendarFilterStore = defineStore('calendarFilter', () => {
  const hiddenIds = ref<number[]>([])

  function isVisible(id: number): boolean {
    return !hiddenIds.value.includes(id)
  }

  function setVisible(id: number, visible: boolean): void {
    if (visible) {
      hiddenIds.value = hiddenIds.value.filter((item) => item !== id)
      return
    }
    if (!hiddenIds.value.includes(id)) hiddenIds.value = [...hiddenIds.value, id]
  }

  function toggle(id: number): void {
    setVisible(id, !isVisible(id))
  }

  return { hiddenIds, isVisible, setVisible, toggle }
})
