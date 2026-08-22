import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'

import { queryKeys } from '@/api/queryKeys'
import { fetchTags } from '@/api/tags'
import { buildTagColorMap, lookupTagColor } from '@/lib/tags'

/** 复用已有的 `['tags']` 目录，客户端做 name → color。 */
export function useTagColors() {
  const tagsQuery = useQuery({
    queryKey: queryKeys.tags.all,
    queryFn: ({ signal }) => fetchTags(signal),
  })
  const colors = computed(() => buildTagColorMap(tagsQuery.data.value?.items ?? []))

  function colorFor(name: string): string | undefined {
    return lookupTagColor(colors.value, name)
  }

  return { colors, colorFor }
}
