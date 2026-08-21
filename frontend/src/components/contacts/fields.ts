/**
 * 自定义字段 vs 「其它信息」的分工：按前缀切，不按哪个响应字段里有。
 * 见 docs/11-ui-design.md §10.4 / §10.5。
 */

import { CalendarDate } from '@internationalized/date'

import type {
  ContactAddressIn,
  ContactCreateIn,
  ContactDateIn,
  ContactOut,
  ContactPatchIn,
  ContactValueIn,
  UnstructuredPropertyOut,
} from '@/api/contacts'

export const MERIDIAN_CUSTOM_PREFIX = 'X-MERIDIAN-CUSTOM-'

export interface CustomFieldRow {
  key: string
  name: string
  value: string
}

export interface ChannelRow {
  id: string
  label: string
  value: string
  preferred: boolean
}

export interface AddressRow {
  id: string
  label: string
  street: string
  locality: string
  region: string
  postal_code: string
  country: string
}

export interface DateRow {
  id: string
  kind: ContactDateIn['kind']
  year: number | null
  month: number | null
  day: number | null
  label: string
}

export interface ContactDraft {
  fn: string
  family_name: string
  given_name: string
  additional: string
  prefix: string
  suffix: string
  nickname: string
  organization: string
  job_title: string
  notes: string
  emails: ChannelRow[]
  phones: ChannelRow[]
  addresses: AddressRow[]
  dates: DateRow[]
  tags: string[]
  customFields: CustomFieldRow[]
  addressbookId: number | null
  pendingPhoto: Blob | null
  removePhoto: boolean
}

export function isMeridianCustomKey(name: string): boolean {
  return name.toUpperCase().startsWith(MERIDIAN_CUSTOM_PREFIX)
}

/** 可编辑的自定义字段 = custom_fields 里仅 X-MERIDIAN-CUSTOM-*。其它前缀不渲染。 */
export function editableCustomFields(
  customFields: Record<string, string> | undefined,
): CustomFieldRow[] {
  const rows: CustomFieldRow[] = []
  for (const [key, value] of Object.entries(customFields ?? {})) {
    if (!isMeridianCustomKey(key)) continue
    rows.push({ key, name: displayCustomFieldName(key), value })
  }
  return rows
}

/** 只读「其它信息」= unstructured_properties 全部。 */
export function otherInfoProperties(
  properties: UnstructuredPropertyOut[] | undefined,
): UnstructuredPropertyOut[] {
  return properties ?? []
}

export function displayCustomFieldName(key: string): string {
  const upper = key.toUpperCase()
  const slug = upper.startsWith(MERIDIAN_CUSTOM_PREFIX)
    ? key.slice(MERIDIAN_CUSTOM_PREFIX.length)
    : key
  if (!slug) return key
  if (/^[\x20-\x7E]+$/.test(slug)) {
    return slug
      .split('-')
      .filter(Boolean)
      .map((part) => part.charAt(0)?.toUpperCase() + part.slice(1).toLowerCase())
      .join(' ')
  }
  return slug
}

export function toMeridianCustomKey(name: string): string {
  const trimmed = name.trim()
  if (!trimmed) return MERIDIAN_CUSTOM_PREFIX
  const upper = trimmed.toUpperCase()
  if (upper.startsWith(MERIDIAN_CUSTOM_PREFIX)) return upper
  const slug = trimmed.replace(/\s+/g, '-').toUpperCase()
  return `${MERIDIAN_CUSTOM_PREFIX}${slug}`
}

export function newRowId(): string {
  return crypto.randomUUID()
}

export function emptyChannel(label = ''): ChannelRow {
  return { id: newRowId(), label, value: '', preferred: false }
}

export function emptyAddress(): AddressRow {
  return {
    id: newRowId(),
    label: '',
    street: '',
    locality: '',
    region: '',
    postal_code: '',
    country: '',
  }
}

export function emptyDate(kind: DateRow['kind'] = 'custom'): DateRow {
  return { id: newRowId(), kind, year: new Date().getFullYear(), month: null, day: null, label: '' }
}

export function emptyCustomField(): CustomFieldRow {
  return { key: '', name: '', value: '' }
}

export function emptyDraft(
  addressbookId: number | null = null,
  defaultPhoneLabel = '',
): ContactDraft {
  return {
    fn: '',
    family_name: '',
    given_name: '',
    additional: '',
    prefix: '',
    suffix: '',
    nickname: '',
    organization: '',
    job_title: '',
    notes: '',
    emails: [],
    phones: [emptyChannel(defaultPhoneLabel)],
    addresses: [],
    dates: [],
    tags: [],
    customFields: [],
    addressbookId,
    pendingPhoto: null,
    removePhoto: false,
  }
}

function text(value: string | null | undefined): string {
  return value ?? ''
}

export function contactToDraft(
  contact: ContactOut,
  types: TypeMaps,
  defaultPhoneLabel = '',
): ContactDraft {
  const phones = (contact.phones ?? []).map((item) => ({
    id: newRowId(),
    label: decodeTypeLabel(item.label, types.phone),
    value: item.value,
    preferred: item.preferred ?? false,
  }))
  return {
    fn: text(contact.fn ?? contact.display_name),
    family_name: text(contact.family_name),
    given_name: text(contact.given_name),
    additional: text(contact.additional),
    prefix: text(contact.prefix),
    suffix: text(contact.suffix),
    nickname: text(contact.nickname),
    organization: text(contact.organization),
    job_title: text(contact.job_title),
    notes: text(contact.notes),
    emails: (contact.emails ?? []).map((item) => ({
      id: newRowId(),
      label: decodeTypeLabel(item.label, types.email),
      value: item.value,
      preferred: item.preferred ?? false,
    })),
    phones: phones.length > 0 ? phones : [emptyChannel(defaultPhoneLabel)],
    addresses: (contact.addresses ?? []).map((item) => ({
      id: newRowId(),
      label: decodeTypeLabel(item.label, types.address),
      street: item.street ?? '',
      locality: item.locality ?? '',
      region: item.region ?? '',
      postal_code: item.postal_code ?? '',
      country: item.country ?? '',
    })),
    dates: (contact.dates ?? []).map((item) => ({
      id: newRowId(),
      kind: item.kind,
      year: item.year ?? null,
      month: item.month,
      day: item.day,
      label: item.label ?? '',
    })),
    tags: [...(contact.categories ?? [])],
    customFields: editableCustomFields(contact.custom_fields),
    addressbookId: contact.collection_id,
    pendingPhoto: null,
    removePhoto: false,
  }
}

function trimOrNull(value: string): string | null {
  const trimmed = value.trim()
  return trimmed.length > 0 ? trimmed : null
}

export function encodeTypeLabel(
  display: string,
  tokenToLabel: Record<string, string>,
): string | null {
  const trimmed = display.trim()
  if (!trimmed) return null
  const match = Object.entries(tokenToLabel).find(([, label]) => label === trimmed)
  if (match?.[0]) return match[0]
  const lower = trimmed.toLowerCase()
  if (lower in tokenToLabel) return lower
  return trimmed
}

export function decodeTypeLabel(
  stored: string | null | undefined,
  tokenToLabel: Record<string, string>,
): string {
  if (!stored) return ''
  return tokenToLabel[stored.toLowerCase()] ?? stored
}

function channelPayload(
  rows: ChannelRow[],
  tokenToLabel: Record<string, string>,
): ContactValueIn[] {
  return rows
    .filter((row) => row.value.trim())
    .map((row) => ({
      value: row.value.trim(),
      label: encodeTypeLabel(row.label, tokenToLabel),
      preferred: row.preferred,
    }))
}

function addressEmpty(row: AddressRow): boolean {
  return ![row.label, row.street, row.locality, row.region, row.postal_code, row.country].some(
    (part) => part.trim(),
  )
}

function addressPayload(
  rows: AddressRow[],
  tokenToLabel: Record<string, string>,
): ContactAddressIn[] {
  return rows
    .filter((row) => !addressEmpty(row))
    .map((row) => ({
      label: encodeTypeLabel(row.label, tokenToLabel),
      street: trimOrNull(row.street),
      locality: trimOrNull(row.locality),
      region: trimOrNull(row.region),
      postal_code: trimOrNull(row.postal_code),
      country: trimOrNull(row.country),
    }))
}

export function dateRowError(row: DateRow): 'incomplete' | 'invalid' | null {
  if (row.month == null && row.day == null && row.year == null && !row.label.trim()) return null
  if (row.month == null || row.day == null) return 'incomplete'
  const year = row.year ?? 2000
  const date = new CalendarDate(year, row.month, row.day)
  if (date.month !== row.month || date.day !== row.day) return 'invalid'
  if (row.year != null && date.year !== row.year) return 'invalid'
  return null
}

export function datePayload(rows: DateRow[]): ContactDateIn[] {
  const items: ContactDateIn[] = []
  for (const row of rows) {
    if (dateRowError(row) || row.month == null || row.day == null) continue
    items.push({
      kind: row.kind,
      month: row.month,
      day: row.day,
      year: row.year,
      label: trimOrNull(row.label),
    })
  }
  return items
}

function meridianDict(rows: CustomFieldRow[]): Record<string, string> {
  const out: Record<string, string> = {}
  for (const row of rows) {
    const name = row.name.trim()
    if (!name) continue
    out[toMeridianCustomKey(name)] = row.value
  }
  return out
}

/**
 * 只把 X-MERIDIAN-CUSTOM-* 写进 PATCH。其它 X-* 不出现在 body 里，
 * 后端 patch() 会把它们连同 unstructured 一起留在 raw_vcard 上。
 */
export function customFieldsPatch(
  rows: CustomFieldRow[],
  original: Record<string, string> | undefined,
): Record<string, string> | undefined {
  const next = meridianDict(rows)
  const originalEditable: Record<string, string> = {}
  for (const [key, value] of Object.entries(original ?? {})) {
    if (isMeridianCustomKey(key)) originalEditable[key] = value
  }
  const sameKeys =
    Object.keys(next).sort().join('\0') === Object.keys(originalEditable).sort().join('\0')
  const sameValues =
    sameKeys && Object.keys(next).every((key) => next[key] === originalEditable[key])
  if (sameValues) return undefined
  const patch: Record<string, string> = { ...next }
  for (const key of Object.keys(originalEditable)) {
    if (patch[key] === undefined) patch[key] = ''
  }
  return patch
}

export function draftHasExtraValues(draft: ContactDraft, hasPhoto: boolean): boolean {
  return Boolean(
    draft.emails.some((row) => row.value.trim()) ||
    draft.addresses.some((row) => !addressEmpty(row)) ||
    draft.dates.length > 0 ||
    draft.customFields.some((row) => row.name.trim() || row.value.trim()) ||
    draft.organization.trim() ||
    draft.job_title.trim() ||
    draft.nickname.trim() ||
    draft.notes.trim() ||
    draft.family_name.trim() ||
    draft.given_name.trim() ||
    draft.additional.trim() ||
    draft.prefix.trim() ||
    draft.suffix.trim() ||
    hasPhoto ||
    draft.pendingPhoto,
  )
}

export interface TypeMaps {
  phone: Record<string, string>
  email: Record<string, string>
  address: Record<string, string>
}

function structuredFields(draft: ContactDraft, types: TypeMaps) {
  return {
    fn: draft.fn.trim(),
    family_name: draft.family_name.trim(),
    given_name: draft.given_name.trim(),
    additional: draft.additional.trim(),
    prefix: draft.prefix.trim(),
    suffix: draft.suffix.trim(),
    nickname: draft.nickname.trim(),
    organization: draft.organization.trim(),
    job_title: draft.job_title.trim(),
    notes: draft.notes.trim(),
    emails: channelPayload(draft.emails, types.email),
    phones: channelPayload(draft.phones, types.phone),
    addresses: addressPayload(draft.addresses, types.address),
    dates: datePayload(draft.dates),
    tags: draft.tags,
  }
}

export function draftToCreate(draft: ContactDraft, types: TypeMaps): ContactCreateIn {
  if (draft.addressbookId == null) {
    throw new Error('missing addressbook')
  }
  const fields = structuredFields(draft, types)
  const custom = meridianDict(draft.customFields)
  return {
    addressbook_id: draft.addressbookId,
    fn: fields.fn,
    family_name: fields.family_name,
    given_name: fields.given_name,
    additional: fields.additional,
    prefix: fields.prefix,
    suffix: fields.suffix,
    nickname: fields.nickname,
    organization: fields.organization,
    job_title: fields.job_title,
    notes: fields.notes,
    emails: fields.emails,
    phones: fields.phones,
    addresses: fields.addresses,
    dates: fields.dates,
    tags: fields.tags,
    ...(Object.keys(custom).length > 0 ? { custom_fields: custom } : {}),
  }
}

/**
 * 表单拥有的结构化字段整份写回；custom_fields 只含 Meridian 自定义项。
 * 不发送 unstructured_properties / raw_data / 其它 X-*。
 */
export function draftToPatch(
  draft: ContactDraft,
  original: ContactOut,
  types: TypeMaps,
): ContactPatchIn {
  const fields = structuredFields(draft, types)
  const custom = customFieldsPatch(draft.customFields, original.custom_fields)
  return {
    fn: fields.fn,
    family_name: fields.family_name,
    given_name: fields.given_name,
    additional: fields.additional,
    prefix: fields.prefix,
    suffix: fields.suffix,
    nickname: fields.nickname,
    organization: fields.organization,
    job_title: fields.job_title,
    notes: fields.notes,
    emails: fields.emails,
    phones: fields.phones,
    addresses: fields.addresses,
    dates: fields.dates,
    tags: fields.tags,
    ...(custom ? { custom_fields: custom } : {}),
  }
}

export function formatDraftStash(draft: ContactDraft): string {
  const lines: string[] = []
  const push = (label: string, value: string) => {
    if (value.trim()) lines.push(`${label}: ${value.trim()}`)
  }
  push('FN', draft.fn)
  push('PREFIX', draft.prefix)
  push('GIVEN', draft.given_name)
  push('ADDITIONAL', draft.additional)
  push('FAMILY', draft.family_name)
  push('SUFFIX', draft.suffix)
  for (const row of draft.phones)
    if (row.value.trim()) push('TEL', `${row.label} ${row.value}`.trim())
  for (const row of draft.emails)
    if (row.value.trim()) push('EMAIL', `${row.label} ${row.value}`.trim())
  push('ORG', draft.organization)
  push('TITLE', draft.job_title)
  push('NOTE', draft.notes)
  for (const tag of draft.tags) push('CATEGORIES', tag)
  for (const row of draft.addresses) {
    push(
      'ADR',
      [row.label, row.street, row.locality, row.region, row.postal_code, row.country]
        .filter((part) => part.trim())
        .join(', '),
    )
  }
  for (const row of draft.dates) {
    const ymd = [row.year, row.month, row.day].filter((part) => part != null).join('-')
    push('DATE', `${row.kind} ${ymd}`.trim())
  }
  for (const row of draft.customFields) {
    if (row.name.trim() || row.value.trim()) push(row.name || 'FIELD', row.value)
  }
  return lines.join('\n')
}

export const PHONE_TYPE_TOKENS = [
  'cell',
  'home',
  'work',
  'fax',
  'pager',
  'voice',
  'text',
  'other',
] as const
export const EMAIL_TYPE_TOKENS = ['home', 'work', 'other'] as const
export const ADDRESS_TYPE_TOKENS = ['home', 'work', 'other'] as const

export function typeMapsFromI18n(t: (key: string) => string): TypeMaps {
  return {
    phone: Object.fromEntries(
      PHONE_TYPE_TOKENS.map((token) => [token, t(`app.contacts.types.${token}`)]),
    ),
    email: Object.fromEntries(
      EMAIL_TYPE_TOKENS.map((token) => [token, t(`app.contacts.emailTypes.${token}`)]),
    ),
    address: Object.fromEntries(
      ADDRESS_TYPE_TOKENS.map((token) => [token, t(`app.contacts.addressTypes.${token}`)]),
    ),
  }
}
