import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import { queryKeys } from '@/api/queryKeys'
import type { Tag } from '@/api/tags'
import type { TaskOccurrenceOut } from '@/api/tasks'
import TaskRow from '@/components/tasks/TaskRow.vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import { createQueryClient } from '@/lib/query'

function task(overrides: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 1,
    uid: 'u',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-01T00:00:00+00:00',
    instance_end: '2026-08-02T00:00:00+00:00',
    summary: 'A very long overdue title that should truncate',
    status: 'NEEDS-ACTION',
    tags: ['work', 'home'],
    etag: '"e"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: true,
    due: '2026-08-01T00:00:00+00:00',
    priority: 1,
    percent_complete: 0,
    collection_name: 'Cal',
    collection_color: null,
    undated: false,
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

function catalogTag(name: string, color: string | null): Tag {
  return { name, display_name: name, color, counts: { event: 0, task: 1, contact: 0 } }
}

function mountRow(
  item: TaskOccurrenceOut,
  extras: { selected?: boolean; sourceReadonly?: boolean } = {},
  tags: Tag[] = [],
): VueWrapper {
  const queryClient = createQueryClient()
  queryClient.setQueryData(queryKeys.tags.all, { items: tags, next_cursor: null })
  const now = new Date(2026, 7, 19, 12, 0, 0)
  const sourceReadonly = extras.sourceReadonly === true
  return mount(
    {
      components: { TaskRow, TooltipProvider },
      setup: () => ({ item, selected: extras.selected, now, sourceReadonly }),
      template: `
        <TooltipProvider :delay-duration="0">
          <TaskRow
            :item="item"
            :source-readonly="sourceReadonly"
            :can-overlay-edit="true"
            :now="now"
            :selected="selected"
          />
        </TooltipProvider>
      `,
    },
    {
      global: {
        plugins: [createPinia(), [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    },
  )
}

describe('TaskRow', () => {
  it('逾期高优先级行有警告色、标签芯片、title 和铃铛名称', () => {
    const item = task()
    const wrapper = mountRow(item, { selected: true })
    const row = wrapper.get('li')
    expect(row.attributes('aria-current')).toBe('true')
    expect(row.classes().join(' ')).toContain('bg-warning/15')
    expect(row.classes().join(' ')).toContain('ring-brand')
    const checkbox = wrapper.get('[data-slot="checkbox"]')
    expect(checkbox.classes().join(' ')).toContain('border-warning')
    expect(checkbox.classes().join(' ')).toContain('bg-surface')
    expect(wrapper.text()).toContain('高')
    expect(wrapper.text()).toContain('#work')
    expect(wrapper.findAll('[data-slot="badge"]')).toHaveLength(2)
    expect(wrapper.get('span.truncate').attributes('title')).toBe(item.summary)
    expect(wrapper.get('svg').attributes('aria-label') || wrapper.html()).toContain('提醒')
    wrapper.unmount()
  })

  it('有色标签用芯片、没色用 outline', () => {
    const wrapper = mountRow(task(), {}, [catalogTag('work', '#ff8800'), catalogTag('home', null)])
    const work = wrapper.findAll('[data-slot="badge"]').find((node) => node.text() === '#work')
    const home = wrapper.findAll('[data-slot="badge"]').find((node) => node.text() === '#home')
    if (!work || !home) throw new Error('未找到标签节点')
    expect(work.attributes('style')).toContain('255, 136, 0')
    expect(home.classes().join(' ')).toMatch(/border/)
    expect(home.attributes('style') ?? '').not.toContain('color:')
    wrapper.unmount()
  })

  it('悬停浮窗包含标题、到期、日历、标签、优先级和状态', async () => {
    const wrapper = mountRow(task())
    await wrapper.get('[data-slot="follow-cursor-info"]').trigger('mousemove')
    await flushPromises()
    const tooltip = document.body.querySelector('[data-slot="follow-cursor-content"]')
    expect(tooltip?.textContent).toContain('A very long overdue title that should truncate')
    expect(tooltip?.textContent).toContain('截止日期')
    expect(tooltip?.textContent).toContain('Cal')
    expect(tooltip?.textContent).toContain('#work')
    expect(tooltip?.textContent).toContain('#home')
    expect(tooltip?.textContent).toContain('高')
    wrapper.unmount()
  })

  it('源只读仍显示锁和 Checkbox，勾选会 emit toggle', async () => {
    const queryClient = createQueryClient()
    queryClient.setQueryData(queryKeys.tags.all, { items: [], next_cursor: null })
    const now = new Date(2026, 7, 19, 12, 0, 0)
    const item = task()
    const mounted = mount(
      {
        components: { TaskRow, TooltipProvider },
        setup: () => ({ item, now }),
        template: `
          <TooltipProvider :delay-duration="0">
            <TaskRow
              :item="item"
              :source-readonly="true"
              :can-overlay-edit="true"
              :now="now"
            />
          </TooltipProvider>
        `,
      },
      {
        global: {
          plugins: [createPinia(), [VueQueryPlugin, { queryClient }]],
          stubs: { teleport: false },
        },
      },
    )
    expect(mounted.find('[data-testid="task-readonly-lock"]').exists()).toBe(true)
    expect(mounted.find('svg.lucide-lock').exists()).toBe(true)
    expect(mounted.find('svg.lucide-lock-open').exists()).toBe(false)
    expect(mounted.find('[role="checkbox"]').exists()).toBe(true)
    await mounted.get('[role="checkbox"]').trigger('click')
    expect(mounted.findComponent(TaskRow).emitted('toggle')?.[0]).toEqual([true])
    mounted.unmount()
  })

  it('源只读且有覆盖时用开锁', () => {
    for (const over of [
      { overlay: 'patch' as const },
      { overlay: 'add' as const },
      { overlay: 'hide' as const, overlay_hidden: true },
      { overlay_hidden: true },
    ]) {
      const wrapper = mountRow(task(over), { sourceReadonly: true })
      expect(wrapper.find('svg.lucide-lock-open').exists()).toBe(true)
      expect(wrapper.find('svg.lucide-lock').exists()).toBe(false)
      wrapper.unmount()
    }
  })

  it('覆盖隐藏行浅色，标题不加删除线', () => {
    const wrapper = mountRow(task({ overlay_hidden: true, overlay: 'hide' }))
    expect(wrapper.get('li').classes().join(' ')).toContain('opacity-30')
    expect(wrapper.get('span.truncate').classes().join(' ')).not.toContain('line-through')
    wrapper.unmount()
  })
})
