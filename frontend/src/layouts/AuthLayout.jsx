import { Outlet } from 'react-router-dom'
import { LockKeyhole, Moon, Sun } from 'lucide-react'
import { useTheme } from '../hooks/useTheme'
export default function AuthLayout() {
  const { theme, toggleTheme } = useTheme()
  const themeLabel = `Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`
  return <main className="auth-page">
    <div className="auth-shell">
      <header className="auth-header">
        <div className="auth-brand">
          <span className="auth-brand-mark" aria-hidden="true"><img src="/brand-mark.svg" width="26" height="26" alt="" /></span>
          <div><p className="auth-brand-name">TradeCore<span> ERP</span></p><p className="auth-brand-caption">Your business workspace</p></div>
        </div>
        <button type="button" className="auth-theme-toggle" onClick={toggleTheme} aria-label={themeLabel} title={themeLabel}>
          {theme === 'dark' ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
        </button>
      </header>
      <section className="auth-card" aria-label="Workspace access"><Outlet /></section>
      <p className="auth-footer"><LockKeyhole size={13} aria-hidden="true" /> Private workspace. Authorized access only.</p>
    </div>
  </main>
}
