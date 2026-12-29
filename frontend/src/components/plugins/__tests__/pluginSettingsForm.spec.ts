import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { describe, expect, it, vi } from 'vitest'

import type { PluginSettingOut } from '@/api/plugins'
import PluginSettingsForm from '@/components/plugins/PluginSettingsForm.vue'
import { Switch } from '@/components/ui/switch'
import { createQueryClient } from '@/lib/query'

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    info: vi.fn(),
    conflict: vi.fn(),
    undo: vi.fn(),
  }),
  showNetworkErrorToast: vi.fn(),
}))

function setting(over: Partial<PluginSettingOut> = {}): PluginSettingOut {
  return {
    key: 'api_token',
    value: 'old-token',
    default: '',
    type: 'str',
    allowed_values: null,
    minimum: null,
    maximum: null,
    description: 'token',
    notes: '',
    overridden: true,
    secret: false,
    collection_kind: null,
    collection_writable_only: false,
    visible_when_key: null,
    visible_when_equals: null,
    ...over,
  }
}

function mountForm(items: PluginSettingOut[]) {
  return mount(PluginSettingsForm, {
    props: {
      items,
      savingKey: null,
      emptyDescription: 'empty',
    },
    global: {
      plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { CollectionPicker: true },
    },
  })
}

describe('PluginSettingsForm visibility', () => {
  it('bool false shows str name field and hides collection picker', async () => {
    const items = [
      setting({ key: 'write_local', type: 'bool', value: false, default: false }),
      setting({
        key: 'calendar_id',
        type: 'collection',
        value: 0,
        default: 0,
        description: 'calendar',
        collection_kind: 'calendar',
        visible_when_key: 'write_local',
        visible_when_equals: true,
      }),
      setting({
        key: 'name',
        type: 'str',
        value: '',
        default: '',
        description: 'name',
        visible_when_key: 'write_local',
        visible_when_equals: false,
      }),
    ]
    const wrapper = mountForm(items)
    await flushPromises()

    expect(wrapper.text()).toContain('name')
    expect(wrapper.text()).not.toContain('calendar')
    expect(wrapper.find('input[type="text"]').exists()).toBe(true)
  })

  it('flipping bool draft swaps visible rows without saving', async () => {
    const items = [
      setting({ key: 'write_local', type: 'bool', value: false, default: false }),
      setting({
        key: 'calendar_id',
        type: 'collection',
        value: 0,
        default: 0,
        description: 'calendar',
        collection_kind: 'calendar',
        visible_when_key: 'write_local',
        visible_when_equals: true,
      }),
      setting({
        key: 'name',
        type: 'str',
        value: '',
        default: '',
        description: 'name',
        visible_when_key: 'write_local',
        visible_when_equals: false,
      }),
    ]
    const wrapper = mountForm(items)
    await flushPromises()
    expect(wrapper.text()).toContain('name')
    expect(wrapper.text()).not.toContain('calendar')

    await wrapper.findComponent(Switch).vm.$emit('update:modelValue', true)
    await flushPromises()

    expect(wrapper.text()).toContain('calendar')
    expect(wrapper.text()).not.toContain('name')
  })
})

describe('插件字段名称和保存反馈', () => {
  it('授权开关有短名称和权限说明，提交仍使用权限集键', async () => {
    const key = 'sdk_grant_0123456789abcdef0123'
    const description = '授权后可读取已选数据'
    const wrapper = mountForm([
      setting({ key, description, type: 'bool', value: false, default: false }),
    ])
    const saveChanges = vi.fn().mockResolvedValue(true)
    await wrapper.setProps({ saveChanges })
    const grant = wrapper.get('[role="switch"]')
    expect(grant.attributes('aria-label')).toBe('个人授权')
    expect(wrapper.get('#' + grant.attributes('aria-describedby')).text()).toBe(description)
    expect(wrapper.text()).not.toContain(key)
    await wrapper.findComponent(Switch).vm.$emit('update:modelValue', true)
    await flushPromises()
    await wrapper.findAll('button').at(-1)!.trigger('click')
    expect(saveChanges).toHaveBeenCalledWith([{ key, value: true, unset: false }])
    wrapper.unmount()
  })

  it('未指定字段的错误显示在表单内，修正有序集合后清除相应错误', async () => {
    const wrapper = mountForm([
      setting({
        key: 'sources',
        type: 'collection_list',
        collection_kind: 'calendar',
        value: [],
        default: [],
      }),
    ])
    const saveChanges = vi
      .fn()
      .mockResolvedValueOnce({ message: '网络异常' })
      .mockResolvedValueOnce({ field: 'sources', message: '选择无效' })
    await wrapper.setProps({ saveChanges })
    const row = wrapper.getComponent({ name: 'OrderedCollectionSettingRow' })
    row.vm.$emit('draft', [8])
    await flushPromises()
    for (const message of ['网络异常', '选择无效']) {
      await wrapper.findAll('button').at(-1)!.trigger('click')
      await flushPromises()
      expect(wrapper.get('[role="alert"]').text()).toBe(message)
    }
    row.vm.$emit('draft', [])
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('批量保存错误关联到被拒绝字段，编辑该字段后清除', async () => {
    const wrapper = mountForm([
      setting({ key: 'server_url', description: '根地址', value: '' }),
      setting({ key: 'token', description: '密码', value: null, secret: true }),
    ])
    const saveChanges = vi
      .fn()
      .mockResolvedValue({ field: 'server_url', message: '请填写 HTTP(S) 根地址' })
    await wrapper.setProps({ saveChanges })
    const address = wrapper.get('input[type="text"]')
    await address.setValue('bad-path')
    const secret = wrapper.get('input[type="password"]')
    await secret.setValue('synthetic')
    await flushPromises()
    await wrapper.findAll('button').at(-1)!.trigger('click')
    await flushPromises()
    expect(address.attributes('aria-invalid')).toBe('true')
    expect(address.attributes('aria-describedby')).toBe(
      wrapper.get('[role="alert"]').attributes('id'),
    )
    expect(secret.attributes('aria-invalid')).toBeUndefined()
    await address.setValue('https://sample.invalid')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect((secret.element as HTMLInputElement).value).toBe('synthetic')
    wrapper.unmount()
  })

  it.each(['discard', 'refresh'] as const)('草稿 %s 后忽略旧保存请求的错误', async (action) => {
    const wrapper = mountForm([setting({ value: 'server' })])
    let rejectDraft!: (error: { field: string; message: string }) => void
    const result = new Promise<{ field: string; message: string }>((resolve) => {
      rejectDraft = resolve
    })
    const saveChanges = vi.fn(() => result)
    await wrapper.setProps({ saveChanges })
    await wrapper.get('input[type="text"]').setValue('draft')
    const saving = wrapper.vm.save()
    expect(saveChanges).toHaveBeenCalledOnce()
    if (action === 'discard') wrapper.vm.discard()
    else await wrapper.setProps({ items: [setting({ value: 'refreshed' })] })
    await flushPromises()
    rejectDraft({ field: 'api_token', message: '旧草稿的错误' })
    await expect(saving).resolves.toBe(false)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('input[type="text"]').attributes('aria-invalid')).toBeUndefined()
    wrapper.unmount()
  })
})
