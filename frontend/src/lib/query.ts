import { QueryCache, QueryClient, type QueryKey } from '@tanstack/vue-query'

import { isApiError, isNetworkError } from '@/api/client'
import { readOnly } from '@/lib/offlineAccess'
import { showNetworkErrorToast } from '@/composables/useToast'

export const QUERY_STALE_TIME_MS = 30_000

function flagValue(flag: boolean | { readonly value: boolean }): boolean {
  return typeof flag === 'boolean' ? flag : flag.value
}

/**
 * 用户换了 queryKey、上一页数据占位时才就地淡化（docs/11 7.6）。
 * 轮询、window focus、invalidate 同一 key 时不要锁界面。
 */
export function isPlaceholderRefreshing(query: {
  isFetching: boolean | { readonly value: boolean }
  isPlaceholderData: boolean | { readonly value: boolean }
}): boolean {
  return flagValue(query.isFetching) && flagValue(query.isPlaceholderData)
}

/**
 * 仅在 `shouldKeep` 为真时保留上一页数据。搜索换 q 不保留，换 kinds/tags 保留。
 */
export function keepPreviousDataWhen<TData>(
  shouldKeep: (previousQueryKey: QueryKey) => boolean,
): (
  previousData: TData | undefined,
  previousQuery: { queryKey: QueryKey } | undefined,
) => TData | undefined {
  return (previousData, previousQuery) => {
    if (previousData === undefined || previousQuery === undefined) return undefined
    return shouldKeep(previousQuery.queryKey) ? previousData : undefined
  }
}

function shouldRetry(failureCount: number, error: Error): boolean {
  if (isNetworkError(error)) return false
  if (isApiError(error) && error.status >= 400 && error.status < 500) return false
  return failureCount < 2
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error) => {
        if (!readOnly.value && isNetworkError(error)) showNetworkErrorToast(error.message)
      },
    }),
    defaultOptions: {
      queries: {
        // 离线时仍调用查询函数，让已授权的本地快照有机会回答请求。
        networkMode: 'always',
        staleTime: QUERY_STALE_TIME_MS,
        refetchOnWindowFocus: true,
        retry: shouldRetry,
      },
      mutations: {
        // 离线写入直接报错，不能在用户不知情时排队并在联网后执行。
        networkMode: 'always',
        retry: false,
      },
    },
  })
}

export const queryClient = createQueryClient()
