/** Widget `/widget` copy under `widget.*`. */

export default {
  title: 'Today board',
  menu: {
    open: 'Board options',
    refresh: 'Refresh',
    theme: 'Theme',
    themeLight: 'Light',
    themeDark: 'Dark',
    themeAuto: 'System',
    openApp: 'Open in app',
    copyLink: 'Copy board link',
    copied: 'Link copied',
  },
  clock: {
    next: 'Up next',
    now: 'Now',
  },
  sections: {
    events: "Today's events",
    tasks: "Today's tasks",
    dates: 'Important dates',
  },
  empty: {
    events: 'Nothing scheduled today',
    tasks: 'No tasks due today',
    dates: 'No upcoming birthdays or anniversaries',
    signedOut: 'Sign in or provide a board token to load this view',
  },
  dateKind: {
    birthday: 'Birthday',
    anniversary: 'Anniversary',
    custom_date: 'Special date',
  },
  status: {
    allDay: 'All day',
    overdue: 'Overdue',
    loadFailed: 'Unable to load the board. Try again.',
    offline: 'Offline — showing last update',
    untitled: 'Untitled',
    tomorrow: 'Tomorrow',
  },
  theme: {
    light: 'Light',
    dark: 'Dark',
    auto: 'Auto',
  },
}
