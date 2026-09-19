import { defineComponent, h, nextTick } from 'vue'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { ContactOut } from '@/api/contacts'
import { createContact, patchContact, uploadContactPhoto } from '@/api/contacts'
import { ApiError } from '@/api/client'
import ContactEditor from '@/components/contacts/ContactEditor.vue'
import ContactForm from '@/components/contacts/ContactForm.vue'
import type { ContactDraft } from '@/components/contacts/fields'
import { confirm, confirmUnsaved } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'

const { toastError } = vi.hoisted(() => ({
  toastError: vi.fn(),
}))

vi.mock('@/api/contacts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/contacts')>()
  return {
    ...actual,
    createContact: vi.fn(),
    patchContact: vi.fn(),
    uploadContactPhoto: vi.fn(),
    deleteContactPhoto: vi.fn(),
  }
})

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return {
    ...actual,
    fetchAddressbooks: vi.fn().mockResolvedValue({ items: [], next_cursor: null }),
    fetchCalendars: vi.fn().mockResolvedValue({ items: [], next_cursor: null }),
  }
})

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn().mockResolvedValue({ items: [], next_cursor: null }),
}))

vi.mock('@/api/search', () => ({
  fetchSearch: vi.fn().mockResolvedValue({ hits: [], next_cursor: null }),
}))

vi.mock('@/composables/useConfirm', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/composables/useConfirm')>()
  return { ...actual, confirm: vi.fn(), confirmUnsaved: vi.fn() }
})

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({
    success: vi.fn(),
    error: toastError,
    warning: vi.fn(),
    info: vi.fn(),
    conflict: vi.fn(),
    undo: vi.fn(),
  }),
}))

const createContactMock = vi.mocked(createContact)
const patchContactMock = vi.mocked(patchContact)
const uploadPhotoMock = vi.mocked(uploadContactPhoto)
const confirmMock = vi.mocked(confirm)
const confirmUnsavedMock = vi.mocked(confirmUnsaved)

const fakePhoto = { size: 4, type: 'image/jpeg' } as Blob

const PhotoStub = defineComponent({
  name: 'ContactPhoto',
  emits: ['update:pendingPhoto', 'remove'],
  setup(_, { emit }) {
    return () =>
      h(
        'button',
        {
          type: 'button',
          'data-testid': 'pending-photo',
          onClick: () => emit('update:pendingPhoto', fakePhoto),
        },
        'photo',
      )
  },
})

const MarkdownEditorStub = defineComponent({
  name: 'MarkdownEditor',
  props: {
    modelValue: { type: String, default: '' },
    searchMentions: { type: Function, default: undefined },
  },
  emits: ['update:modelValue'],
  setup(props, { emit }) {
    return () =>
      h('textarea', {
        value: props.modelValue,
        'aria-label': 'notes',
        onInput: (event: Event) =>
          emit('update:modelValue', (event.target as HTMLTextAreaElement).value),
      })
  },
})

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

type EditorExposed = {
  requestClose: () => Promise<boolean>
  beginCreate: () => Promise<boolean>
  isDirty: () => boolean
  save: () => Promise<boolean>
}

function exposed(wrapper: VueWrapper): EditorExposed {
  return wrapper.vm as unknown as EditorExposed
}

function mountEditor(
  props: {
    mode: 'create' | 'edit'
    contact?: ContactOut | null
    defaultAddressbookId?: number | null
  } = { mode: 'create' },
): VueWrapper {
  const pinia = createPinia()
  setActivePinia(pinia)
  return mount(ContactEditor, {
    props: {
      open: true,
      defaultAddressbookId:
        props.defaultAddressbookId === undefined ? 1 : props.defaultAddressbookId,
      contact: props.contact ?? null,
      mode: props.mode,
    },
    global: {
      plugins: [pinia, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { ContactPhoto: PhotoStub, MarkdownEditor: MarkdownEditorStub },
    },
  })
}

async function fillName(wrapper: VueWrapper, name: string): Promise<void> {
  await wrapper.get('#contact-fn').setValue(name)
}

async function addPendingPhoto(wrapper: VueWrapper): Promise<void> {
  const form = wrapper.getComponent(ContactForm)
  const current = form.props('modelValue') as ContactDraft
  await form.setValue({ ...current, pendingPhoto: fakePhoto })
}

function clickSave(wrapper: VueWrapper) {
  return wrapper.get('[aria-keyshortcuts="Control+S Meta+S"]').trigger('click')
}

describe('ContactEditor duplicate-create guards', () => {
  beforeEach(() => {
    createContactMock.mockReset()
    patchContactMock.mockReset()
    uploadPhotoMock.mockReset()
    confirmMock.mockReset()
    confirmUnsavedMock.mockReset()
    toastError.mockReset()
    confirmMock.mockResolvedValue(true)
    confirmUnsavedMock.mockResolvedValue('cancel')
    createContactMock.mockResolvedValue({ id: 9, href: '/c/9', etag: '"e9"', uid: 'u9' })
    patchContactMock.mockResolvedValue({ id: 9, href: '/c/9', etag: '"e10"', uid: 'u9' })
    uploadPhotoMock.mockResolvedValue({ etag: '"e-photo"' })
  })

  it('已打开编辑时切到 create，表单清空成空白草稿', async () => {
    const wrapper = mountEditor({ mode: 'edit', contact: makeContact() })
    await flushPromises()
    expect((wrapper.get('#contact-fn').element as HTMLInputElement).value).toBe('Ada')

    await wrapper.setProps({ mode: 'create', contact: null })
    await nextTick()
    expect((wrapper.get('#contact-fn').element as HTMLInputElement).value).toBe('')
    expect(wrapper.get('h2').text()).toBe('新建联系人')
    wrapper.unmount()
  })

  it('已打开且 dirty 时 beginCreate 走三按钮，取消则保留草稿', async () => {
    const wrapper = mountEditor({ mode: 'edit', contact: makeContact() })
    await flushPromises()
    await fillName(wrapper, 'Ada Lovelace')
    confirmUnsavedMock.mockResolvedValueOnce('cancel')

    await expect(exposed(wrapper).beginCreate()).resolves.toBe(false)
    expect((wrapper.get('#contact-fn').element as HTMLInputElement).value).toBe('Ada Lovelace')
    expect(wrapper.get('h2').text()).toBe('编辑')
    wrapper.unmount()
  })

  it('beginCreate 确认后重置成空白新建草稿', async () => {
    const wrapper = mountEditor({ mode: 'edit', contact: makeContact() })
    await flushPromises()
    await fillName(wrapper, 'Ada Lovelace')
    confirmUnsavedMock.mockResolvedValueOnce('discard')
    confirmMock.mockResolvedValueOnce(true)

    await expect(exposed(wrapper).beginCreate()).resolves.toBe(true)
    await wrapper.setProps({ mode: 'create', contact: null })
    await nextTick()
    expect((wrapper.get('#contact-fn').element as HTMLInputElement).value).toBe('')
    expect(wrapper.get('h2').text()).toBe('新建联系人')
    wrapper.unmount()
  })

  it('创建成功但头像失败后切到编辑，再保存不会再 create', async () => {
    uploadPhotoMock.mockRejectedValueOnce(new ApiError(500, 'upload_failed', 'boom'))
    const wrapper = mountEditor({ mode: 'create' })
    await flushPromises()
    await fillName(wrapper, 'Ada')
    await addPendingPhoto(wrapper)
    await clickSave(wrapper)
    await flushPromises()

    expect(createContactMock).toHaveBeenCalledOnce()
    expect(wrapper.get('h2').text()).toBe('编辑')
    expect(toastError).toHaveBeenCalledWith('联系人已保存，但头像上传失败')
    expect(wrapper.emitted('saved')?.[0]).toEqual([9])
    expect(wrapper.emitted('update:open')).toBeFalsy()

    await wrapper.setProps({
      mode: 'edit',
      contact: makeContact({ id: 9, fn: 'Ada', etag: '"e9"' }),
    })
    await nextTick()
    uploadPhotoMock.mockResolvedValueOnce({ etag: '"e-photo"' })
    await clickSave(wrapper)
    await flushPromises()

    expect(createContactMock).toHaveBeenCalledOnce()
    expect(patchContactMock).not.toHaveBeenCalled()
    expect(uploadPhotoMock).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('头像失败后父级先塞上一条联系人，也不覆盖刚创建的草稿', async () => {
    uploadPhotoMock.mockRejectedValueOnce(new ApiError(500, 'upload_failed', 'boom'))
    const wrapper = mountEditor({ mode: 'create' })
    await flushPromises()
    await fillName(wrapper, 'Grace')
    await addPendingPhoto(wrapper)
    await clickSave(wrapper)
    await flushPromises()

    await wrapper.setProps({
      mode: 'edit',
      contact: makeContact({ id: 1, fn: 'Ada', etag: '"etag-1"' }),
    })
    await nextTick()
    expect((wrapper.get('#contact-fn').element as HTMLInputElement).value).toBe('Grace')
    expect(wrapper.get('h2').text()).toBe('编辑')

    await wrapper.setProps({
      mode: 'edit',
      contact: makeContact({ id: 9, fn: 'Grace', etag: '"e9"' }),
    })
    await nextTick()
    expect((wrapper.get('#contact-fn').element as HTMLInputElement).value).toBe('Grace')

    uploadPhotoMock.mockResolvedValueOnce({ etag: '"e-photo"' })
    await clickSave(wrapper)
    await flushPromises()
    expect(createContactMock).toHaveBeenCalledOnce()
    expect(patchContactMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('保存进行中 Ctrl/Cmd+S 不会并行 createContact', async () => {
    let release!: (value: Awaited<ReturnType<typeof createContact>>) => void
    createContactMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          release = resolve
        }),
    )
    const wrapper = mountEditor({ mode: 'create' })
    await flushPromises()
    await fillName(wrapper, 'Ada')
    await clickSave(wrapper)
    await wrapper.get('form').trigger('keydown', { key: 's', ctrlKey: true })
    await clickSave(wrapper)
    expect(createContactMock).toHaveBeenCalledOnce()

    release({ id: 9, href: '/c/9', etag: '"e9"', uid: 'u9' })
    await flushPromises()
    wrapper.unmount()
  })

  it('保存进行中关闭无效，请求结束后才关', async () => {
    let release!: (value: Awaited<ReturnType<typeof createContact>>) => void
    createContactMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          release = resolve
        }),
    )
    const wrapper = mountEditor({ mode: 'create' })
    await flushPromises()
    await fillName(wrapper, 'Ada')
    await clickSave(wrapper)
    await exposed(wrapper).requestClose()
    expect(wrapper.emitted('update:open')).toBeFalsy()

    release({ id: 9, href: '/c/9', etag: '"e9"', uid: 'u9' })
    await flushPromises()
    expect(wrapper.emitted('update:open')?.[0]).toEqual([false])
    wrapper.unmount()
  })

  it('month-only date does not call createContact/patchContact', async () => {
    const wrapper = mountEditor({ mode: 'create' })
    await flushPromises()
    await fillName(wrapper, 'Ada')
    const form = wrapper.getComponent(ContactForm)
    const current = form.props('modelValue') as ContactDraft
    await form.setValue({
      ...current,
      dates: [{ id: 'd1', kind: 'birthday', year: 2026, month: 3, day: null, label: '' }],
    })
    await clickSave(wrapper)
    await flushPromises()
    expect(createContactMock).not.toHaveBeenCalled()
    expect(patchContactMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('dirty 时同一联系人 etag 变化不重置草稿', async () => {
    const wrapper = mountEditor({ mode: 'edit', contact: makeContact() })
    await flushPromises()
    await fillName(wrapper, 'Ada Lovelace')
    await wrapper.setProps({
      contact: makeContact({ etag: '"etag-2"' }),
    })
    await nextTick()
    expect((wrapper.get('#contact-fn').element as HTMLInputElement).value).toBe('Ada Lovelace')
    wrapper.unmount()
  })

  it('通讯录未选时错误不打在姓名上且保存禁用', async () => {
    const wrapper = mountEditor({ mode: 'create', defaultAddressbookId: null })
    await flushPromises()
    await fillName(wrapper, 'Ada')
    const save = wrapper.get('[aria-keyshortcuts="Control+S Meta+S"]')
    expect((save.element as HTMLButtonElement).disabled).toBe(true)
    expect(wrapper.find('#contact-fn-error').exists()).toBe(false)
    expect(wrapper.get('#contact-addressbook-error').text()).toBe('请选择要写入的通讯录')
    wrapper.unmount()
  })
})
