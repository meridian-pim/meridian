import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import type { ContactOut } from '@/api/contacts'
import ContactExtraFields from '@/components/contacts/ContactExtraFields.vue'
import MultiValueField from '@/components/contacts/MultiValueField.vue'
import OtherInfoSection from '@/components/contacts/OtherInfoSection.vue'
import {
  customFieldsPatch,
  datePayload,
  dateRowError,
  displayCustomFieldName,
  draftToPatch,
  editableCustomFields,
  emptyDate,
  emptyDraft,
  formatDraftStash,
  toMeridianCustomKey,
  typeMapsFromI18n,
} from '@/components/contacts/fields'

function makeContact(over: Partial<ContactOut> = {}): ContactOut {
  return {
    id: 1,
    uid: 'uid-1',
    href: '/addressbooks/1/x.vcf',
    etag: '"etag-1"',
    collection_id: 1,
    display_name: 'Ada',
    sort_name: 'ada',
    has_photo: false,
    fn: 'Ada',
    family_name: null,
    given_name: null,
    additional: null,
    prefix: null,
    suffix: null,
    nickname: null,
    organization: null,
    job_title: null,
    notes: null,
    emails: [],
    phones: [],
    addresses: [],
    dates: [],
    categories: [],
    custom_fields: {},
    raw_data: 'BEGIN:VCARD\nVERSION:3.0\nFN:Ada\nEND:VCARD',
    unstructured_properties: [],
    ...over,
  }
}

const types = typeMapsFromI18n((key) => key)

describe('custom vs unstructured split', () => {
  const fixture = makeContact({
    custom_fields: {
      'X-MERIDIAN-CUSTOM-SCHOOL': 'MIT',
      'X-SOCIALPROFILE': 'https://twitter.com/ada',
    },
    unstructured_properties: [
      { name: 'X-SOCIALPROFILE', value: 'https://twitter.com/ada', params: {}, group: null },
    ],
  })

  it('editableCustomFields 只保留 X-MERIDIAN-CUSTOM-*', () => {
    const rows = editableCustomFields(fixture.custom_fields)
    expect(rows).toHaveLength(1)
    expect(rows[0]?.key).toBe('X-MERIDIAN-CUSTOM-SCHOOL')
    expect(rows[0]?.name).toBe('School')
    expect(rows[0]?.value).toBe('MIT')
  })

  it('display / submit 前缀转换', () => {
    expect(displayCustomFieldName('X-MERIDIAN-CUSTOM-SCHOOL')).toBe('School')
    expect(toMeridianCustomKey('School')).toBe('X-MERIDIAN-CUSTOM-SCHOOL')
    expect(toMeridianCustomKey('学校')).toBe('X-MERIDIAN-CUSTOM-学校')
  })

  it('PATCH 不含未知 X-* 也不含 unstructured / raw_data', () => {
    const draft = emptyDraft(1)
    draft.fn = 'Ada Lovelace'
    draft.customFields = editableCustomFields(fixture.custom_fields)
    const patch = draftToPatch(draft, fixture, types)
    expect(patch.custom_fields).toBeUndefined()
    expect(patch).not.toHaveProperty('unstructured_properties')
    expect(patch).not.toHaveProperty('raw_data')
    expect(customFieldsPatch(draft.customFields, fixture.custom_fields)).toBeUndefined()
    expect(Object.keys(fixture.custom_fields)).toContain('X-SOCIALPROFILE')
  })

  it('X-SOCIALPROFILE 只出现在只读其它信息，SCHOOL 只出现一次且可编辑', async () => {
    const wrapper = mount(ContactExtraFields, {
      props: {
        rows: editableCustomFields(fixture.custom_fields),
        properties: fixture.unstructured_properties,
      },
    })
    await nextTick()
    const other = wrapper.get('[data-section="other-info"]')
    await other.get('button').trigger('click')
    await nextTick()
    expect(wrapper.text().match(/X-SOCIALPROFILE/g)?.length ?? 0).toBe(1)
    expect(other.text()).toContain('X-SOCIALPROFILE')
    expect(wrapper.get('[data-section="custom-fields"]').text()).not.toContain('X-SOCIALPROFILE')
    const nameInput = wrapper
      .findAll('input')
      .find((input) => (input.element as HTMLInputElement).value === 'School')
    const valueInput = wrapper
      .findAll('input')
      .find((input) => (input.element as HTMLInputElement).value === 'MIT')
    expect(nameInput).toBeTruthy()
    expect(valueInput).toBeTruthy()
    expect(wrapper.findAll('input')).toHaveLength(2)
    expect(
      wrapper
        .findAll('input')
        .some((input) => (input.element as HTMLInputElement).value.includes('SOCIALPROFILE')),
    ).toBe(false)
    expect(nameInput!.attributes('aria-label')).toBe('字段名')
    expect(valueInput!.attributes('aria-label')).toBe('内容')
  })
})

describe('其它信息 empty', () => {
  it('为空时整块不渲染', () => {
    const wrapper = mount(OtherInfoSection, { props: { properties: [] } })
    expect(wrapper.find('[data-section="other-info"]').exists()).toBe(false)
    expect(wrapper.text()).toBe('')
    expect(wrapper.text()).not.toContain('其它信息')
  })

  it('缺省 properties 也不渲染', () => {
    const wrapper = mount(OtherInfoSection)
    expect(wrapper.find('[data-section="other-info"]').exists()).toBe(false)
  })
})

describe('MultiValueField', () => {
  const options = [
    { value: 'cell', label: '手机' },
    { value: 'work', label: '工作' },
  ]

  it('默认不预留空行，添加后出现一行，删掉最后一行不留空', async () => {
    const wrapper = mount(MultiValueField, {
      props: {
        modelValue: [],
        typeOptions: options,
        addLabel: '添加电话',
      },
    })
    expect(wrapper.findAll('input')).toHaveLength(0)
    const add = wrapper.get('button')
    expect(add.text()).toContain('添加电话')
    await add.trigger('click')
    const added = wrapper.emitted('update:modelValue')?.at(-1)?.[0] as Array<{
      id: string
      label: string
      value: string
    }>
    expect(added).toHaveLength(1)
    expect(added[0]?.label).toBe('手机')
    expect(added[0]?.value).toBe('')

    await wrapper.setProps({ modelValue: added })
    await nextTick()
    expect(wrapper.findAll('input')).toHaveLength(1)
    expect(wrapper.findAll('[data-slot="select-trigger"]')).toHaveLength(1)

    const remove = wrapper
      .findAll('button')
      .find((btn) => btn.attributes('aria-label') === '删除这一行')
    expect(remove).toBeTruthy()
    await remove!.trigger('click')
    const afterRemove = wrapper.emitted('update:modelValue')?.at(-1)?.[0] as unknown[]
    expect(afterRemove).toEqual([])

    await wrapper.setProps({ modelValue: [] })
    await nextTick()
    expect(wrapper.findAll('input')).toHaveLength(0)
    expect(wrapper.findAll('button')).toHaveLength(1)
  })

  it('preferred 星标只标一行，再点取消', async () => {
    const rows = [
      { id: 'a', label: '手机', value: '1', preferred: false },
      { id: 'b', label: '工作', value: '2', preferred: false },
    ]
    const wrapper = mount(MultiValueField, {
      props: {
        modelValue: rows,
        typeOptions: options,
        addLabel: '添加电话',
      },
    })
    const stars = wrapper.findAll('button').filter((btn) => btn.attributes('aria-label') === '常用')
    expect(stars).toHaveLength(2)
    await stars[0]!.trigger('click')
    const preferred = wrapper.emitted('update:modelValue')?.at(-1)?.[0] as Array<{
      id: string
      preferred?: boolean
    }>
    expect(preferred[0]?.preferred).toBe(true)
    expect(preferred[1]?.preferred).toBe(false)

    await wrapper.setProps({ modelValue: preferred })
    await stars[0]!.trigger('click')
    const cleared = wrapper.emitted('update:modelValue')?.at(-1)?.[0] as Array<{
      preferred?: boolean
    }>
    expect(cleared.every((row) => !row.preferred)).toBe(true)
  })
})

describe('datePayload / dateRowError', () => {
  it('incomplete month is an error, not silently included', () => {
    const row = { id: '1', kind: 'birthday' as const, year: 2026, month: 3, day: null, label: '' }
    expect(dateRowError(row)).toBe('incomplete')
    expect(datePayload([row])).toEqual([])
  })

  it('Feb 31 is invalid', () => {
    const row = { id: '1', kind: 'birthday' as const, year: 2026, month: 2, day: 31, label: '' }
    expect(dateRowError(row)).toBe('invalid')
    expect(datePayload([row])).toEqual([])
  })

  it('complete date is included', () => {
    const row = { id: '1', kind: 'birthday' as const, year: 1990, month: 3, day: 15, label: '' }
    expect(dateRowError(row)).toBeNull()
    expect(datePayload([row])).toEqual([
      { kind: 'birthday', month: 3, day: 15, year: 1990, label: null },
    ])
    const omitYear = {
      id: '2',
      kind: 'birthday' as const,
      year: null,
      month: 2,
      day: 29,
      label: '',
    }
    expect(dateRowError(omitYear)).toBeNull()
    expect(datePayload([omitYear])).toEqual([
      { kind: 'birthday', month: 2, day: 29, year: null, label: null },
    ])
  })

  it('emptyDate has a year', () => {
    expect(emptyDate().year).toBe(new Date().getFullYear())
  })
})

describe('formatDraftStash', () => {
  it('includes a tag and an address', () => {
    const draft = emptyDraft(1)
    draft.tags = ['同事']
    draft.addresses = [
      {
        id: 'a1',
        label: '住宅',
        street: '主街 1 号',
        locality: '城',
        region: '',
        postal_code: '',
        country: '',
      },
    ]
    const text = formatDraftStash(draft)
    expect(text).toContain('同事')
    expect(text).toContain('主街 1 号')
  })
})
