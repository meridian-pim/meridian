/** 看板 `/widget` 文案，挂在 `widget.*` 下。 */

export default {
  title: '今日看板',
  menu: {
    open: '看板选项',
    refresh: '刷新',
    theme: '主题',
    themeLight: '浅色',
    themeDark: '深色',
    themeAuto: '跟随系统',
    openApp: '在应用中打开',
    copyLink: '复制看板链接',
    copied: '已复制链接',
  },
  clock: {
    next: '下一项',
    now: '进行中',
  },
  sections: {
    events: '今日日程',
    tasks: '今日待办',
    dates: '重要日期',
  },
  empty: {
    events: '今天没有安排',
    tasks: '今天没有待办',
    dates: '接下来没有生日或纪念日',
    signedOut: '看板需要登录或令牌才能显示内容',
  },
  dateKind: {
    birthday: '生日',
    anniversary: '纪念日',
    custom_date: '重要日子',
  },
  status: {
    allDay: '全天',
    overdue: '逾期',
    loadFailed: '看板加载失败，请重试',
    offline: '离线，显示上次内容',
    untitled: '无标题',
    tomorrow: '明天',
  },
  theme: {
    light: '浅色',
    dark: '深色',
    auto: '自动',
  },
}
