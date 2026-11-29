import { useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { ArrowRight, CircleAlert, Eye, EyeOff } from 'lucide-react'
import { useAuth } from '../auth/useAuth'
import Input from '../components/ui/Input'
import Button from '../components/ui/Button'
import WorkspaceLoadingScreen from '../components/ui/WorkspaceLoadingScreen'

const MIN_SIGN_IN_LOADING_MS = 5000

export default function LoginPage() {
  const { user, loading, login } = useAuth()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const location = useLocation()
  const target = location.state?.from
  const returnTo = target?.startsWith('/') && !target.startsWith('//') ? target : '/'
  if (loading) return <WorkspaceLoadingScreen />
  if (user) return <><WorkspaceLoadingScreen stage="workspace" text="Preparing your workspace…" description="You're signed in. Opening your business workspace." />{!busy && <Navigate to={returnTo} replace />}</>
  async function submit(event) {
    event.preventDefault()
    if (busy) return
    const startedAt = performance.now()
    setError(''); setBusy(true)
    const values = Object.fromEntries(new FormData(event.currentTarget))
    try {
      await login(values)
      // Include the request time so slow responses do not add another five seconds.
      const remaining = MIN_SIGN_IN_LOADING_MS - (performance.now() - startedAt)
      if (remaining > 0) await new Promise((resolve) => setTimeout(resolve, remaining))
    } catch (failure) { setError(failure.userMessage || 'Sign-in failed.') }
    finally { setBusy(false) }
  }
  return <>
    {busy && <WorkspaceLoadingScreen text="Signing you in…" description="Verifying your details. Please wait." />}
    <div className="auth-form-content" hidden={busy}>
      <p className="auth-eyebrow">WORKSPACE ACCESS</p>
      <h1 className="auth-title">Welcome back</h1>
      <p className="auth-description">Sign in to continue to your business.</p>
      <form onSubmit={submit} className="auth-form">
        <Input id="business" name="business" label="Business code" placeholder="Your business code" autoComplete="organization" autoCapitalize="none" spellCheck={false} pattern="[a-z0-9-]+" maxLength={80} required />
        <Input id="email" name="email" label="Email" placeholder="you@company.com" type="email" autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={254} required />
        <div className="auth-password-field">
          <Input id="password" name="password" label="Password" placeholder="Enter your password" type={showPassword ? 'text' : 'password'} autoComplete="current-password" maxLength={256} required />
          <button type="button" className="auth-password-toggle" aria-label={showPassword ? 'Hide password' : 'Show password'} aria-controls="password" aria-pressed={showPassword} onClick={() => setShowPassword(!showPassword)}>
            {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
          </button>
        </div>
        {error && <div role="alert" className="auth-error"><CircleAlert size={17} aria-hidden="true" /><p>{error}</p></div>}
        <Button type="submit" disabled={busy} className="auth-submit">Sign in <ArrowRight size={17} aria-hidden="true" /></Button>
      </form>
      <p className="auth-help">Need access? Contact your administrator.</p>
    </div>
  </>
}
