/** 提交后把焦点移到第一个标了 aria-invalid 的控件（docs/11 10.6）。 */
export function focusFirstInvalid(root: ParentNode = document): void {
  root.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
}
