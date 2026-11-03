import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  fetchAdminJobQueueItem,
  fetchAdminJobRun,
  fetchAdminJobs,
  type AdminJobQueueItemOut,
  type AdminJobRunOut,
  type AdminJobsOut,
} from '@/api/admin'
import JobsPanel from '@/components/admin/JobsPanel.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/admin', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/admin')>()
  return {
    ...actual,
    fetchAdminJobs: vi.fn(),
    fetchAdminJobRun: vi.fn(),
    fetchAdminJobQueueItem: vi.fn(),
  }
})

const fetchJobs = vi.mocked(fetchAdminJobs)
const fetchRun = vi.mocked(fetchAdminJobRun)
const fetchQueue = vi.mocked(fetchAdminJobQueueItem)

function queueItem(over: Partial<AdminJobQueueItemOut> = {}): AdminJobQueueItemOut {
  return {
    id: 7,
    job_name: 'system.reindex',
    state: 'failed',
    payload: { collection_id: 3 },
    dedupe_key: null,
    after_queue_id: null,
    priority: 0,
    run_after: '2026-08-19T01:00:00.000Z',
    attempts: 1,
    max_attempts: 3,
    locked_by: null,
    locked_at: null,
    cancel_requested_at: null,
    waiting_reason: null,
    last_error: 'boom',
    enqueued_by: null,
    created_at: '2026-08-19T01:00:00.000Z',
    updated_at: '2026-08-19T01:00:01.000Z',
    ...over,
  }
}

function runItem(over: Partial<AdminJobRunOut> = {}): AdminJobRunOut {
  return {
    id: 11,
    job_name: 'system.reindex',
    queue_id: 7,
    trigger: 'manual',
    status: 'failed',
    attempt: 1,
    started_at: '2026-08-19T01:00:00.000Z',
    finished_at: '2026-08-19T01:00:02.000Z',
    duration_ms: 2000,
    heartbeat_at: '2026-08-19T01:00:01.000Z',
    progress: { done: 1 },
    checkpoint: { cursor: 'c1' },
    stats: { rows: 4 },
    error: 'trace\nline',
    actor_id: null,
    worker_id: 'w1',
    ...over,
  }
}

function page(over: Partial<AdminJobsOut> = {}): AdminJobsOut {
  return {
    descriptors: [
      {
        name: 'system.reindex',
        title: 'Reindex',
        description: 'Rebuild search index',
        hidden: false,
        resumable: true,
        default_cron: null,
        default_interval_seconds: null,
        timeout_seconds: 3600,
        max_attempts: 3,
        parallel: true,
        max_concurrent_runs: 1,
        after: null,
        after_condition: 'always',
        enabled: true,
        last_run: null,
        next_run_at: null,
      },
    ],
    queue_counts: { pending: 0, waiting: 0, running: 0, done: 0, failed: 1, cancelled: 0 },
    items: [queueItem()],
    next_cursor: 'q2',
    runs: { items: [runItem()], next_cursor: 'r2' },
    ...over,
  }
}

describe('JobsPanel', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchJobs.mockReset()
    fetchRun.mockReset()
    fetchQueue.mockReset()
  })

  it('加载更多时保留当前筛选（含 include_hidden）', async () => {
    fetchJobs.mockImplementation(async (query) => {
      if (query?.cursor === 'q2') {
        return page({
          items: [queueItem({ id: 8, last_error: 'second' })],
          next_cursor: null,
          runs: { items: [], next_cursor: null },
        })
      }
      if (query?.runs_cursor === 'r2') {
        return page({
          items: [],
          next_cursor: null,
          runs: { items: [runItem({ id: 12, error: 'run-two' })], next_cursor: null },
        })
      }
      return page()
    })

    const queryClient = createQueryClient()
    const wrapper = mount(JobsPanel, {
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
      },
    })

    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('system.reindex')
      expect(wrapper.text()).toContain('boom')
    })

    const hiddenLabel = wrapper.findAll('label').find((n) => n.text().includes('显示隐藏任务'))
    expect(hiddenLabel).toBeTruthy()
    await hiddenLabel!.find('button[role="checkbox"]').trigger('click')

    await vi.waitFor(() => {
      const last = fetchJobs.mock.calls.at(-1)?.[0]
      expect(last?.include_hidden).toBe(true)
    })

    const loadMoreButtons = wrapper.findAll('button').filter((btn) => btn.text().includes('加载更多'))
    expect(loadMoreButtons.length).toBe(2)
    await loadMoreButtons[0]?.trigger('click')
    await vi.waitFor(() => {
      const last = fetchJobs.mock.calls.at(-1)?.[0]
      expect(last?.cursor).toBe('q2')
      expect(last?.include_hidden).toBe(true)
      expect(wrapper.text()).toContain('second')
    })

    await loadMoreButtons[1]?.trigger('click')
    await vi.waitFor(() => {
      const last = fetchJobs.mock.calls.at(-1)?.[0]
      expect(last?.runs_cursor).toBe('r2')
      expect(last?.include_hidden).toBe(true)
      expect(wrapper.text()).toContain('run-two')
    })

    wrapper.unmount()
  })

  it('点查看会按 id GET 详情', async () => {
    fetchJobs.mockResolvedValue(
      page({ next_cursor: null, runs: { items: [runItem()], next_cursor: null } }),
    )
    fetchQueue.mockResolvedValue(queueItem({ last_error: 'full queue error\npath=/tmp/x' }))
    fetchRun.mockResolvedValue(runItem({ error: 'full run error\npath=/tmp/y' }))

    const queryClient = createQueryClient()
    const wrapper = mount(JobsPanel, {
      attachTo: document.body,
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
      },
    })

    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('查看')
    })

    const viewButtons = wrapper.findAll('button').filter((btn) => btn.text() === '查看')
    expect(viewButtons.length).toBeGreaterThanOrEqual(2)
    await viewButtons[0]?.trigger('click')
    await vi.waitFor(() => {
      expect(fetchQueue).toHaveBeenCalledWith(7, undefined, expect.anything())
    })
    await viewButtons[1]?.trigger('click')
    await vi.waitFor(() => {
      expect(fetchRun).toHaveBeenCalledWith(11, undefined, expect.anything())
    })

    wrapper.unmount()
  })
})
