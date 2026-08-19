import { ApiError } from '@/api/client'

export function validationFields(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError) || error.code !== 'validation_error') return {}
  const raw = error.detail.fields
  if (!raw || typeof raw !== 'object') return {}
  const fields: Record<string, string> = {}
  for (const [key, value] of Object.entries(raw)) {
    if (typeof value === 'string') fields[key] = value
  }
  return fields
}

export function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback
}
