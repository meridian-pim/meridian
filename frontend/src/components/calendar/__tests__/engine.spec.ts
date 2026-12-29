import { VueQueryPlugin } from '@tanstack/vue-query'
import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createI18n } from 'vue-i18n'

import CalendarEngine from '@/components/calendar/CalendarEngine.vue'
import { createQueryClient } from '@/lib/query'
import { clampEventColor, clampOklch, fallbackEventColor, srgbToOklch } from '../eventColor'
import { formatYmdInZone } from '../date'
import { fromFcView, toFcView } from '../views'

afterEach(() => {
  vi.unstubAllGlobals()
})

const { mountedFullCalendarOptions, controllerMock } = vi.hoisted(() => ({
  mountedFullCalendarOptions: { value: null as Record<string, unknown> | null },
  controllerMock: {
    view: null as { type: string } | null,
    getDate: vi.fn(() => null),
    changeView: vi.fn(),
    gotoDate: vi.fn(),
    today: vi.fn(),
    prev: vi.fn(),
    next: vi.fn(),
  },
}))

vi.mock('@fullcalendar/vue3', async () => {
  const { defineComponent, h } = await import('vue')
  return {
    default: defineComponent({
      name: 'FullCalendarMock',
      props: { options: { type: Object, required: true } },
      setup(props) {
        mountedFullCalendarOptions.value = props.options as Record<string, unknown>
        return () => h('div', { 'data-testid': 'fullcalendar-stub' })
      },
    }),
    useCalendarController: () => controllerMock,
  }
})

function mountCalendarEngine(overlapMode: 'overlay' | 'separate' | 'readable') {
  mountedFullCalendarOptions.value = null
  const queryClient = createQueryClient()
  queryClient.setDefaultOptions({ queries: { enabled: false } })
  const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': {} } })
  return mount(CalendarEngine, {
    props: { timeZone: 'UTC', overlapMode },
    global: {
      plugins: [createPinia(), i18n, [VueQueryPlugin, { queryClient }]],
    },
  })
}

function fullCalendarOptions(): Record<string, unknown> {
  if (!mountedFullCalendarOptions.value) throw new Error('FullCalendar stub 未挂载')
  return mountedFullCalendarOptions.value
}

function appendTimedEvent(
  calendar: HTMLElement,
  eventDidMount: (info: never) => void,
  options: {
    id: string
    start: string
    end: string
    level: number
    kind?: 'time' | 'event'
    titleWidth: number
    availableWidth: number
    titleRect: DOMRect
    eventRect: DOMRect
  },
): HTMLElement {
  let column = calendar.querySelector<HTMLElement>('[data-date="2026-10-28"]')
  if (!column) {
    column = document.createElement('div')
    column.dataset.date = '2026-10-28'
    calendar.append(column)
  }

  const wrapper = document.createElement('div')
  wrapper.style.insetInlineStart = '0%'
  wrapper.style.insetInlineEnd = '50%'
  wrapper.style.marginInlineEnd = '20px'
  const eventEl = document.createElement('a')
  eventEl.className = 'meridian-event'
  const title = document.createElement('span')
  title.dataset.calendarEventTitle = ''
  Object.defineProperties(title, {
    scrollWidth: { configurable: true, get: () => options.titleWidth },
    clientWidth: { configurable: true, get: () => options.availableWidth },
    getBoundingClientRect: { configurable: true, value: () => options.titleRect },
  })
  Object.defineProperty(eventEl, 'getBoundingClientRect', {
    configurable: true,
    value: () => options.eventRect,
  })
  eventEl.append(title)
  wrapper.append(eventEl)
  column.append(wrapper)

  eventDidMount({
    el: eventEl,
    event: {
      id: options.id,
      title: options.id,
      start: new Date(options.start),
      end: new Date(options.end),
      allDay: false,
      extendedProps: { kind: options.kind },
    },
    view: { type: 'timeGridWeek' },
    isMirror: false,
    level: options.level,
    color: '',
  } as never)

  return wrapper
}

function rect(left: number, top: number, right: number, bottom: number): DOMRect {
  return { left, top, right, bottom, width: right - left, height: bottom - top } as DOMRect
}

function stubAnimationFrames(): FrameRequestCallback[] {
  const callbacks: FrameRequestCallback[] = []
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
    callbacks.push(callback)
    return callbacks.length
  })
  vi.stubGlobal('cancelAnimationFrame', () => undefined)
  return callbacks
}

describe('toFcView / fromFcView', () => {
  it('maps product views onto FullCalendar view types', () => {
    expect(toFcView('month')).toBe('dayGridMonth')
    expect(toFcView('week')).toBe('timeGridWeek')
    expect(toFcView('day')).toBe('timeGridDay')
    expect(toFcView('agenda')).toBe('listWeek')
  })

  it('maps FullCalendar types back, defaulting unknown to week', () => {
    expect(fromFcView('dayGridMonth')).toBe('month')
    expect(fromFcView('timeGridWeek')).toBe('week')
    expect(fromFcView('listDay')).toBe('agenda')
    expect(fromFcView('unknown')).toBe('week')
  })
})

describe('clampEventColor', () => {
  it('keeps hue and clamps light-theme L/C for a neon hex', () => {
    const neon = srgbToOklch(0, 255, 0)
    const clamped = clampOklch(neon, 'light')
    expect(clamped.h).toBeGreaterThan(120)
    expect(clamped.h).toBeLessThan(160)
    expect(clamped.l).toBeGreaterThanOrEqual(0.45)
    expect(clamped.l).toBeLessThanOrEqual(0.62)
    expect(clamped.c).toBeLessThanOrEqual(0.16)
    expect(clampEventColor('#00ff00', 'light')).toMatch(/^oklch\(/)
  })

  it('raises L into the dark-theme band', () => {
    const navy = clampOklch(srgbToOklch(0, 0, 80), 'dark')
    expect(navy.l).toBeGreaterThanOrEqual(0.62)
    expect(navy.l).toBeLessThanOrEqual(0.78)
    expect(navy.c).toBeLessThanOrEqual(0.14)
  })

  it('gives a stable fallback colour for the same calendar id', () => {
    expect(fallbackEventColor('col-1', 'light')).toBe(fallbackEventColor('col-1', 'light'))
    expect(fallbackEventColor('col-1', 'light')).not.toBe(fallbackEventColor('col-2', 'light'))
  })
})

describe('formatYmdInZone', () => {
  it('formats a UTC instant as the Shanghai calendar date', () => {
    expect(formatYmdInZone(new Date('2026-08-19T16:30:00.000Z'), 'Asia/Shanghai')).toBe(
      '2026-08-20',
    )
    expect(formatYmdInZone(new Date('2026-08-19T01:00:00.000Z'), 'Asia/Shanghai')).toBe(
      '2026-08-19',
    )
  })
})

describe('CalendarEngine overlap mode options', () => {
  it('缩放使用 FullCalendar 7 的时间轴表头间隔', () => {
    const wrapper = mountCalendarEngine('overlay')
    expect(fullCalendarOptions().slotHeaderInterval).toBeTruthy()
    expect(fullCalendarOptions()).not.toHaveProperty('slotLabelInterval')
    wrapper.unmount()
  })

  it('overlay explicitly enables native event overlap', () => {
    const wrapper = mountCalendarEngine('overlay')
    const options = fullCalendarOptions() as {
      slotEventOverlap?: boolean
    }
    expect(options.slotEventOverlap).toBe(true)
    wrapper.unmount()
  })

  it('separate explicitly disables native event overlap', () => {
    const wrapper = mountCalendarEngine('separate')
    const options = fullCalendarOptions() as {
      slotEventOverlap?: boolean
    }
    expect(options.slotEventOverlap).toBe(false)
    wrapper.unmount()
  })

  it('keeps native overlap enabled so readable mode can selectively reflow clipped groups', () => {
    const wrapper = mountCalendarEngine('readable')
    const options = fullCalendarOptions() as {
      slotEventOverlap?: boolean
    }
    expect(options.slotEventOverlap).toBe(true)
    wrapper.unmount()
  })

  it('叠加模式只并排混有工时的组，相接的工时复用列', () => {
    const frames = stubAnimationFrames()
    const wrapper = mountCalendarEngine('overlay')
    const { eventDidMount } = fullCalendarOptions() as { eventDidMount: (info: never) => void }
    const calendar = wrapper.get('[data-testid="fullcalendar-stub"]').element as HTMLElement
    function place(id: string, start: string, end: string, level: number) {
      return appendTimedEvent(calendar, eventDidMount, {
        id,
        start: '2026-10-28T' + start + ':00Z',
        end: '2026-10-28T' + end + ':00Z',
        kind: id.startsWith('time:') ? 'time' : 'event',
        level,
        titleWidth: 20,
        availableWidth: 40,
        titleRect: rect(0, 0, 20, 10),
        eventRect: rect(0, 0, 45, 30),
      })
    }
    const plan = place('1', '09:00', '11:30', 0)
    const first = place('time:1', '09:10', '10:00', 1)
    const second = place('time:2', '10:30', '11:20', 1)
    const next = place('time:3', '11:30', '12:00', 0)
    frames.at(-1)?.(0)
    expect(plan.style.insetInlineEnd).toBe('50%')
    expect(first.style.insetInlineStart).toBe('50%')
    expect(second.style.insetInlineStart).toBe('50%')
    expect(next.style.marginInlineEnd).toBe('20px')
    wrapper.unmount()
  })

  it('reflows only overlapping groups whose text is clipped or covered', async () => {
    const callbacks = stubAnimationFrames()
    const wrapper = mountCalendarEngine('readable')
    const options = fullCalendarOptions() as {
      eventDidMount: (info: never) => void
    }
    const calendar = wrapper.get('[data-testid="fullcalendar-stub"]').element as HTMLElement

    const clippedStart = appendTimedEvent(calendar, options.eventDidMount, {
      id: 'clipped-start',
      start: '2026-10-28T09:00:00Z',
      end: '2026-10-28T10:00:00Z',
      level: 0,
      titleWidth: 90,
      availableWidth: 40,
      titleRect: rect(0, 0, 40, 10),
      eventRect: rect(0, 0, 50, 30),
    })
    const clippedEnd = appendTimedEvent(calendar, options.eventDidMount, {
      id: 'clipped-end',
      start: '2026-10-28T09:30:00Z',
      end: '2026-10-28T10:30:00Z',
      level: 1,
      titleWidth: 30,
      availableWidth: 40,
      titleRect: rect(20, 0, 40, 10),
      eventRect: rect(25, 0, 70, 30),
    })
    const coveredStart = appendTimedEvent(calendar, options.eventDidMount, {
      id: 'covered-start',
      start: '2026-10-28T12:00:00Z',
      end: '2026-10-28T13:00:00Z',
      level: 0,
      titleWidth: 35,
      availableWidth: 40,
      titleRect: rect(0, 40, 35, 50),
      eventRect: rect(0, 40, 45, 70),
    })
    const coveredEnd = appendTimedEvent(calendar, options.eventDidMount, {
      id: 'covered-end',
      start: '2026-10-28T12:30:00Z',
      end: '2026-10-28T13:30:00Z',
      level: 1,
      titleWidth: 30,
      availableWidth: 40,
      titleRect: rect(10, 40, 40, 50),
      eventRect: rect(25, 40, 65, 70),
    })
    const clearStart = appendTimedEvent(calendar, options.eventDidMount, {
      id: 'clear-start',
      start: '2026-10-28T15:00:00Z',
      end: '2026-10-28T16:00:00Z',
      level: 0,
      titleWidth: 20,
      availableWidth: 40,
      titleRect: rect(0, 80, 20, 90),
      eventRect: rect(0, 80, 45, 110),
    })
    const clearEnd = appendTimedEvent(calendar, options.eventDidMount, {
      id: 'clear-end',
      start: '2026-10-28T15:30:00Z',
      end: '2026-10-28T16:30:00Z',
      level: 1,
      titleWidth: 30,
      availableWidth: 40,
      titleRect: rect(5, 80, 35, 90),
      eventRect: rect(25, 80, 65, 110),
    })

    callbacks.at(-1)?.(0)

    expect(clippedStart.style.insetInlineEnd).toBe('50%')
    expect(clippedEnd.style.insetInlineStart).toBe('50%')
    expect(coveredStart.style.insetInlineEnd).toBe('50%')
    expect(coveredEnd.style.insetInlineStart).toBe('50%')
    expect(clearStart.style.insetInlineStart).toBe('0%')
    expect(clearEnd.style.insetInlineStart).toBe('0%')
    expect(clearStart.style.marginInlineEnd).toBe('20px')

    await wrapper.setProps({ overlapMode: 'overlay' })
    callbacks.at(-1)?.(0)
    expect(clippedStart.style.insetInlineStart).toBe('0%')
    expect(clippedEnd.style.insetInlineStart).toBe('0%')
    expect(clippedStart.style.marginInlineEnd).toBe('20px')
    wrapper.unmount()
  })
})
