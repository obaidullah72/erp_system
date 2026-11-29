import { useEffect, useState } from 'react'
import { api, onSessionChange, refreshSession, setSession } from '../lib/axios'
import { AuthContext } from './useAuth'
import WorkspaceLoadingScreen from '../components/ui/WorkspaceLoadingScreen'

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, Math.max(0, ms)))
const MIN_SIGN_IN_MS = 5000
const STEP_VISIBLE_MS = 600
const COMPLETION_VISIBLE_MS = 800
const progressCopy = {
  workspace: ['Preparing your workspace…', "You're signed in. Opening your business workspace."],
  ready: ['Your workspace is ready', 'Everything is loaded. Getting ready to continue.'],
  complete: ['Ready to work', 'All set. Welcome to your workspace.'],
}

export default function AuthProvider({ children, openWorkspace }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)
  const [signInStage, setSignInStage] = useState(null)
  useEffect(() => {
    let active = true
    const unsubscribe = onSessionChange(setUser)
    refreshSession().catch(() => {}).finally(() => { if (active) setLoading(false) })
    return () => { active = false; unsubscribe() }
  }, [])
  async function login(values, returnTo = '/') {
    const startedAt = performance.now()
    const { data } = await api.post('/auth/login', values)
    setSignInStage('workspace')
    setSession(data)
    try {
      // Keep the loader mounted across navigation, including lazy route loading.
      await Promise.all([openWorkspace(returnTo), wait(STEP_VISIBLE_MS)])
      setSignInStage('ready')
      await wait(Math.max(STEP_VISIBLE_MS, MIN_SIGN_IN_MS - COMPLETION_VISIBLE_MS - (performance.now() - startedAt)))
      setSignInStage('complete')
      await wait(COMPLETION_VISIBLE_MS)
    } finally { setSignInStage(null) }
  }
  async function logout() {
    // Keep the current session on network failure so the user can retry revocation.
    try { await api.post('/auth/logout') } catch (error) {
      if (error.response?.status !== 401) throw error
      try { await refreshSession(); await api.post('/auth/logout') } catch (retryError) {
        if (retryError.response?.status !== 401) throw retryError
      }
    }
    setSession(null)
  }
  return <AuthContext.Provider value={{ user, loading, login, logout, can: (permission) => !!user?.permissions.includes(permission) }}>
    {signInStage && <WorkspaceLoadingScreen stage={signInStage} text={progressCopy[signInStage][0]} description={progressCopy[signInStage][1]} />}
    <div hidden={!!signInStage}>{children}</div>
  </AuthContext.Provider>
}
