export interface AlarmSpec {
  trigger_type: 'relative' | 'absolute'
  offset_minutes?: number | null
  related: 'START' | 'END'
  at?: string | null
}

export function sameAlarms(a: AlarmSpec[], b: AlarmSpec[]): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

export function copyAlarms(alarms: readonly AlarmSpec[] | null | undefined): AlarmSpec[] {
  return (alarms ?? []).map((alarm) => ({ ...alarm }))
}
