import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import type { SearchHitOut } from '@/api/search'
import SearchResults from '@/components/search/SearchResults.vue'
import { i18n } from '@/i18n'
import { useAuthStore } from '@/stores/auth'

function searchHit(
  overrides: Partial<SearchHitOut> & Pick<SearchHitOut, 'kind' | 'id'>,
): SearchHitOut {
  return {
    collection_id: 1,
    uid: 'uid',
    summary: 'Standup',
    snippet: null,
    score: 1,
    instance_start: null,
    extra: {},
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

function formatWhen(iso: string, timeZone?: string): string {
  return new Intl.DateTimeFormat(i18n.global.locale.value, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    ...(timeZone ? { timeZone } : {}),
  }).format(new Date(iso))
}

describe('SearchResults timezone', () => {
  it('keeps markup from resources and plugin snippets inert', () => {
    const query = '<img src=x onerror="alert(1)">'
    const snippet = query + '甲' + query.toUpperCase()
    const wrapper = mount(SearchResults, {
      props: {
        query,
        events: [],
        tasks: [],
        contacts: [searchHit({ kind: 'contact', id: 7, snippet })],
        pluginHits: [
          {
            plugin_id: 'demo',
            kind: 'note',
            id: '1',
            title: 'Demo',
            snippet,
            href: null,
            score: 1,
          },
        ],
      },
      global: {
        plugins: [createPinia()],
        stubs: { RouterLink: { template: '<a><slot /></a>' } },
      },
    })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.findAll('mark').map((mark) => mark.text())).toEqual([
      query,
      query.toUpperCase(),
      query,
      query.toUpperCase(),
    ])
    expect(wrapper.text().split(snippet)).toHaveLength(3)
    wrapper.unmount()
  })

  it('formats instance_start in the user default timezone', () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const auth = useAuthStore()
    auth.applySession({
      user: {
        id: 1,
        username: 'loong',
        display_name: 'Loong',
        email: null,
        is_admin: false,
        default_tzid: 'Asia/Shanghai',
        week_start: 1,
        calendar_overlap_mode: 'overlay',
      },
      csrf_token: 'csrf',
    })

    const instanceStart = '2026-08-19T16:00:00+00:00'
    const wrapper = mount(SearchResults, {
      props: {
        events: [searchHit({ kind: 'event', id: 42, instance_start: instanceStart })],
        tasks: [],
        contacts: [],
        timeRecords: [],
      },
      global: {
        plugins: [pinia],
        stubs: { RouterLink: { template: '<a><slot /></a>' } },
      },
    })

    const shanghai = formatWhen(instanceStart, 'Asia/Shanghai')
    const withoutTz = formatWhen(instanceStart)
    const text = wrapper.text()

    expect(shanghai).toContain('20')
    expect(text).toContain(shanghai)
    if (shanghai !== withoutTz) {
      expect(text).not.toContain(withoutTz)
    }

    wrapper.unmount()
  })
})
