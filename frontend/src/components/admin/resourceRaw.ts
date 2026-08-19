import type { AdminResourceOut } from '@/api/admin'

/** 库内原文。不要 pretty-print、不要重新序列化。 */
export function resourceRawText(resource: AdminResourceOut): string {
  if (resource.raw_ical != null) return resource.raw_ical
  if (resource.raw_vcard != null) return resource.raw_vcard
  return ''
}
