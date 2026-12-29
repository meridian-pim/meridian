import { mount } from '@vue/test-utils'
import { defineComponent, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter, onBeforeRouteLeave } from 'vue-router'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import App from '@/App.vue'
import { readTaskSort, writeTaskSort } from '@/components/tasks/sort'
import { confirm } from '@/composables/useConfirm'
import { useFocusMode } from '@/composables/useFocusMode'
import { bindSessionRevision, clearSessionRevision, SESSION_CHANGED_KEY } from '@/lib/sessionGuard'
import { useAuthStore } from '@/stores/auth'
import { useAddressbookFilterStore } from '@/stores/addressbookFilter'
import { CALENDAR_FILTER_STORAGE_KEY, useCalendarFilterStore } from '@/stores/calendarFilter'
import { useOverviewPrefsStore } from '@/stores/overviewPrefs'
import { useUiStore } from '@/stores/ui'

describe('同一浏览器切换账号', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })
  afterEach(clearSessionRevision)

  it('复用已创建的 store 时隔离各账号偏好，忽略无归属的历史集合编号', () => {
    localStorage.setItem(CALENDAR_FILTER_STORAGE_KEY, '[90]')
    const calendars = useCalendarFilterStore()
    const books = useAddressbookFilterStore()
    const overview = useOverviewPrefsStore()
    const ui = useUiStore()
    bindSessionRevision(1)
    expect(calendars.hiddenIds).toEqual([])
    calendars.toggle(7)
    books.toggle(9)
    overview.patchSection('events', { calendarIds: [7] })
    ui.setCalendarShowTasks(false)
    ui.setCalendarShowTimeRecords(false)
    ui.setSidebarCollapsed(true)
    writeTaskSort({ keys: [], presetId: 7 })

    bindSessionRevision(2)
    expect(calendars.hiddenIds).toEqual([])
    expect(books.hiddenIds).toEqual([])
    expect(overview.prefs.events.calendarIds).toEqual([])
    expect(ui.calendarShowTasks).toBe(true)
    expect(ui.calendarShowTimeRecords).toBe(true)
    expect(ui.sidebarCollapsed).toBe(true)
    expect(readTaskSort().presetId).toBeNull()
    calendars.toggle(3)

    clearSessionRevision()
    bindSessionRevision(1)
    expect(calendars.hiddenIds).toEqual([7])
    expect(books.hiddenIds).toEqual([9])
    expect(overview.prefs.events.calendarIds).toEqual([7])
    expect(ui.calendarShowTasks).toBe(false)
    expect(ui.calendarShowTimeRecords).toBe(false)
    expect(readTaskSort().presetId).toBe(7)
  })

  it('退出时立即清空搜索和专注选择，刷新同账号时保留当前状态', () => {
    bindSessionRevision(1)
    const ui = useUiStore()
    const focus = useFocusMode()
    ui.openCommandPalette('私人搜索')
    ui.setFormSectionExpanded('event', true)
    focus.openFocus(5)
    focus.patchPrefs({ showName: false })
    bindSessionRevision(1)
    expect(ui.commandQuery).toBe('私人搜索')
    expect(focus.selectedRecordId.value).toBe(5)

    clearSessionRevision()
    expect(ui.commandQuery).toBe('')
    expect(ui.commandPaletteOpen).toBe(false)
    expect(ui.expandedFormSections).toEqual({})
    expect(focus.open.value).toBe(false)
    expect(focus.selectedRecordId.value).toBeNull()

    bindSessionRevision(2)
    expect(focus.prefs.value.showName).toBe(true)
    bindSessionRevision(1)
    expect(focus.prefs.value.showName).toBe(false)
  })

  it('跨标签页通知抵达时，旧页面上的操作仍归属于本页核验过的身份', () => {
    bindSessionRevision(1)
    const store = useCalendarFilterStore()
    localStorage.setItem(SESSION_CHANGED_KEY, JSON.stringify({ userId: 2, nonce: 'changed' }))
    store.toggle(4)
    bindSessionRevision(2)
    expect(store.hiddenIds).toEqual([])
  })

  it('退出时立即卸载含有未保存内容的受保护页面，并取消旧账号的确认框', async () => {
    const pinia = createPinia()
    const auth = useAuthStore(pinia)
    auth.applySession({
      user: {
        id: 1,
        username: 'a',
        display_name: 'A',
        email: null,
        is_admin: false,
        default_tzid: 'Asia/Shanghai',
        week_start: 1,
        calendar_overlap_mode: 'overlay',
      },
      csrf_token: 'test',
    })
    const editor = defineComponent({
      setup() {
        onBeforeRouteLeave(() => false)
        return () => h('div', '上一账号的草稿')
      },
    })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/app', meta: { requiresAuth: true }, component: editor },
        { path: '/login', component: { template: '<div>登录</div>' } },
      ],
    })
    await router.push('/app')
    const wrapper = mount(App, {
      global: {
        plugins: [pinia, router],
        stubs: { Toaster: true, ConfirmDialog: true, DevWatermark: true },
      },
    })
    try {
      expect(wrapper.text()).toContain('上一账号的草稿')
      const pending = confirm({ title: '旧标题', description: '旧内容', confirmLabel: '确认' })
      auth.clear()
      await nextTick()
      expect(wrapper.text()).not.toContain('上一账号的草稿')
      await expect(pending).resolves.toBe(false)
      await router.replace('/login')
      expect(wrapper.text()).toContain('登录')
    } finally {
      wrapper.unmount()
    }
  })
})
