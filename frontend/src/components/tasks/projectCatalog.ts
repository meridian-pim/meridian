import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'
import { useAuthStore } from '@/stores/auth'

export type Entry = components['schemas']['CatalogEntry']
type Catalog = components['schemas']['ProjectCatalog']
export const catalogKey = ['project-catalog'] as const

export function useProjectCatalog() {
  const auth = useAuthStore()
  const query = useQuery({
    queryKey: computed(() => [...catalogKey, auth.user?.id] as const),
    queryFn: ({ signal }) => api.get<Catalog>('/tasks/projects', { signal, networkOnly: true }),
    enabled: computed(() => !!auth.user),
    retry: false,
    staleTime: 15000,
  })
  const folders = computed(() => new Map(query.data.value?.folders.map((f) => [f.id, f])))
  function path(parent: number | null) {
    const chain: Entry[] = []
    const seen = new Set<number>()
    while (parent && !seen.has(parent)) {
      const row = folders.value.get(parent)
      if (!row) break
      seen.add(parent)
      chain.push(row)
      parent = row.parent_id
    }
    return chain.reverse()
  }
  function label(row: Entry) {
    return [...path(row.parent_id), row].map((i) => i.name).join(' / ')
  }
  return { query, path, label }
}
