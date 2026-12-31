import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { api } from '@/api/client'
import CatalogGrant from '../CatalogGrant.vue'
import { Checkbox } from '@/components/ui/checkbox'

vi.mock('@/api/client', () => ({ api: { get: vi.fn() } }))

it('保留超出浮点精度的授权编号，筛选和刷新不隐式授权或移除条目', async () => {
  const id = '9007199254740993'
  vi.mocked(api.get).mockResolvedValueOnce({
    projects: [
      { id, name: 'Alpha' },
      { id: '1', name: 'Beta' },
    ],
    tags: [{ id: '1', name: 'Beta' }],
  })
  const wrapper = mount(CatalogGrant, {
    props: { plugin: 'demo', version: 0, projects: id, tags: '' },
  })
  await flushPromises()
  expect(api.get).toHaveBeenCalledWith(
    '/plugins/demo/catalog/options',
    expect.objectContaining({ networkOnly: true }),
  )
  const project = wrapper.findAll('fieldset')[0]!
  await project.get('input[type=search]').setValue('bet')
  expect(project.text()).not.toContain('Alpha')
  project.getComponent(Checkbox).vm.$emit('update:modelValue', true)
  expect(wrapper.emitted('draft')).toEqual([['projects', id + ',1']])
  vi.mocked(api.get).mockRejectedValueOnce(new Error())
  await wrapper.setProps({ version: 1 })
  await flushPromises()
  expect(wrapper.find('[role=alert]').exists()).toBe(true)
  expect(wrapper.find('fieldset').exists()).toBe(false)
  expect(wrapper.emitted('draft')).toHaveLength(1)
  wrapper.unmount()
})
