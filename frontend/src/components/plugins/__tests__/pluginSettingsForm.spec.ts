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
