import type { AdminUserOut } from '@/api/admin'

export type UserGuardReason = 'selfDemote' | 'selfDisable' | 'selfDelete' | 'lastAdmin'

export interface UserGuardContext {
  currentUserId: number | undefined
  /** True only when the full user list is loaded and exactly one admin remains. */
  soleAdmin: boolean
}

export interface UserGuards {
  demote: UserGuardReason | null
  disable: UserGuardReason | null
  delete: UserGuardReason | null
}

export function isSelfUser(userId: number, currentUserId: number | undefined): boolean {
  return currentUserId != null && userId === currentUserId
}

export function userGuards(user: AdminUserOut, ctx: UserGuardContext): UserGuards {
  const self = isSelfUser(user.id, ctx.currentUserId)
  const lastAdmin = Boolean(user.is_admin && ctx.soleAdmin)

  let demote: UserGuardReason | null = null
  if (self) demote = 'selfDemote'
  else if (lastAdmin) demote = 'lastAdmin'

  let disable: UserGuardReason | null = null
  if (self) disable = 'selfDisable'

  let deleteReason: UserGuardReason | null = null
  if (self) deleteReason = 'selfDelete'
  else if (lastAdmin) deleteReason = 'lastAdmin'

  return { demote, disable, delete: deleteReason }
}

export function adminCount(users: readonly AdminUserOut[]): number {
  return users.filter((user) => user.is_admin && user.is_active).length
}
