import { nextTick, onMounted, onUnmounted } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { confirm, confirmUnsaved } from '@/composables/useConfirm'

export type UnsavedGuardOptions = {
  isDirty: () => boolean
  /** 返回 true 表示已经写入成功，可以继续原来的离开动作。 */
  save: () => Promise<boolean>
}

type ConfirmLeave = (options: UnsavedGuardOptions) => Promise<boolean>

/**
 * 只弹窗，不挂路由 / 关标签。编辑器的关闭按钮用这个，避免和页面上的守卫叠两次。
 */
export function useUnsavedPrompt(): { confirmLeave: ConfirmLeave } {
  const { t } = useI18n()

  async function confirmLeave(options: UnsavedGuardOptions): Promise<boolean> {
    if (!options.isDirty()) return true
    const choice = await confirmUnsaved({
      title: t('common.unsaved.title'),
      description: t('common.unsaved.body'),
      saveLabel: t('common.unsaved.save'),
      discardLabel: t('common.unsaved.discard'),
      cancelLabel: t('common.unsaved.cancel'),
    })
    if (choice === 'cancel') return false
    if (choice === 'save') return options.save()
    await nextTick()
    return confirm({
      title: t('common.unsaved.discardTitle'),
      description: t('common.unsaved.discardBody'),
      confirmLabel: t('common.unsaved.discardConfirm'),
      cancelLabel: t('common.unsaved.cancel'),
      destructive: true,
    })
  }

  return { confirmLeave }
}

/**
 * 脏草稿离开：三按钮「保存 / 放弃 / 取消」，放弃再确认一次。
 * 只读详情把 isDirty 设成 false。关标签走 beforeunload（浏览器只能问一次）。
 * 每个 /app 页只挂一份。
 */
export function useUnsavedGuard(options: UnsavedGuardOptions): {
  confirmLeave: () => Promise<boolean>
} {
  const { confirmLeave: prompt } = useUnsavedPrompt()
  const confirmLeave = (): Promise<boolean> => prompt(options)

  function onBeforeUnload(event: BeforeUnloadEvent): void {
    if (!options.isDirty()) return
    event.preventDefault()
    event.returnValue = ''
  }

  onBeforeRouteLeave(async () => confirmLeave())
  onMounted(() => window.addEventListener('beforeunload', onBeforeUnload))
  onUnmounted(() => window.removeEventListener('beforeunload', onBeforeUnload))

  return { confirmLeave }
}
