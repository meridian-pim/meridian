import type { ClassValue } from 'clsx'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

/** 合并 Tailwind 类名，后写的同类工具类覆盖先写的。shadcn-vue 生成的组件依赖它。 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
