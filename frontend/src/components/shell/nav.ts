import type { Component } from 'vue'
import {
  BookUser,
  Bug,
  CalendarDays,
  CalendarRange,
  History,
  Info,
  ListTodo,
  Puzzle,
  ScrollText,
  Search,
  Server,
  Settings,
  Shield,
  Sunrise,
  Tags,
  Timer,
  Trash2,
  Users,
  Workflow,
} from '@lucide/vue'

export interface ShellNavItem {
  name: string
  titleKey: string
  icon: Component
}

export const APP_PRIMARY_NAV: ShellNavItem[] = [
  { name: 'app-overview', titleKey: 'app.nav.today', icon: Sunrise },
  { name: 'app-calendar', titleKey: 'app.nav.calendar', icon: CalendarDays },
  { name: 'app-tasks', titleKey: 'app.nav.tasks', icon: ListTodo },
  { name: 'app-time', titleKey: 'app.nav.time', icon: Timer },
  { name: 'app-contacts', titleKey: 'app.nav.contacts', icon: Users },
]

export const APP_FOOTER_NAV: ShellNavItem[] = [
  { name: 'app-search', titleKey: 'app.nav.search', icon: Search },
  { name: 'app-tags', titleKey: 'app.nav.tags', icon: Tags },
  { name: 'app-calendars', titleKey: 'app.nav.calendars', icon: CalendarRange },
  { name: 'app-addressbooks', titleKey: 'app.nav.addressbooks', icon: BookUser },
  { name: 'app-trash', titleKey: 'app.nav.trash', icon: Trash2 },
  { name: 'app-automations', titleKey: 'app.nav.automations', icon: Workflow },
  { name: 'app-settings', titleKey: 'app.nav.settings', icon: Settings },
]

export const ADMIN_PRIMARY_NAV: ShellNavItem[] = [
  { name: 'admin-system', titleKey: 'admin.nav.system', icon: Server },
  { name: 'admin-site-info', titleKey: 'admin.nav.siteInfo', icon: Info },
  { name: 'admin-users', titleKey: 'admin.nav.users', icon: Shield },
  { name: 'admin-dav', titleKey: 'admin.nav.dav', icon: CalendarDays },
  { name: 'admin-external-sync', titleKey: 'admin.nav.externalSync', icon: Workflow },
  { name: 'admin-history', titleKey: 'admin.nav.history', icon: History },
  { name: 'admin-jobs', titleKey: 'admin.nav.jobs', icon: Server },
  { name: 'admin-logs', titleKey: 'admin.nav.logs', icon: ScrollText },
  { name: 'admin-plugins', titleKey: 'admin.nav.plugins', icon: Puzzle },
]

export const ADMIN_DEBUG_NAV: ShellNavItem = {
  name: 'admin-debug',
  titleKey: 'admin.nav.debug',
  icon: Bug,
}

export const MOBILE_TAB_NAV: ShellNavItem[] = APP_PRIMARY_NAV
