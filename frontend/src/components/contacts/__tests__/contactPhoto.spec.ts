import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import ContactPhoto from '@/components/contacts/ContactPhoto.vue'

describe('ContactPhoto', () => {
  it('file input accept includes HEIC', () => {
    const wrapper = mount(ContactPhoto, {
      props: {
        name: 'Ada',
        hasPhoto: false,
        pendingPhoto: null,
        editable: true,
      },
    })
    expect(wrapper.get('input[type="file"]').attributes('accept')).toContain('image/heic')
  })
})
