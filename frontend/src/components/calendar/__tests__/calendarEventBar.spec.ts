import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import CalendarEventBar from '@/components/calendar/CalendarEventBar.vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { EventDisplayInfo } from '@fullcalendar/vue3'

function arg(
  over: {
    title?: string
    allDay?: boolean
    isShort?: boolean
    timeText?: string
    viewType?: string
    start?: Date
    end?: Date | null
    tags?: string[]
    tagColors?: string[]
    tagColorMap?: Record<string, string | null>
    calendarName?: string
    location?: string
    status?: string
    cancelled?: boolean
    completed?: boolean
    overlay?: 'none' | 'patch' | 'hide' | 'add'
    overlayHidden?: boolean
    kind?: 'event' | 'task'
    taskTimeRole?: 'start' | 'end'
    readOnly?: boolean
    hasReminder?: boolean
    isDragging?: boolean
    isMirror?: boolean
    isResizing?: boolean
    startStr?: string
    endStr?: string
  } = {},
): EventDisplayInfo {
  const tags = over.tags ?? ['work', 'focus', 'home']
  const tagColorMap =
    over.tagColorMap ??
    Object.fromEntries([
      ['work', '#ff8800'],
      ['focus', '#112233'],
      ['home', null],
    ])
  return {
    timeText: over.timeText ?? '09:00',
    isShort: over.isShort ?? false,
    isDragging: over.isDragging ?? false,
    isMirror: over.isMirror ?? false,
    isResizing: over.isResizing ?? false,
    view: { type: over.viewType ?? 'timeGridWeek' },
    event: {
      title: over.title ?? 'Standup',
      allDay: over.allDay ?? false,
      start: over.start ?? new Date('2026-08-21T01:00:00.000Z'),
      end: over.end === undefined ? new Date('2026-08-21T02:00:00.000Z') : over.end,
      startStr: over.startStr,
      endStr: over.endStr,
      extendedProps: {
        readOnly: over.readOnly === true,
        overlay: over.overlay ?? 'none',
        overlayHidden: over.overlayHidden === true,
        cancelled: over.cancelled === true,
        completed: over.completed === true,
        kind: over.kind,
        taskTimeRole: over.taskTimeRole,
        hasReminder: over.hasReminder === true,
        tags,
        tagColors: over.tagColors ?? ['#ff8800', '#112233', '#445566'],
        tagColorMap,
        calendarName: over.calendarName ?? 'Personal',
        location: over.location ?? null,
        status: over.status ?? 'CONFIRMED',
      },
    },
  } as unknown as EventDisplayInfo
}

function mountBar(over?: Parameters<typeof arg>[0]) {
  return mount(
    {
      components: { CalendarEventBar, TooltipProvider },
      setup: () => ({ display: arg(over) }),
      template: `
        <TooltipProvider :delay-duration="0">
          <CalendarEventBar :arg="display" time-zone="Asia/Shanghai" />
        </TooltipProvider>
      `,
    },
    { global: { stubs: { teleport: false } } },
  )
}

describe('CalendarEventBar', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('周/日非短条写下起止时间和两个标签芯片，月视图只留标题', () => {
    const week = mountBar()
    expect(week.get('time').text()).toBe('09:00 – 10:00')
    expect(week.text()).toContain('#work')
    expect(week.text()).toContain('#focus')
    expect(week.text()).not.toContain('#home')
    expect(week.findAll('[data-slot="badge"]')).toHaveLength(2)
    week.unmount()

    const month = mountBar({ viewType: 'dayGridMonth' })
    expect(month.find('time').exists()).toBe(false)
    expect(month.text()).toContain('Standup')
    expect(month.text()).not.toContain('#work')
    month.unmount()
  })

  it('全天单日条上不写日期，跨天有空间时写区间；悬停有日期', () => {
    const single = mountBar({
      allDay: true,
      timeText: '',
      start: new Date('2026-08-21T00:00:00.000Z'),
      end: new Date('2026-08-22T00:00:00.000Z'),
      startStr: '2026-08-21',
      endStr: '2026-08-22',
    })
    expect(single.find('time').exists()).toBe(false)
    expect(single.text()).toContain('#work')
    single.unmount()

    const multi = mountBar({
      allDay: true,
      timeText: '',
      start: new Date('2026-08-21T00:00:00.000Z'),
      end: new Date('2026-08-23T00:00:00.000Z'),
      startStr: '2026-08-21',
      endStr: '2026-08-23',
    })
    expect(multi.get('time').text()).toBe('8月21日 – 8月22日')
    multi.unmount()
  })

  it('不再渲染右侧竖条，有色标签用芯片、没色用 outline', () => {
    const withTags = mountBar()
    expect(withTags.findAll('.meridian-event-tag-bar')).toHaveLength(0)
    const badges = withTags.findAll('[data-slot="badge"]')
    expect(badges).toHaveLength(2)
    expect(badges[0]?.attributes('style')).toContain('255, 136, 0')
    withTags.unmount()

    const colorless = mountBar({
      tags: ['plain'],
      tagColorMap: { plain: null },
      tagColors: [],
    })
    const outline = colorless.get('[data-slot="badge"]')
    expect(outline.classes().join(' ')).toMatch(/border/)
    colorless.unmount()
  })

  it('纵向空间不足时短条只显示标题', () => {
    const short = mountBar({ isShort: true })
    expect(short.findAll('[data-slot="badge"]')).toHaveLength(0)
    expect(short.find('time').exists()).toBe(false)
    expect(short.get('[data-calendar-event-title]').text()).toBe('Standup')
    short.unmount()
  })

  it('进行中显示静点，全天或已完成不显示', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-08-21T01:30:00.000Z'))
    const live = mountBar()
    expect(live.find('[data-testid="event-live"]').exists()).toBe(true)
    live.unmount()

    const allDay = mountBar({ allDay: true })
    expect(allDay.find('[data-testid="event-live"]').exists()).toBe(false)
    allDay.unmount()

    const done = mountBar({ completed: true })
    expect(done.find('[data-testid="event-live"]').exists()).toBe(false)
    done.unmount()
  })

  it('待办左条用虚线类并显示方框勾选图标', () => {
    const wrapper = mountBar({ kind: 'task' })
    expect(wrapper.get('.meridian-event-bar').classes()).toContain('meridian-event-bar-task')
    expect(wrapper.get('.meridian-event-bar').classes()).not.toContain(
      'meridian-event-bar-readonly',
    )
    expect(wrapper.find('svg.lucide-square-check').exists()).toBe(true)
    wrapper.unmount()
  })

  it('只有开始或截止时间的待办只显示单行标题和对应横线', () => {
    for (const role of ['start', 'end'] as const) {
      const wrapper = mountBar({ kind: 'task', taskTimeRole: role })

      expect(wrapper.find('time').exists()).toBe(false)
      expect(wrapper.find('[data-slot="badge"]').exists()).toBe(false)
      expect(wrapper.get('[data-calendar-event-title]').classes()).toContain('line-clamp-1')
      expect(wrapper.find(`[data-testid="task-time-edge-${role}"]`).exists()).toBe(true)
      expect(wrapper.find('[data-testid="task-time-edge-start"]').exists()).toBe(role === 'start')
      expect(wrapper.find('[data-testid="task-time-edge-end"]').exists()).toBe(role === 'end')

      wrapper.unmount()
    }
  })

  it('标题加粗，已完成代办整行删除线', () => {
    const wrapper = mountBar()
    const titleSpan = wrapper.get('[data-calendar-event-title]')
    expect(titleSpan.classes()).toContain('font-medium')
    wrapper.unmount()

    const done = mountBar({ completed: true, kind: 'task' })
    const container = done.get('.relative.flex')
    expect(container.classes().join(' ')).toContain('line-through')
    done.unmount()

    const normal = mountBar({ completed: false })
    const normalContainer = normal.get('.relative.flex')
    expect(normalContainer.classes().join(' ')).not.toContain('line-through')
    normal.unmount()
  })

  it('覆盖标记与隐藏降透明度，不走取消删除线', () => {
    const overlay = mountBar({ overlay: 'patch' })
    expect(overlay.get('.relative.flex').classes()).toContain('meridian-event-overlay')
    expect(overlay.get('.relative.flex').classes()).not.toContain('line-through')
    overlay.unmount()

    const hidden = mountBar({ overlay: 'hide', overlayHidden: true })
    expect(hidden.get('.relative.flex').classes()).toContain('meridian-event-overlay-hidden')
    expect(hidden.get('.relative.flex').classes()).not.toContain('line-through')
    expect(hidden.get('.relative.flex').classes()).not.toContain('meridian-event-overlay')
    hidden.unmount()

    const theme = readFileSync(
      resolve(dirname(fileURLToPath(import.meta.url)), '../../../styles/fullcalendar-theme.css'),
      'utf8',
    )
    const overlayBlock = theme.match(/\.meridian-event-overlay\s*\{[^}]*\}/)?.[0] ?? ''
    const hiddenBlock = theme.match(/\.meridian-event-overlay-hidden\s*\{[^}]*\}/)?.[0] ?? ''
    expect(overlayBlock).not.toMatch(/opacity/)
    expect(hiddenBlock).toMatch(/opacity:\s*0\.32/)

    const cancelled = mountBar({ cancelled: true, status: 'CANCELLED' })
    expect(cancelled.get('.relative.flex').classes()).toContain('line-through')
    expect(cancelled.get('.relative.flex').classes()).not.toContain('meridian-event-overlay-hidden')
    cancelled.unmount()
  })

  it('只读锁在标题之前，不在时间/标签下方', () => {
    const week = mountBar({ readOnly: true })
    const lock = week.get('[data-testid="event-readonly-lock"]')
    const titleRow = week.get('[data-calendar-event-title]').element.parentElement
    expect(titleRow).toBeTruthy()
    expect(titleRow!.querySelector('[data-testid="event-readonly-lock"]')).not.toBeNull()
    expect(lock.classes()).toContain('size-3')
    expect(week.find('svg.lucide-lock').exists()).toBe(true)
    expect(week.find('svg.lucide-lock-open').exists()).toBe(false)
    // 底部图标行不应再挂 Lock
    const afterTags = week.findAll('span.flex.items-center.gap-1')
    for (const row of afterTags) {
      if (row.find('[data-testid="event-readonly-lock"]').exists()) {
        expect(row.text()).toContain('Standup')
      }
    }
    week.unmount()

    const month = mountBar({ readOnly: true, viewType: 'dayGridMonth' })
    expect(month.find('[data-testid="event-readonly-lock"]').exists()).toBe(false)
    month.unmount()
  })

  it('只读且有覆盖时用开锁', () => {
    for (const over of [
      { overlay: 'patch' as const },
      { overlay: 'add' as const },
      { overlay: 'hide' as const },
      { overlayHidden: true },
    ]) {
      const wrapper = mountBar({ readOnly: true, ...over })
      expect(wrapper.find('svg.lucide-lock-open').exists()).toBe(true)
      expect(wrapper.find('svg.lucide-lock').exists()).toBe(false)
      expect(
        wrapper.get('[data-testid="event-readonly-lock"]').attributes('aria-label'),
      ).toBeTruthy()
      wrapper.unmount()
    }
  })

  it('拖或缩放时在块外显示起止，松手后不留', () => {
    const idle = mountBar({ isShort: true, timeText: '' })
    expect(idle.find('[data-testid="event-drag-start"]').exists()).toBe(false)
    expect(idle.get('.relative.flex').classes()).toContain('overflow-hidden')
    idle.unmount()

    const drag = mountBar({
      isMirror: true,
      isShort: true,
      timeText: '',
      startStr: '2026-08-21T01:00:00.000Z',
      endStr: '2026-08-21T02:00:00.000Z',
    })
    expect(drag.get('.relative.flex').classes()).toContain('overflow-visible')
    const start = drag.get('[data-testid="event-drag-start"]')
    const end = drag.get('[data-testid="event-drag-end"]')
    expect(start.text()).toBe('09:00')
    expect(end.text()).toBe('10:00')
    expect(start.classes().join(' ')).toMatch(/bottom-full/)
    expect(end.classes().join(' ')).toMatch(/top-full/)
    drag.unmount()

    const allDay = mountBar({
      allDay: true,
      isDragging: true,
      startStr: '2026-08-21',
      endStr: '2026-08-22',
    })
    expect(allDay.get('[data-testid="event-drag-start"]').text()).toBe('8月21日')
    expect(allDay.get('[data-testid="event-drag-end"]').text()).toBe('8月21日')
    expect(allDay.get('[data-testid="event-drag-start"]').classes().join(' ')).toMatch(/right-full/)
    expect(allDay.get('[data-testid="event-drag-end"]').classes().join(' ')).toMatch(/left-full/)
    allDay.unmount()
  })
})
