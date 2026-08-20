import { type MaybeRefOrGetter, ref, toValue, watch } from 'vue'
import { useI18n } from 'vue-i18n'

/**
 * 「加载更多」追加结束后用礼貌 live region 报一声。
 * 首次载入和筛选重置不播报。
 */
export function usePoliteAppend(
  count: MaybeRefOrGetter<number>,
  loadingMore: MaybeRefOrGetter<boolean>,
) {
  const { t } = useI18n()
  const message = ref('')

  watch(
    () => [toValue(count), toValue(loadingMore)] as const,
    ([nextCount, loading], [prevCount, wasLoading]) => {
      if (wasLoading && !loading && nextCount > prevCount) {
        message.value = t('common.live.appended', { count: nextCount - prevCount })
      }
    },
  )

  return message
}
