import type { Page } from '@/api/client'
import type { Collection } from '@/api/collections'
import type { Tag } from '@/api/tags'

/** 只登记本人会话下、不带参数的完整目录。范围查询须另行校验窗口。 */
export function directory<T>(path: string) {
  return { path, load: (get: Reader) => get<Page<T>>(path) }
}
type Reader = <T>(path: string) => Promise<T>
const directories = {
  calendars: directory<Collection>('/calendars'),
  addressbooks: directory<Collection>('/addressbooks'),
  tags: directory<Tag>('/tags'),
}
type Catalog = Record<string, ReturnType<typeof directory>>
type Contents<C extends Catalog> = { [K in keyof C]: Awaited<ReturnType<C[K]['load']>> }
export type Directories = Contents<typeof directories>

export function directoryAccess<C extends Catalog>(entries: C) {
  return {
    async load(get: Reader): Promise<Contents<C>> {
      return Object.fromEntries(
        await Promise.all(
          Object.entries(entries).map(async ([key, item]) => [key, await item.load(get)]),
        ),
      ) as Contents<C>
    },
    read(url: URL, snapshot: Contents<C>) {
      if (url.search) return
      const key = Object.keys(entries).find(
        (key) => url.pathname === '/api/v1' + entries[key]?.path,
      )
      return key ? snapshot[key] : undefined
    },
  }
}
export const { load: loadDirectories, read: readDirectory } = directoryAccess(directories)
