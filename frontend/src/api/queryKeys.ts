/**
 * vue-query key 约定（docs/11-ui-design.md 11.2）。
 *
 * 第一段是资源名，第二段是 id 或参数对象。写成功后按第一段失效：
 * `invalidateQueries({ queryKey: queryKeys.events.all })`。
 */

import type { QueryClient } from '@tanstack/vue-query'

export const queryKeys = {
  system: {
    health: ['system', 'health'] as const,
  },
  events: {
    all: ['events'] as const,
    list: (params: {
      project_id?: number
      calendars?: readonly (string | number)[]
      tags_any?: readonly string[]
      start?: string
      end?: string
      q?: string
      priority?: readonly ('high' | 'medium' | 'low' | 'none')[]
      shape?: string
      limit?: number
    }) => ['events', params] as const,
    detail: (id: string | number) => ['event', id] as const,
  },
  tasks: {
    all: ['tasks'] as const,
    list: (params: {
      view?: string
      start?: string
      end?: string
      include_undated?: boolean
      filters?: Record<string, unknown>
      shape?: string
      limit?: number
    }) => ['tasks', params] as const,
    detail: (id: string | number) => ['task', id] as const,
  },
  contacts: {
    all: ['contacts'] as const,
    list: (params: {
      addressbooks?: readonly number[]
      q?: string
      tags_any?: readonly string[]
    }) => ['contacts', params] as const,
    detail: (id: string | number) => ['contact', id] as const,
  },
  collections: {
    all: ['collections'] as const,
    calendar: ['collections', 'calendar'] as const,
    addressbook: ['collections', 'addressbook'] as const,
  },
  history: {
    all: ['history'] as const,
    resource: (kind: string, id: string | number) => ['history', kind, id] as const,
  },
  search: {
    all: ['search'] as const,
    kinds: ['search', 'kinds'] as const,
    query: (params: {
      q: string
      kinds?: readonly string[]
      tags?: readonly string[]
      after?: string
      before?: string
      status?: string
      priorityOp?: string
      priorityBand?: string
      priorityBandTo?: string
    }) => ['search', params] as const,
    palette: (q: string) => ['search', 'palette', q] as const,
  },
  tags: {
    all: ['tags'] as const,
  },
  plugins: {
    all: ['plugins'] as const,
    settings: (id: string) => ['plugins', id, 'settings'] as const,
  },
  widget: {
    all: ['widget'] as const,
    today: (params: { days?: number; sections?: string }) => ['widget', 'today', params] as const,
  },
  trash: {
    all: ['trash'] as const,
    list: (params: Record<string, unknown>) => ['trash', params] as const,
  },
  highlights: {
    all: ['highlights'] as const,
    window: (params: { start: string; end: string }) => ['highlights', params] as const,
    settings: ['highlights', 'settings'] as const,
  },
  taskSortPresets: {
    all: ['taskSortPresets'] as const,
  },
  time: {
    all: ['time'] as const,
    list: (params: {
      start?: string
      end?: string
      linked_resource_id?: number
      project_id?: number
    }) => ['time', params] as const,
    running: ['time', 'running'] as const,
    paused: ['time', 'paused'] as const,
    summary: (params: { start: string; end: string; project_id?: number }) =>
      ['time', 'summary', params] as const,
  },
  personal: {
    history: {
      all: ['me', 'history'] as const,
      list: (params: Record<string, unknown>) => ['me', 'history', params] as const,
    },
    collections: {
      all: ['me', 'collections'] as const,
      list: (params: Record<string, unknown>) => ['me', 'collections', params] as const,
    },
    resources: {
      all: ['me', 'resources'] as const,
      /** 只放 id。原文绝不能进 key。 */
      detail: (id: number) => ['me', 'resources', id] as const,
    },
  },
  admin: {
    all: ['admin'] as const,
    settings: ['admin', 'settings'] as const,
    system: ['admin', 'system'] as const,
    users: {
      all: ['admin', 'users'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'users', params] as const,
    },
    jobs: {
      all: ['admin', 'jobs'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'jobs', params] as const,
      run: (id: number) => ['admin', 'jobs', 'run', id] as const,
      queue: (id: number) => ['admin', 'jobs', 'queue', id] as const,
    },
    davCredentials: {
      all: ['admin', 'dav-credentials'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'dav-credentials', params] as const,
    },
    mcpTokens: {
      all: ['admin', 'mcp-tokens'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'mcp-tokens', params] as const,
    },
    widgetTokens: {
      all: ['admin', 'widget-tokens'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'widget-tokens', params] as const,
    },
    pluginApiTokens: {
      all: ['admin', 'plugin-api-tokens'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'plugin-api-tokens', params] as const,
    },
    pluginApiPermissions: ['admin', 'plugin-api-permissions'] as const,
    audit: {
      all: ['admin', 'audit'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'audit', params] as const,
    },
    plugins: {
      all: ['admin', 'plugins'] as const,
      settings: (id: string) => ['admin', 'plugins', id, 'settings'] as const,
    },
    syncRuns: {
      all: ['admin', 'sync-runs'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'sync-runs', params] as const,
    },
    davClients: {
      all: ['admin', 'dav-clients'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'dav-clients', params] as const,
    },
    rateLimitLocks: {
      all: ['admin', 'rate-limit-locks'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'rate-limit-locks', params] as const,
    },
    davRequests: {
      all: ['admin', 'dav-requests'] as const,
      /** 只放筛选字段。请求/响应体绝不能进 key。 */
      list: (params: Record<string, unknown>) => ['admin', 'dav-requests', params] as const,
    },
    crashReports: {
      list: ['admin', 'crash-reports'] as const,
      detail: (id: string) => ['admin', 'crash-reports', id] as const,
    },
    errorLogs: {
      all: ['admin', 'error-logs'] as const,
      list: (params: Record<string, unknown>) => ['admin', 'error-logs', params] as const,
    },
  },
  externalSources: {
    all: ['external-sources'] as const,
    runs: (sourceId: number, params: Record<string, unknown>) =>
      ['external-sources', sourceId, 'runs', params] as const,
    collections: (sourceId: number) => ['external-sources', sourceId, 'collections'] as const,
  },
  icsSubscriptions: {
    all: ['ics-subscriptions'] as const,
  },
  meCredentials: {
    all: ['me', 'credentials'] as const,
    list: (kind: string, params: Record<string, unknown>) =>
      ['me', 'credentials', kind, params] as const,
    pluginApiPermissions: ['me', 'plugin-api-permissions'] as const,
  },
} as const

/** 集合及版本恢复会同时改变多个资源列表和回收站。 */
export function invalidatePersonalData(client: QueryClient): void {
  for (const key of [
    queryKeys.personal.collections.all,
    queryKeys.personal.history.all,
    queryKeys.personal.resources.all,
    queryKeys.collections.all,
    // 编辑器使用单数详情键，与列表分开缓存。
    ['event'],
    ['task'],
    ['contact'],
    queryKeys.events.all,
    queryKeys.tasks.all,
    queryKeys.contacts.all,
    queryKeys.history.all,
    queryKeys.search.all,
    queryKeys.trash.all,
  ]) {
    void client.invalidateQueries({ queryKey: key })
  }
}
