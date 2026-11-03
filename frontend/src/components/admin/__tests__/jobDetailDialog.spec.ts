import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  fetchAdminJobQueueItem,
  fetchAdminJobRun,
  type AdminJobQueueItemOut,
  type AdminJobRunOut,
} from '@/api/admin'
import JobDetailDialog from '@/components/admin/JobDetailDialog.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/admin', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/admin')>()
  return {
    ...actual,
    fetchAdminJobRun: vi.fn(),
    fetchAdminJobQueueItem: vi.fn(),
  }
})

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
    last_error: 'full queue error\npath=/tmp/x',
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
    error: 'full run error\npath=/tmp/y',
    actor_id: null,
    worker_id: 'w1',
    ...over,
  }
}

describe('JobDetailDialog', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchRun.mockReset()
    fetchQueue.mockReset()
  })

  it('拉取队列详情并展示完整报错与 payload', async () => {
    fetchQueue.mockResolvedValue(queueItem())
    const queryClient = createQueryClient()
    const wrapper = mount(JobDetailDialog, {
      attachTo: document.body,
      props: { open: true, kind: 'queue', id: 7 },
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })

    await vi.waitFor(() => {
      const body = document.body.textContent ?? ''
      expect(fetchQueue).toHaveBeenCalledWith(7, undefined, expect.anything())
      expect(body).toContain('full queue error')
      expect(body).toContain('path=/tmp/x')
      expect(body).toContain('"collection_id": 3')
    })

    wrapper.unmount()
  })

  it('拉取 run 详情并展示 progress/checkpoint/stats', async () => {
    fetchRun.mockResolvedValue(runItem())
    const queryClient = createQueryClient()
    const wrapper = mount(JobDetailDialog, {
      attachTo: document.body,
      props: { open: true, kind: 'run', id: 11, includeHidden: true },
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })

    await vi.waitFor(() => {
      const body = document.body.textContent ?? ''
      expect(fetchRun).toHaveBeenCalledWith(11, { include_hidden: true }, expect.anything())
      expect(body).toContain('full run error')
      expect(body).toContain('"done": 1')
      expect(body).toContain('"cursor": "c1"')
      expect(body).toContain('"rows": 4')
    })

    wrapper.unmount()
  })
})
