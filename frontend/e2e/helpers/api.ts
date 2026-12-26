import type { Page } from '@playwright/test'

const CSRF_COOKIE = 'meridian_csrf'
const CSRF_HEADER = 'X-CSRF-Token'

interface PageOut<T> {
  items: T[]
  next_cursor: string | null
}

export interface EventHit {
  id: number
  summary: string | null
  etag: string | null
  instance_start?: string
  instance_end?: string
  recurrence_id?: string | null
  is_all_day?: boolean
  is_recurring?: boolean
  time_type?: string
}

export interface TaskHit {
  id: number
  summary: string | null
  etag: string | null
}

export interface ContactHit {
  id: number
  display_name: string | null
}

export interface ContactDetail {
  id: number
  etag: string
  fn: string | null
  nickname: string | null
  custom_fields: Record<string, string>
}

export interface AdminUserHit {
  id: number
  username: string
  is_admin: boolean
  is_active: boolean
}

export interface DavCredentialHit {
  id: number
  label: string
  revoked_at: string | null
}

async function csrfToken(page: Page): Promise<string> {
  const cookies = await page.context().cookies()
  const fromCookie = cookies.find((item) => item.name === CSRF_COOKIE)?.value
  if (fromCookie) return fromCookie
  const me = await page.request.get('/api/v1/auth/me')
  const body = (await me.json()) as { csrf_token?: string }
  if (!body.csrf_token) throw new Error('无法读取 CSRF token')
  return body.csrf_token
}

export async function apiFetch(
  page: Page,
  method: string,
  path: string,
  options: { data?: unknown; ifMatch?: string } = {},
): Promise<Awaited<ReturnType<Page['request']['fetch']>>> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const verb = method.toUpperCase()
  if (verb !== 'GET' && verb !== 'HEAD') {
    headers[CSRF_HEADER] = await csrfToken(page)
  }
  if (options.data !== undefined) headers['Content-Type'] = 'application/json'
  if (options.ifMatch) headers['If-Match'] = options.ifMatch

  let response = await page.request.fetch(path, {
    method: verb,
    headers,
    data: options.data,
  })

  if (response.status() === 403 && verb !== 'GET') {
    await page.request.get('/api/v1/auth/me')
    headers[CSRF_HEADER] = await csrfToken(page)
    response = await page.request.fetch(path, {
      method: verb,
      headers,
      data: options.data,
    })
  }
  return response
}

export async function apiJson<T>(
  page: Page,
  method: string,
  path: string,
  options: { data?: unknown; ifMatch?: string } = {},
): Promise<T> {
  const response = await apiFetch(page, method, path, options)
  if (!response.ok()) {
    throw new Error(`${method} ${path} -> ${response.status()} ${await response.text()}`)
  }
  if (response.status() === 204) return undefined as T
  const text = await response.text()
  if (!text) return undefined as T
  return JSON.parse(text) as T
}

function withQuery(path: string, query: Record<string, string | undefined>): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value) params.set(key, value)
  }
  const suffix = params.toString()
  return suffix ? `${path}?${suffix}` : path
}

async function listAll<T>(
  page: Page,
  path: string,
  query: Record<string, string | undefined> = {},
): Promise<T[]> {
  const items: T[] = []
  let cursor: string | undefined
  for (;;) {
    const pageOut = await apiJson<PageOut<T>>(
      page,
      'GET',
      withQuery(path, { ...query, cursor, limit: query.limit ?? '200' }),
    )
    items.push(...(pageOut.items ?? []))
    if (!pageOut.next_cursor) break
    cursor = pageOut.next_cursor
  }
  return items
}

function occurrenceWindow(): { start: string; end: string } {
  const start = new Date()
  start.setDate(start.getDate() - 14)
  const end = new Date()
  end.setDate(end.getDate() + 28)
  return { start: start.toISOString(), end: end.toISOString() }
}

export async function listEventsMatching(page: Page, needle: string): Promise<EventHit[]> {
  const window = occurrenceWindow()
  const items = await listAll<EventHit>(page, '/api/v1/events', window)
  return items.filter((item) => item.summary?.includes(needle))
}

export async function deleteEventsMatching(page: Page, needle: string): Promise<void> {
  const items = await listEventsMatching(page, needle)
  const seen = new Set<number>()
  for (const item of items) {
    if (seen.has(item.id) || !item.etag) continue
    seen.add(item.id)
    await apiFetch(page, 'DELETE', `/api/v1/events/${item.id}?scope=all`, { ifMatch: item.etag })
  }
}

export async function deleteTasksMatching(page: Page, needle: string): Promise<void> {
  const items = await listAll<TaskHit>(page, '/api/v1/tasks', { view: 'all' })
  const completed = await listAll<TaskHit>(page, '/api/v1/tasks', { view: 'completed' })
  const seen = new Set<number>()
  for (const item of [...items, ...completed]) {
    if (!item.summary?.includes(needle) || seen.has(item.id) || !item.etag) continue
    seen.add(item.id)
    await apiFetch(page, 'DELETE', `/api/v1/tasks/${item.id}?scope=all`, { ifMatch: item.etag })
  }
}

export async function deleteContactsMatching(page: Page, needle: string): Promise<void> {
  const items = await listAll<ContactHit>(page, '/api/v1/contacts', { q: needle })
  for (const item of items) {
    if (!item.display_name?.includes(needle)) continue
    const detail = await apiJson<ContactDetail>(page, 'GET', `/api/v1/contacts/${item.id}`)
    await apiFetch(page, 'DELETE', `/api/v1/contacts/${item.id}`, { ifMatch: detail.etag })
  }
}

export async function createNonAdminUser(
  page: Page,
  username: string,
  password: string,
): Promise<AdminUserHit> {
  return apiJson<AdminUserHit>(page, 'POST', '/api/v1/admin/users', {
    data: { username, password, is_admin: false, display_name: username },
  })
}

export async function deleteAdminUser(page: Page, userId: number): Promise<void> {
  await apiFetch(page, 'DELETE', `/api/v1/admin/users/${userId}`)
}

export async function disableAdminUser(page: Page, userId: number): Promise<void> {
  await apiFetch(page, 'PATCH', `/api/v1/admin/users/${userId}`, {
    data: { is_active: false },
  })
}

export async function listDavCredentials(page: Page): Promise<DavCredentialHit[]> {
  return listAll<DavCredentialHit>(page, '/api/v1/me/dav-credentials', {
    include_revoked: 'true',
  })
}

export async function revokeDavCredential(page: Page, id: number): Promise<void> {
  await apiFetch(page, 'DELETE', `/api/v1/me/dav-credentials/${id}`)
}
