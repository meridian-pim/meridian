import { tableFeatures } from '@tanstack/vue-table'
import type { ColumnDef, RowData } from '@tanstack/vue-table'

export const dataTableFeatures = tableFeatures({})

export type DataTableFeatures = typeof dataTableFeatures

export type DataTableColumnDef<TData extends RowData> = ColumnDef<DataTableFeatures, TData>

export interface DataTableRowAction {
  id: string
  label: string
  onSelect: () => void
  destructive?: boolean
  disabled?: boolean
}

declare module '@tanstack/table-core' {
  interface ColumnMeta<TFeatures, TData, TValue> {
    tabular?: boolean
  }
}
