import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'
import type { LocalePreference } from '@/api/types'

export type UserOut = Omit<components['schemas']['UserOut'], 'locale_preference'> & {
  locale_preference?: LocalePreference
}
export type AuthSessionOut = Omit<components['schemas']['AuthSessionOut'], 'user'> & {
  user: UserOut
}
export type MeUpdateIn = components['schemas']['MeUpdateIn']
export type ChangePasswordIn = components['schemas']['ChangePasswordIn']

export function updateMe(body: MeUpdateIn): Promise<AuthSessionOut> {
  return api.patch<AuthSessionOut>('/me', body)
}

export function changeMyPassword(body: ChangePasswordIn): Promise<AuthSessionOut> {
  return api.post<AuthSessionOut>('/me/password', body)
}
