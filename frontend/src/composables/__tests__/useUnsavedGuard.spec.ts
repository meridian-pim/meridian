import { defineComponent, nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { confirmUnsaved, resolveConfirm, resolveUnsaved } from '@/composables/useConfirm'
import { useUnsavedGuard, useUnsavedPrompt } from '@/composables/useUnsavedGuard'

async function mountConfirm() {
  return mount(ConfirmDialog, {
    attachTo: document.body,
    global: { stubs: { teleport: false } },
  })
}

describe('confirmUnsaved', () => {
  it('三按钮：取消 / 放弃 / 保存', async () => {
    const wrapper = mount(ConfirmDialog, {
      attachTo: document.body,
      global: { stubs: { teleport: false } },
    })
    const result = confirmUnsaved({
      title: '有未保存的修改',
      description: '要先保存，还是放弃这次修改？',
      saveLabel: '保存',
      discardLabel: '放弃',
      cancelLabel: '取消',
    })
    await nextTick()
    const dialog = document.querySelector('[data-testid="unsaved-dialog"]')
    expect(dialog?.textContent).toContain('有未保存的修改')
    expect(document.querySelector('[data-testid="unsaved-cancel"]')?.textContent).toContain('取消')
    expect(document.querySelector('[data-testid="unsaved-discard"]')?.textContent).toContain('放弃')
    expect(document.querySelector('[data-testid="unsaved-save"]')?.textContent).toContain('保存')
    document.querySelector<HTMLButtonElement>('[data-testid="unsaved-cancel"]')?.click()
    await nextTick()
    await expect(result).resolves.toBe('cancel')
    wrapper.unmount()
  })
})

describe('useUnsavedPrompt', () => {
  beforeEach(() => {
    resolveConfirm(false)
    resolveUnsaved('cancel')
  })

  it('干净直接放行', async () => {
    const save = vi.fn(async () => true)
    const Host = defineComponent({
      setup() {
        const { confirmLeave } = useUnsavedPrompt()
        return { confirmLeave, save }
      },
      template: '<div />',
    })
    const wrapper = mount(Host)
    await expect(
      wrapper.vm.confirmLeave({ isDirty: () => false, save }),
    ).resolves.toBe(true)
    expect(save).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('选保存则等 save 成功再放行', async () => {
    const save = vi.fn(async () => true)
    const Host = defineComponent({
      setup() {
        const { confirmLeave } = useUnsavedPrompt()
        return { confirmLeave, save }
      },
      template: '<div />',
    })
    const wrapper = mount(Host)
    const dialog = await mountConfirm()
    const pending = wrapper.vm.confirmLeave({ isDirty: () => true, save })
    await nextTick()
    document.querySelector<HTMLButtonElement>('[data-testid="unsaved-save"]')?.click()
    await expect(pending).resolves.toBe(true)
    expect(save).toHaveBeenCalledOnce()
    dialog.unmount()
    wrapper.unmount()
  })

  async function clickDiscardThen(testId: 'confirm-ok' | 'confirm-cancel'): Promise<void> {
    document.querySelector<HTMLButtonElement>('[data-testid="unsaved-discard"]')?.click()
    await nextTick()
    await Promise.resolve()
    await nextTick()
    const button = document.querySelector<HTMLButtonElement>(`[data-testid="${testId}"]`)
    expect(button).not.toBeNull()
    button?.click()
    await nextTick()
  }

  it('放弃后点取消则停在编辑', async () => {
    const save = vi.fn(async () => true)
    const Host = defineComponent({
      setup() {
        const { confirmLeave } = useUnsavedPrompt()
        return { confirmLeave }
      },
      template: '<div />',
    })
    const wrapper = mount(Host)
    const dialog = await mountConfirm()
    const pending = wrapper.vm.confirmLeave({ isDirty: () => true, save })
    await nextTick()
    await clickDiscardThen('confirm-cancel')
    await expect(pending).resolves.toBe(false)
    expect(save).not.toHaveBeenCalled()
    dialog.unmount()
    wrapper.unmount()
  })

  it('放弃后点确定放弃则离开', async () => {
    const save = vi.fn(async () => true)
    const Host = defineComponent({
      setup() {
        const { confirmLeave } = useUnsavedPrompt()
        return { confirmLeave }
      },
      template: '<div />',
    })
    const wrapper = mount(Host)
    const dialog = await mountConfirm()
    const pending = wrapper.vm.confirmLeave({ isDirty: () => true, save })
    await nextTick()
    await clickDiscardThen('confirm-ok')
    await expect(pending).resolves.toBe(true)
    expect(save).not.toHaveBeenCalled()
    dialog.unmount()
    wrapper.unmount()
  })
})

describe('useUnsavedGuard', () => {
  it('脏时 beforeunload 拦关标签', async () => {
    const dirty = ref(true)
    const Host = defineComponent({
      setup() {
        useUnsavedGuard({
          isDirty: () => dirty.value,
          save: async () => true,
        })
        return {}
      },
      template: '<div />',
    })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/', component: { template: '<div />' } }],
    })
    await router.push('/')
    await router.isReady()
    const wrapper = mount(Host, { global: { plugins: [router] } })
    const event = new Event('beforeunload', { cancelable: true }) as BeforeUnloadEvent
    Object.defineProperty(event, 'returnValue', { writable: true, value: '' })
    window.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
    dirty.value = false
    const clean = new Event('beforeunload', { cancelable: true }) as BeforeUnloadEvent
    window.dispatchEvent(clean)
    expect(clean.defaultPrevented).toBe(false)
    wrapper.unmount()
  })
})
