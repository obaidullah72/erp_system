import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from './useAuth'
import WorkspaceLoadingScreen from '../components/ui/WorkspaceLoadingScreen'

export default function ProtectedRoute() {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <WorkspaceLoadingScreen />
  if (!user) return <><WorkspaceLoadingScreen text="Opening sign in…" description="Taking you to your business sign-in page." /><Navigate to="/login" state={{ from: location.pathname }} replace /></>
  return <Outlet />
}
