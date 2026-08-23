import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import CalendarEventBar from '@/components/calendar/CalendarEventBar.vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { EventDisplayInfo } from '@fullcalendar/vue3'

function arg(over: {
  title?: string
  allDay?: boolean
  isShort?: boolean
  timeText?: string
  viewType?: string
  start?: Date
  end?: Date | null
  tags?: string[]
  tagColors?: string[]
  calendarName?: string
  status?: string
  cancelled?: boolean
  completed?: boolean
  kind?: 'event' | 'task'
  isDragging?: boolean
  isMirror?: boolean
  isResizing?: boolean
  startStr?: string
  endStr?: string
} = {}): EventDisplayInfo {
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
        readOnly: false,
        cancelled: over.cancelled === true,
        completed: over.completed === true,
        kind: over.kind,
        hasReminder: false,
        tags: over.tags ?? ['work', 'focus', 'home'],
        tagColors: over.tagColors ?? ['#ff8800', '#112233', '#445566'],
        calendarName: over.calendarName ?? 'Personal',
        status: over.status ?? 'CONFIRMED',
      },
    },
  } as EventDisplayInfo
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

  it('周/日非短条写下时间和两个标签，月视图只留标题', () => {
    const week = mountBar()
    expect(week.get('time').text()).toBe('09:00')
    expect(week.text()).toContain('#work')
    expect(week.text()).toContain('#focus')
    expect(week.text()).not.toContain('#home')
    week.unmount()

    const month = mountBar({ viewType: 'dayGridMonth' })
    expect(month.find('time').exists()).toBe(false)
    expect(month.text()).toContain('Standup')
    expect(month.text()).not.toContain('#work')
    month.unmount()
  })

  it('全天不写钟点，有空间仍写标签', () => {
    const wrapper = mountBar({ allDay: true, timeText: '' })
    expect(wrapper.find('time').exists()).toBe(false)
    expect(wrapper.text()).toContain('#work')
    wrapper.unmount()
  })

  it('右侧画全部带色标签竖条，没有则整组不渲染', () => {
    const withTags = mountBar()
    const bars = withTags.findAll('.meridian-event-tag-bar')
    expect(bars).toHaveLength(3)
    expect(bars[0]?.attributes('style')).toContain('255, 136, 0')
    const left = withTags.get('.meridian-event-bar')
    expect(left.element.nextElementSibling?.classList.contains('meridian-event-tag-bar')).toBe(false)
    withTags.unmount()

    const none = mountBar({ tagColors: [] })
    expect(none.findAll('.meridian-event-tag-bar')).toHaveLength(0)
    none.unmount()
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

  it('待办左条用虚线类，不当只读斜纹', () => {
    const wrapper = mountBar({ kind: 'task' })
    expect(wrapper.get('.meridian-event-bar').classes()).toContain('meridian-event-bar-task')
    expect(wrapper.get('.meridian-event-bar').classes()).not.toContain('meridian-event-bar-readonly')
    wrapper.unmount()
  })

  it('拖或缩放时在两端显示起止，松手后不留', () => {
    const idle = mountBar({ isShort: true, timeText: '' })
    expect(idle.find('[data-testid="event-drag-start"]').exists()).toBe(false)
    idle.unmount()

    const drag = mountBar({
      isMirror: true,
      isShort: true,
      timeText: '',
      startStr: '2026-08-21T01:00:00.000Z',
      endStr: '2026-08-21T02:00:00.000Z',
    })
    expect(drag.get('[data-testid="event-drag-start"]').text()).toBe('09:00')
    expect(drag.get('[data-testid="event-drag-end"]').text()).toBe('10:00')
    drag.unmount()

    const allDay = mountBar({
      allDay: true,
      isDragging: true,
      startStr: '2026-08-21',
      endStr: '2026-08-22',
    })
    expect(allDay.get('[data-testid="event-drag-start"]').text()).toBe('8月21日')
    expect(allDay.get('[data-testid="event-drag-end"]').text()).toBe('8月21日')
    allDay.unmount()
  })
})

