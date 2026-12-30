import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import type { EventOccurrenceOut } from '@/api/events'
import type { TaskOccurrenceOut } from '@/api/tasks'
import type { TimeRecordOut } from '@/api/time'
import {
  plannedItems,
  layoutLane,
  trackGeometry,
  hour,
  groupDays,
  overlapMs,
  recordLink,
} from '../timeTracks'
import { useUiStore } from '@/stores/ui'
import TimeTimeline from '@/components/time/TimeTimeline.vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import { createQueryClient } from '@/lib/query'

function eventOcc(over: Partial<EventOccurrenceOut> = {}): EventOccurrenceOut {
  return {
    id: 9,
    uid: 'evt-9',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-23T01:00:00.000Z',
    instance_end: '2026-08-23T02:00:00.000Z',
    summary: 'Standup',
    status: 'CONFIRMED',
    tags: ['work'],
    etag: '"e1"',
    location: null,
    time_type: 'zoned',
    is_all_day: false,
    tzid: 'UTC',
    is_recurring: false,
    has_alarms: false,
    due: null,
    priority: null,
    percent_complete: null,
    collection_name: 'Work',
    collection_color: '#336699',
    overlay: 'none',
    overlay_hidden: false,
    ...over,
  }
}

function taskOcc(over: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 3,
    uid: 'task-3',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-23T03:00:00.000Z',
    instance_end: '2026-08-23T04:00:00.000Z',
    summary: 'Write report',
    status: 'CONFIRMED',
    tags: ['focus'],
    etag: '"t1"',
    location: null,
    time_type: 'zoned',
    is_all_day: false,
    tzid: 'UTC',
    is_recurring: false,
    has_alarms: false,
    due: null,
    priority: null,
    percent_complete: null,
    collection_name: 'Work',
    collection_color: '#336699',
    undated: false,
    overlay: 'none',
    overlay_hidden: false,
    ...over,
  }
}

function record(over: Partial<TimeRecordOut> = {}): TimeRecordOut {
  return {
    id: 1,
    description: 'Standup #work',
    started_at: '2026-08-23T01:00:00.000Z',
    ended_at: '2026-08-23T02:00:00.000Z',
    linked_resource_id: 9,
    linked_component_type: 'VEVENT',
    linked_summary: 'Standup',
    planned_end_at: null,
    goal_polarity: null,
    target_ended_at: null,
    reminded_at: null,
    overrun_reminded_at: null,
    created_at: '2026-08-23T01:00:00.000Z',
    updated_at: '2026-08-23T02:00:00.000Z',
    ...over,
  }
}

function mountTimeline(props: Record<string, unknown> = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const dayStarts = (props.dayStarts as number[] | undefined) ?? [
    Date.parse('2026-08-23T00:00:00.000Z'),
  ]
  return mount(
    {
      components: { TimeTimeline, TooltipProvider },
      setup: () => ({
        dayStarts,
        plannedItems,
        records: [record()],
        events: [eventOcc()],
        tasks: [taskOcc()],
        isToday: false,
        ready: false,
        selectedId: null as number | null,
        draft: null as { started_at: string; ended_at: string | null } | null,
        ...props,
      }),
      template: `
        <TooltipProvider :delay-duration="0">
          <TimeTimeline
            :day-starts="dayStarts"
            :records="records"
            :plans="plannedItems(events,tasks)"
            :ready="ready"
            :selected-id="selectedId"
            :draft="draft"
          />
        </TooltipProvider>
      `,
    },
    {
      global: {
        plugins: [pinia, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    },
  )
}

describe('TimeTimeline', () => {
  it('空白处反拖按偏好吸附，取消和轻微移动不生成补录草稿', async () => {
    const wrapper = mountTimeline({ ready: true, dayStarts: [Date.parse('2020-05-01T00:00:00Z')] })
    Object.defineProperty(wrapper.get('[data-testid="time-scroll"]').element, 'scrollTo', {
      value: () => {},
    })
    const lane = wrapper.get('[data-testid="actual"]')
    Object.defineProperty(lane.element, 'setPointerCapture', { value: () => {} })
    async function pointer(type: string, clientY = 0) {
      const event = new MouseEvent(type, { bubbles: true, clientY })
      lane.element.dispatchEvent(
        Object.assign(event, { pointerId: 1, pointerType: 'mouse', isPrimary: true }),
      )
      await nextTick()
    }
    const timeline = wrapper.getComponent(TimeTimeline)
    useUiStore().setCalendarSnapMinutes(15)
    await pointer('pointerdown', 148)
    await pointer('pointermove', 69)
    expect(lane.element.parentElement?.textContent).toContain('01:00 – 02:00')
    await pointer('pointercancel')
    await pointer('pointerup', 69)
    await pointer('pointerdown', 80)
    await pointer('pointerup', 83)
    expect(timeline.emitted('create')).toBeUndefined()
    await pointer('pointerdown', 148)
    await pointer('pointerup', 69)
    expect(timeline.emitted('create')).toEqual([
      ['2020-05-01T01:00:00.000Z', '2020-05-01T02:00:00.000Z'],
    ])
    wrapper.unmount()
  })

  it('后一个起点仅晚一分钟时，前两条连接仍有各自的宽度', () => {
    const items = [
      [0, 60],
      [0, 120],
      [1, 30],
    ].map(([start, end], i) => ({
      id: String(i),
      title: '',
      tags: [],
      start: (start! * hour) / 60,
      end: (end! * hour) / 60,
    }))
    const { blocks } = layoutLane(items, 0, 24 * hour)
    for (const [i, b] of blocks.entries()) {
      expect(b.anchorStart).toBeGreaterThanOrEqual(b.top)
      expect(b.anchorEnd).toBeGreaterThan(b.anchorStart)
      expect(b.anchorEnd).toBeLessThanOrEqual(b.top + b.height)
      if (i) expect(b.anchorStart).toBeGreaterThan(blocks[i - 1]!.anchorEnd)
    }
  })
  it('同起点和嵌套条按卡片次序连接，实体条仍按真实时间独立分列', () => {
    const items = [
      [0, 180],
      [0, 45],
      [1, 30],
      [2, 10],
      [180, 183],
    ].map(([start, end], i) => ({
      id: String(i),
      title: '',
      tags: [],
      start: (start! * hour) / 60,
      end: (end! * hour) / 60,
    }))
    const { blocks } = layoutLane(items, 0, 24 * hour)
    for (const [i, b] of blocks.entries()) {
      expect(b.anchorStart).toBeGreaterThanOrEqual(b.top)
      expect(b.anchorEnd).toBeGreaterThan(b.anchorStart)
      expect(b.anchorEnd).toBeLessThanOrEqual(b.top + b.height)
      if (i > 0) expect(b.anchorStart).toBeGreaterThan(blocks[i - 1]!.anchorEnd)
    }
    for (const lane of [162, 385]) {
      const geom = blocks
        .slice(0, 4)
        .map((b) => trackGeometry(b, lane))
        .sort((a, b) => a.left - b.left)
      for (const [i, g] of geom.entries()) {
        if (i) expect(g.left).toBeGreaterThan(geom[i - 1]!.left + geom[i - 1]!.width)
        expect(g.left + g.width).toBeLessThan(g.card)
        expect(g.card).toBeLessThan(lane / 3)
      }
    }
    const short = blocks.at(-1)!
    expect(short.column).toBe(0)
    expect(short.columns).toBe(1)
    expect(short.anchorEnd - short.anchorStart).toBeCloseTo(3.6)
  })
  it('时间条与文字卡共用选中和右键操作，过渡层不增加焦点', async () => {
    const wrapper = mountTimeline()
    await flushPromises()
    const track = wrapper.get('[data-testid="actual"]')
    await track.get('rect').trigger('click')
    await track.get('button').trigger('click')
    await track.get('rect').trigger('contextmenu')
    const child = wrapper.getComponent(TimeTimeline)
    expect(child.emitted('select')).toHaveLength(2)
    expect(child.emitted('context')).toHaveLength(1)
    expect(track.get('.band').attributes('aria-hidden')).toBe('true')
    wrapper.unmount()
  })
  it('短段按真实时间独立布局，标签不重叠，午夜裁剪不重计', () => {
    const items = [
      { id: 'a', title: 'a', tags: [], start: -hour, end: hour / 60 },
      { id: 'b', title: 'b', tags: [], start: hour / 30, end: hour / 20 },
    ]
    const { blocks } = layoutLane(items, 0, 23 * hour)
    expect(blocks[0]!.height).toBeCloseTo(1.2)
    expect(blocks[1]!.top).toBeCloseTo(2.4)
    expect(blocks[1]!.label).toBeGreaterThan(blocks[0]!.size)
    expect(layoutLane(items, -25 * hour, 0).blocks[0]!.height).toBe(72)
    expect(layoutLane([], 0, 23 * hour).height).toBeCloseTo(23 * 72)
  })
  it('25 小时日的两段跨日记录只按各自交集求和', () => {
    const row = { id: 'x', title: 'x', tags: [], start: 24 * hour, end: 26 * hour }
    expect(groupDays([0, 25 * hour, 49 * hour], [row]).map((day) => day.length)).toEqual([1, 1, 0])
    expect(overlapMs(row.start, row.end, 0, 25 * hour)).toBe(hour)
    expect(overlapMs(row.start, row.end, 0, 49 * hour)).toBe(2 * hour)
  })
  it('资源类型也必须匹配，删除和隐藏的来源不能关联', () => {
    expect(recordLink(record({ linked_component_type: 'VTODO' }))).not.toBe(
      plannedItems([eventOcc()], [])[0]?.link,
    )
    expect(recordLink(record({ linked_resource_id: null }))).toBeUndefined()
    expect(plannedItems([eventOcc({ overlay_hidden: true })], [])).toEqual([])
  })
  it('重复系列不生成实例关联', () => {
    expect(plannedItems([eventOcc({ is_recurring: true })], [])[0]?.link).toBeUndefined()
    expect(plannedItems([], [taskOcc()])[0]?.link).toBe('VTODO:3')
  })

  it('计划和实际在同一滚动区内分轨展示', async () => {
    const wrapper = mountTimeline()
    await flushPromises()
    expect(wrapper.find('[data-testid="planned"] button').exists()).toBe(true)
    expect(wrapper.find('[data-testid="actual"] button').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-axis-0"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-planned"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-axis-0"] button').exists()).toBe(true)

    wrapper.unmount()
  })

  it('选中记录联动整组，进行中带 live 点', async () => {
    const wrapper = mountTimeline({
      records: [record({ id: 7, ended_at: null })],
      selectedId: 7,
    })
    await flushPromises()
    const block = wrapper.find('[data-testid="time-actual"]')
    expect(block.attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('[data-bar="actual:7"]').element.closest('.entry')).toBe(
      block.element.parentElement,
    )
    expect(block.element.parentElement?.classList.contains('is-active')).toBe(true)
    expect(wrapper.find('[data-testid="time-live"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('编辑草稿在轴上可见', async () => {
    const wrapper = mountTimeline({
      records: [],
      events: [],
      tasks: [],
      draft: {
        started_at: '2026-08-23T05:00:00.000Z',
        ended_at: '2026-08-23T06:00:00.000Z',
      },
    })
    await flushPromises()
    expect(wrapper.find('[data-testid="time-draft"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('周视图共用纵轴，视口外日期留占位', async () => {
    const dayStarts = Array.from({ length: 7 }, (_, index) =>
      Date.parse(`2026-08-${String(17 + index).padStart(2, '0')}T00:00:00.000Z`),
    )
    const wrapper = mountTimeline({
      dayStarts,
      records: [
        record({
          id: 1,
          started_at: '2026-08-17T01:00:00.000Z',
          ended_at: '2026-08-17T02:00:00.000Z',
        }),
        record({
          id: 2,
          started_at: '2026-08-19T03:00:00.000Z',
          ended_at: '2026-08-19T04:00:00.000Z',
        }),
      ],
      events: [],
      tasks: [],
    })
    await flushPromises()
    expect(wrapper.find('[data-testid="time-axis-0"] button').exists()).toBe(true)
    expect(wrapper.findAll('[data-testid^="time-axis-"]').length).toBeLessThan(7)
    expect(wrapper.find('[data-testid="time-scroll"] > div').attributes('style')).toContain(
      String(7 * (24 * 72 + 34)),
    )
    wrapper.unmount()
  })

  it('跨天记录在账号日界裁剪', async () => {
    const dayStarts = [
      Date.parse('2026-08-23T00:00:00.000Z'),
      Date.parse('2026-08-24T00:00:00.000Z'),
    ]
    const wrapper = mountTimeline({
      dayStarts,
      records: [
        record({
          id: 11,
          started_at: '2026-08-23T22:00:00.000Z',
          ended_at: '2026-08-24T02:00:00.000Z',
        }),
      ],
      events: [],
      tasks: [],
    })
    await flushPromises()
    expect(wrapper.find('[data-testid="time-axis-0"] button').exists()).toBe(true)
    expect(wrapper.get('[data-testid="time-axis-0"] button').text()).toContain('24:00')
    wrapper.unmount()
  })
})
