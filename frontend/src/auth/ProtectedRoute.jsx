import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from './useAuth'
import RadialPulseLoader from '../components/ui/RadialPulseLoader'

export default function ProtectedRoute() {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <RadialPulseLoader text="Checking your session…" fullScreen />
  if (!user) return <><RadialPulseLoader text="Opening sign in…" fullScreen /><Navigate to="/login" state={{ from: location.pathname }} replace /></>
  return <Outlet />
}
