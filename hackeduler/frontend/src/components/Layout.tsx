import { useEffect, useRef, useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import {
  AlertTriangle, BarChart3, CalendarDays, CalendarPlus, CalendarRange, ClipboardList, FileClock, GitPullRequestArrow, LogOut, Mail, Menu,
  ChevronDown, Plug, Info, PartyPopper, Plane, Settings, Fingerprint, Boxes, SlidersHorizontal, Users, UserCog, X, LayoutDashboard, ListChecks,
} from 'lucide-react'
import { useAuth } from '../lib/auth'
import { useTheme } from '../lib/theme'
import { ThemeMenu } from './ThemeMenu'
import { CompletionReminder } from './CompletionReminder'
import { PendingActions } from './PendingActions'
import { Hackie } from './Hackie'
import { TodayReminder } from './TodayReminder'
import { AboutDialog, APP_VERSION_LABEL, CONTACT_EMAIL, CREDIT, Logo } from './Brand'

interface NavItem { to: string; label: string; icon: ReactNode }

const REQUESTER_NAV: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: <LayoutDashboard className="h-4 w-4" /> },
  { to: '/calendar', label: 'Availability Calendar', icon: <CalendarDays className="h-4 w-4" /> },
  { to: '/book', label: 'New Booking', icon: <CalendarPlus className="h-4 w-4" /> },
  { to: '/my-bookings', label: 'My Bookings', icon: <ClipboardList className="h-4 w-4" /> },
]

const RESOURCE_NAV: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: <LayoutDashboard className="h-4 w-4" /> },
  { to: '/assignments', label: 'My Assignments', icon: <ClipboardList className="h-4 w-4" /> },
  { to: '/leaves', label: 'My Leave', icon: <Plane className="h-4 w-4" /> },
]

/** Resource users marked as team leads also get the read-only Team Calendar. */
const LEAD_NAV: NavItem[] = [...RESOURCE_NAV, { to: '/team-calendar', label: 'Team Calendar', icon: <CalendarRange className="h-4 w-4" /> }]

const ADMIN_NAV: { section: string; items: NavItem[] }[] = [
  { section: 'Overview', items: [
    { to: '/admin', label: 'Dashboard', icon: <BarChart3 className="h-4 w-4" /> },
    { to: '/admin/calendar', label: 'Resource Calendar', icon: <CalendarDays className="h-4 w-4" /> },
    { to: '/admin/team-calendar', label: 'Team Calendar', icon: <CalendarRange className="h-4 w-4" /> },
  ] },
  { section: 'Bookings', items: [
    { to: '/admin/bookings', label: 'Bookings', icon: <ListChecks className="h-4 w-4" /> },
    { to: '/admin/bookings/new', label: 'Manual Allocation', icon: <CalendarPlus className="h-4 w-4" /> },
    { to: '/admin/change-requests', label: 'Change Requests', icon: <GitPullRequestArrow className="h-4 w-4" /> },
    { to: '/admin/conflicts', label: 'Conflicts', icon: <AlertTriangle className="h-4 w-4" /> },
  ] },
  { section: 'Team & Calendar', items: [
    { to: '/admin/resources', label: 'Resources', icon: <UserCog className="h-4 w-4" /> },
    { to: '/admin/leave', label: 'Leave', icon: <Plane className="h-4 w-4" /> },
    { to: '/admin/holidays', label: 'Holidays', icon: <PartyPopper className="h-4 w-4" /> },
    { to: '/admin/activity-types', label: 'Activity Types', icon: <SlidersHorizontal className="h-4 w-4" /> },
    { to: '/admin/products', label: 'Products', icon: <Boxes className="h-4 w-4" /> },
  ] },
  { section: 'Administration', items: [
    { to: '/admin/audit', label: 'Audit Log', icon: <FileClock className="h-4 w-4" /> },
    { to: '/admin/email', label: 'Email & Templates', icon: <Mail className="h-4 w-4" /> },
    { to: '/admin/users', label: 'Users', icon: <Users className="h-4 w-4" /> },
    { to: '/admin/sso', label: 'Single Sign-On', icon: <Fingerprint className="h-4 w-4" /> },
    { to: '/admin/integrations', label: 'Integrations', icon: <Plug className="h-4 w-4" /> },
    { to: '/admin/settings', label: 'Settings', icon: <Settings className="h-4 w-4" /> },
  ] },
]

const NAV_LINK = 'flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm transition'
const NAV_ON = 'bg-nav-active font-semibold text-nav-active-ink'
const NAV_OFF = 'text-nav-ink hover:bg-nav-hover hover:text-nav-hi'

function Link({ item, onNav }: { item: NavItem; onNav: () => void }) {
  return (
    <NavLink to={item.to} end onClick={onNav} className={({ isActive }) => `${NAV_LINK} ${isActive ? NAV_ON : NAV_OFF}`}>
      {item.icon}{item.label}
    </NavLink>
  )
}

interface NavGroup { section: string | null; items: NavItem[] }

const ANONYMOUS_CALENDAR: NavItem = { to: '/calendar', label: 'Anonymous Calendar', icon: <CalendarDays className="h-4 w-4" /> }

function groupsFor(role: string | undefined, isLead: boolean | undefined): NavGroup[] {
  if (role === 'admin') return [...ADMIN_NAV, { section: 'Requester view', items: [ANONYMOUS_CALENDAR] }]
  return [{ section: null, items: role === 'resource' ? (isLead ? LEAD_NAV : RESOURCE_NAV) : REQUESTER_NAV }]
}

/** Style B: sections of the menu sit in the top bar; a section with several pages opens as a drop-down. */
function TopNav({ groups }: { groups: NavGroup[] }) {
  const { pathname } = useLocation()
  const [openKey, setOpenKey] = useState<string | null>(null)
  const box = useRef<HTMLElement>(null)
  useEffect(() => { setOpenKey(null) }, [pathname])
  useEffect(() => {
    if (!openKey) return
    const onDown = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpenKey(null) }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpenKey(null) }
    document.addEventListener('mousedown', onDown); document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [openKey])
  const tab = 'inline-flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-4 text-sm transition'
  const tabOn = 'border-accent font-semibold text-nav-active-ink'
  const tabOff = 'border-transparent text-nav-ink hover:text-nav-hi'
  return (
    <nav ref={box} aria-label="Main navigation" className="hidden items-center lg:flex">
      {groups.flatMap((g) => {
        if (g.items.length === 1 || !g.section) {
          return g.items.map((i) => (
            <NavLink key={i.to} to={i.to} end className={({ isActive }) => `${tab} ${isActive ? tabOn : tabOff}`}>{i.icon}{i.label}</NavLink>
          ))
        }
        const active = g.items.some((i) => i.to === pathname)
        const isOpen = openKey === g.section
        return [(
          <div key={g.section} className="relative">
            <button type="button" aria-haspopup="menu" aria-expanded={isOpen} onClick={() => setOpenKey(isOpen ? null : g.section)} className={`${tab} ${active || isOpen ? tabOn : tabOff}`}>
              {g.section}<ChevronDown className={`h-3.5 w-3.5 transition ${isOpen ? 'rotate-180' : ''}`} aria-hidden />
            </button>
            {isOpen && (
              <div role="menu" aria-label={g.section} className="card absolute left-0 z-40 mt-1 min-w-56 space-y-0.5 p-1.5 shadow-lg">
                {g.items.map((i) => <Link key={i.to} item={i} onNav={() => setOpenKey(null)} />)}
              </div>
            )}
          </div>
        )]
      })}
    </nav>
  )
}

export function Layout() {
  const { user, logout, acting, exitActing } = useAuth()
  const { style } = useTheme()
  const [open, setOpen] = useState(false)
  const [todayDone, setTodayDone] = useState(false)   // the "today" reminder is shown first, then the completion reminder
  const [about, setAbout] = useState(false)
  const isAdmin = user?.role === 'admin'
  const groups = groupsFor(user?.role, user?.is_lead)
  const roleLabel = isAdmin ? 'Administrator' : user?.role === 'resource' ? 'Security Engineer' : 'Requester'
  const brand = (
    <div className="flex items-center gap-2 px-2 py-1">
      <Logo className="h-9 w-9" tile />
      <div><div className="text-sm font-semibold leading-tight text-nav-hi">Hackeduler</div><div className="text-[11px] text-nav-muted">{roleLabel}</div></div>
    </div>
  )
  // The vertical menu: the sidebar in style A, and the slide-out menu on small screens in both styles.
  const sidebar = (
    <nav aria-label="Main navigation" className="flex h-full flex-col gap-4 overflow-y-auto border-r border-nav-line bg-nav p-3">
      {brand}
      {groups.map((g) => (
        <div key={g.section ?? 'main'}>
          {g.section && <div className="px-3 pb-1 text-[10px] font-semibold tracking-wider text-nav-muted uppercase">{g.section}</div>}
          <div className="space-y-0.5">{g.items.map((i) => <Link key={i.to} item={i} onNav={() => setOpen(false)} />)}</div>
        </div>
      ))}
      <button type="button" onClick={() => { setAbout(true); setOpen(false) }}
        className="mt-auto flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-nav-ink hover:bg-nav-hover hover:text-nav-hi">
        <Info className="h-4 w-4" aria-hidden /><span>About <span className="text-[10px] text-nav-muted">· {APP_VERSION_LABEL}</span><span className="block text-[10px] text-nav-muted">Designed &amp; developed by {CREDIT}</span></span>
      </button>
    </nav>
  )
  const topBar = style === 'B'
  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2">Skip to content</a>
      {!topBar && <aside className="sticky top-0 hidden h-screen w-64 shrink-0 lg:block">{sidebar}</aside>}
      {open && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="w-64">{sidebar}</div>
          <button aria-label="Close menu" className="flex-1 bg-black/50" onClick={() => setOpen(false)} />
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        {acting && (
          <div role="status" className="flex flex-wrap items-center gap-3 bg-amber-400 px-4 py-2 text-sm font-medium text-neutral-900">
            <span>You are acting as <b>{user?.full_name}</b> ({user?.role}) · signed in as {acting.admin_name ?? acting.admin_email}. Everything you do is recorded under your admin name.</span>
            <button className="rounded-md bg-neutral-900 px-3 py-1 text-xs font-semibold text-white hover:bg-neutral-700" onClick={() => exitActing()}>Exit act as</button>
          </div>
        )}
        <header className={`sticky top-0 z-30 flex items-center gap-3 border-b border-nav-line px-4 backdrop-blur ${topBar ? 'bg-nav/95 py-0' : 'bg-surface/95 py-2'}`}>
          <button className="btn-ghost p-1.5 lg:hidden" aria-label="Open menu" onClick={() => setOpen(true)}>{open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}</button>
          {topBar && (
            <>
              <div className="flex items-center gap-2 py-2"><Logo className="h-8 w-8" tile /><span className="text-sm font-semibold text-nav-hi">Hackeduler</span></div>
              <TopNav groups={groups} />
            </>
          )}
          <div className="flex-1" />
          {isAdmin && <PendingActions />}
          {user?.role === 'resource' && <PendingActions mine />}
          <ThemeMenu />
          {topBar && <button type="button" className="btn-secondary hidden px-2 lg:inline-flex" aria-label="About Hackeduler" onClick={() => setAbout(true)}><Info className="h-4 w-4" aria-hidden /></button>}
          <div className="text-right text-sm">
            <div className="font-medium">{user?.full_name}</div>
            <div className="text-xs text-slate-500">{user?.email}</div>
          </div>
          <button className="btn-secondary" onClick={() => (acting ? exitActing() : logout())} aria-label="Sign out"><LogOut className="h-4 w-4" /><span className="hidden sm:inline">Sign out</span></button>
        </header>
        <main id="main" className="mx-auto w-full max-w-[1600px] flex-1 p-4 sm:p-6">{user?.role === 'resource' && <><TodayReminder onDone={() => setTodayDone(true)} /><CompletionReminder wait={!todayDone} /></>}<Outlet /></main>
        <footer className="border-t border-slate-200 px-4 py-2 text-center text-xs text-slate-500">Designed and developed by {CREDIT} · <a className="text-accent-700 underline" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a></footer>
      </div>
      <AboutDialog open={about} onClose={() => setAbout(false)} />
      <Hackie />
    </div>
  )
}
