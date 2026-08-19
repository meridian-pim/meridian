import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'

export type AuthSessionOut = components['schemas']['AuthSessionOut']
export type UserOut = components['schemas']['UserOut']
export type MeUpdateIn = components['schemas']['MeUpdateIn']
export type ChangePasswordIn = components['schemas']['ChangePasswordIn']

export function updateMe(body: MeUpdateIn): Promise<AuthSessionOut> {
  return api.patch<AuthSessionOut>('/me', body)
}

export function changeMyPassword(body: ChangePasswordIn): Promise<AuthSessionOut> {
  return api.post<AuthSessionOut>('/me/password', body)
}
