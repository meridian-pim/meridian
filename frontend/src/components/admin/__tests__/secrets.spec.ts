import { nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import SecretOnceDialog from '@/components/admin/SecretOnceDialog.vue'
import type { IssuedSecret } from '@/components/admin/secrets'

describe('one-time secrets', () => {
  it('对话框关闭后丢掉明文，不再留在 model 里', async () => {
    const issued = ref<IssuedSecret | null>({
      kind: 'dav',
      secret: 'only-once-password',
      label: 'iPhone',
      displayId: 'dav_zz',
    })
    const wrapper = mount(SecretOnceDialog, {
      attachTo: document.body,
      props: { modelValue: issued.value },
      attrs: {
        'onUpdate:modelValue': (value: IssuedSecret | null) => {
          issued.value = value
          void wrapper.setProps({ modelValue: value })
        },
      },
      global: { stubs: { teleport: false } },
    })
    await nextTick()
    expect(document.body.textContent).toContain('only-once-password')
    expect(document.body.textContent).toContain('短标识')
    expect(document.body.textContent).toContain('不是密码前缀')
    expect(document.body.textContent).not.toContain('令牌前缀')
    const close = [...document.querySelectorAll('button')].find((btn) =>
      (btn.textContent ?? '').includes('我已保存，关闭'),
    )
    expect(close).toBeTruthy()
    close?.click()
    await nextTick()
    expect(issued.value).toBeNull()
    expect(document.body.textContent).not.toContain('only-once-password')
    wrapper.unmount()
  })
})
