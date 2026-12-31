import { useMutation, useQueryClient, type QueryKey } from '@tanstack/vue-query'
import { toValue, type MaybeRefOrGetter } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError, assertWritable } from '@/api/client'
import { useToast } from '@/composables/useToast'

export interface OptimisticMutationOptions<TData, TVariables, TQueryData> {
  mutationFn: (variables: TVariables) => Promise<TData>
  /** 要取消、快照、乐观写入、并在结束后失效的 query key（前缀匹配失效） */
  queryKey: MaybeRefOrGetter<QueryKey>
  updater: (current: TQueryData | undefined, variables: TVariables) => TQueryData | undefined
}

interface OptimisticContext<TQueryData> {
  previous: TQueryData | undefined
}

/**
 * 乐观更新失败时回滚；412 冲突由调用页面保留草稿并刷新服务端值。
 */
export function useOptimisticMutation<TData, TVariables, TQueryData = unknown>(
  options: OptimisticMutationOptions<TData, TVariables, TQueryData>,
) {
  const queryClient = useQueryClient()
  const { t } = useI18n()
  const toasts = useToast()

  return useMutation<TData, unknown, TVariables, OptimisticContext<TQueryData>>({
    mutationFn: options.mutationFn,
    onMutate: async (variables) => {
      const queryKey = toValue(options.queryKey)
      await queryClient.cancelQueries({ queryKey })
      assertWritable()
      const previous = queryClient.getQueryData<TQueryData>(queryKey)
      queryClient.setQueryData<TQueryData>(queryKey, (current) =>
        options.updater(current, variables),
      )
      return { previous }
    },
    onError: (error, variables, context) => {
      const queryKey = toValue(options.queryKey)
      queryClient.setQueryData(queryKey, context?.previous)

      if (error instanceof ApiError && error.isConflict) {
        // 乐观更新回滚后由实时变更和 onSettled 刷新服务端当前值。
        return
      }

      const message = error instanceof ApiError ? error.message : t('common.error.generic')
      toasts.error(message)
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: toValue(options.queryKey) })
    },
  })
}
