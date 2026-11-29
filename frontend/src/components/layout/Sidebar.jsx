import { useRef, useState } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { ChevronRight, Search, SearchX, X } from 'lucide-react'
import { navigation } from '../../app/navigation'
import { resources } from '../../workspaces/catalog'
import { useAuth } from '../../auth/useAuth'
import Modal from '../ui/Modal'
import { version } from '../../../package.json'
import './Sidebar.css'

const sections = [
  { title: 'Overview', includes: (item) => item.to === '/' },
  { title: 'Workspaces', includes: (item) => !!item.group },
  { title: 'Platform', includes: (item) => item.to !== '/' && !item.group },
]

function Navigation({ onClose, mobile = false }) {
  const { can, user } = useAuth()
  const { pathname } = useLocation()
  const [query, setQuery] = useState('')
  const searchRef = useRef(null)
  const searchId = mobile ? 'mobile-module-search' : 'module-search'
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const searching = terms.length > 0
  const accessibleResources = resources.filter((resource) => can(resource.readPermission))
  const items = navigation.filter((item) => (
    (!item.permission || can(item.permission)) &&
    (!item.group || accessibleResources.some((resource) => resource.group === item.group))
  ))
  const matches = accessibleResources.filter((resource) => (
    terms.every((term) => `${resource.title} ${resource.group}`.toLowerCase().includes(term))
  ))
  const currentResource = accessibleResources
    .filter((resource) => pathname === resource.path || pathname.startsWith(`${resource.path}/`))
    .sort((a, b) => b.path.length - a.path.length)[0]
  const name = user?.name || 'Workspace member'
  const initials = name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join('').toUpperCase()
  const role = user?.roles?.join(' · ') || 'Member'

  function clearSearch() {
    setQuery('')
    searchRef.current?.focus()
  }

  function renderItem({ to, label, icon: Icon, group }) {
    const groupActive = !!group && currentResource?.group === group
    return <NavLink key={to} to={to} end={to === '/'} onClick={onClose}
      className={({ isActive }) => `sidebar-link${isActive || groupActive ? ' is-active' : ''}`}>
      <Icon size={19} aria-hidden="true" />
      <span>{label}</span>
      <ChevronRight size={15} className="sidebar-link-arrow" aria-hidden="true" />
    </NavLink>
  }

  return <div className="sidebar-navigation">
    <Link to="/" onClick={onClose} className="sidebar-brand" aria-label="TradeCore home">
      <span className="sidebar-brand-mark"><img src="/brand-mark.svg" width="28" height="28" alt="" /></span>
      <span><span className="sidebar-brand-name">TradeCore</span><span className="sidebar-brand-caption">BUSINESS ERP</span></span>
    </Link>

    <div className="sidebar-search-block">
      <label htmlFor={searchId}>Find a workspace</label>
      <div className="sidebar-search">
        <Search size={17} aria-hidden="true" />
        <input ref={searchRef} id={searchId} type="search" value={query} onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => { if (event.key === 'Escape' && query) { event.preventDefault(); event.stopPropagation(); clearSearch() } }}
          placeholder="Search workspaces…" autoComplete="off" spellCheck={false} />
        {query && <button type="button" onClick={clearSearch} aria-label="Clear workspace search"><X size={16} aria-hidden="true" /></button>}
      </div>
    </div>

    <nav aria-label={mobile ? 'Mobile workspace navigation' : 'Workspace navigation'} className="sidebar-nav">
      {searching ? <>
        <p className="sidebar-section-label" role="status">{matches.length} {matches.length === 1 ? 'result' : 'results'}</p>
        {matches.map((resource) => {
          const Icon = navigation.find((item) => item.group === resource.group)?.icon || Search
          return <NavLink key={resource.id} to={resource.path} onClick={onClose}
            className={({ isActive }) => `sidebar-link sidebar-result${isActive ? ' is-active' : ''}`}>
            <Icon size={19} aria-hidden="true" />
            <span>{resource.title}{' '}<small>{resource.group}</small></span>
            <ChevronRight size={15} className="sidebar-link-arrow" aria-hidden="true" />
          </NavLink>
        })}
        {!matches.length && <div className="sidebar-empty">
          <SearchX size={27} aria-hidden="true" />
          <p>No matching workspaces</p>
          <span>Try a different name or category.</span>
          <button type="button" onClick={clearSearch}>Clear search</button>
        </div>}
      </> : sections.map(({ title, includes }) => {
        const sectionItems = items.filter(includes)
        return sectionItems.length > 0 && <section key={title} className="sidebar-section" aria-label={title}>
          <h2 className="sidebar-section-label">{title}</h2>
          {sectionItems.map(renderItem)}
        </section>
      })}
    </nav>

    <footer className="sidebar-footer">
      <div className="sidebar-account">
        <span className="sidebar-avatar" aria-hidden="true">{initials}</span>
        <div><p title={name}>{name}</p><span title={role}>{role}</span></div>
      </div>
      <div className="sidebar-version"><span>TradeCore ERP</span><span>v{version}</span></div>
    </footer>
  </div>
}

export default function Sidebar({ open, onClose }) {
  return <>
    <aside id="app-sidebar" aria-label="Main navigation" className="app-sidebar fixed inset-y-0 left-0 z-30 hidden w-64 lg:block">
      <Navigation onClose={onClose} />
    </aside>
    <Modal id="mobile-navigation" open={open} onClose={onClose} title="Navigation" drawer>
      <div className="sidebar-mobile"><Navigation mobile onClose={onClose} /></div>
    </Modal>
  </>
}
