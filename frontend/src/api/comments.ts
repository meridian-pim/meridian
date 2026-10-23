import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'

export type CommentTargetType = 'event' | 'task' | 'contact'
export type ResourceComment = components['schemas']['CommentOut']

function commentsPath(targetType: CommentTargetType, targetRef: string | number): string {
  return `/comments/${targetType}/${encodeURIComponent(String(targetRef))}`
}

export function fetchComments(
  targetType: CommentTargetType,
  targetRef: string | number,
  signal?: AbortSignal,
): Promise<ResourceComment[]> {
  return api.get<ResourceComment[]>(commentsPath(targetType, targetRef), { signal })
}

export function createComment(
  targetType: CommentTargetType,
  targetRef: string | number,
  body: string,
): Promise<ResourceComment> {
  return api.post<ResourceComment>(commentsPath(targetType, targetRef), { body })
}

export function updateComment(
  targetType: CommentTargetType,
  targetRef: string | number,
  commentId: number,
  body: string,
): Promise<ResourceComment> {
  return api.patch<ResourceComment>(
    `${commentsPath(targetType, targetRef)}/${commentId}`,
    { body },
  )
}

export function deleteComment(
  targetType: CommentTargetType,
  targetRef: string | number,
  commentId: number,
): Promise<void> {
  return api.delete<void>(`${commentsPath(targetType, targetRef)}/${commentId}`)
}
