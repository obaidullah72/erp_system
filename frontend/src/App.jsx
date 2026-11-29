import NotificationProvider from './components/ui/NotificationProvider'
import AuthProvider from './auth/AuthProvider'
import { RouterProvider } from 'react-router-dom'
import { router } from './app/router'

async function openWorkspace(path) {
  await router.navigate(path, { replace: true })
  // Reveal the route error page instead of displaying successful completion.
  if (router.state.errors) throw new Error('Unable to open this workspace.')
}

export default function App() {
  return <AuthProvider openWorkspace={openWorkspace}><NotificationProvider><RouterProvider router={router} /></NotificationProvider></AuthProvider>
}
