import { QueryCache, QueryClient } from '@tanstack/vue-query'

import { isApiError, isNetworkError } from '@/api/client'
import { showNetworkErrorToast } from '@/composables/useToast'

export const QUERY_STALE_TIME_MS = 30_000

function shouldRetry(failureCount: number, error: Error): boolean {
  if (isNetworkError(error)) return false
  if (isApiError(error) && error.status >= 400 && error.status < 500) return false
  return failureCount < 2
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error) => {
        if (isNetworkError(error)) showNetworkErrorToast(error.message)
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: QUERY_STALE_TIME_MS,
        refetchOnWindowFocus: true,
        retry: shouldRetry,
      },
      mutations: {
        retry: false,
      },
    },
  })
}

export const queryClient = createQueryClient()
