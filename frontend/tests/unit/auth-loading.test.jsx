import { useState } from 'react'
import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { AuthContext } from '../../src/auth/useAuth'
import LoginPage from '../../src/pages/LoginPage'
import RadialPulseLoader from '../../src/components/ui/RadialPulseLoader'

beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    setTransform: vi.fn(), clearRect: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(),
    lineTo: vi.fn(), stroke: vi.fn(), arc: vi.fn(), fill: vi.fn(),
  })
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })))
  vi.spyOn(window, 'requestAnimationFrame').mockReturnValue(7)
  vi.spyOn(window, 'cancelAnimationFrame').mockImplementation(() => {})
})
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

function renderLogin(auth, routes = []) {
  const router = createMemoryRouter([
    { path: '/login', element: <LoginPage /> }, ...routes,
  ], { initialEntries: ['/login'] })
  render(<AuthContext.Provider value={auth}><RouterProvider router={router} /></AuthContext.Provider>)
}

it('shows the loader during session restoration', () => {
  renderLogin({ loading: true, user: null })
  expect(screen.getByRole('status')).toHaveTextContent('Checking your session')
  expect(screen.getByRole('status')).toHaveAttribute('aria-busy', 'true')
})

it('shows a loader during sign-in and restores the populated form on failure', async () => {
  let rejectLogin
  const login = vi.fn(() => new Promise((_, reject) => { rejectLogin = reject }))
  renderLogin({ loading: false, user: null, login })
  const user = userEvent.setup()
  await user.type(screen.getByLabelText('Business code'), 'zonex')
  await user.type(screen.getByLabelText('Email'), 'admin@gmail.com')
  await user.type(screen.getByLabelText('Password'), '1234567a-')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(screen.getByRole('status')).toHaveTextContent('Signing you in')
  expect(screen.queryByRole('button', { name: 'Sign in' })).not.toBeInTheDocument()
  expect(login).toHaveBeenCalledTimes(1)
  await act(async () => { rejectLogin({ userMessage: 'Unable to reach the API.' }) })
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
  expect(screen.getByRole('alert')).toHaveTextContent('Unable to reach the API.')
  expect(screen.getByLabelText('Business code')).toHaveValue('zonex')
  expect(screen.getByLabelText('Email')).toHaveValue('admin@gmail.com')
  expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled()
})

it('keeps a loader visible until authenticated navigation completes', async () => {
  let finishNavigation
  const ready = new Promise((resolve) => { finishNavigation = resolve })
  renderLogin({ loading: false, user: { name: 'Admin' } }, [
    { path: '/', loader: () => ready, element: <h1>Workspace ready</h1> },
  ])
  expect(screen.getByRole('status')).toHaveTextContent('Preparing your workspace')
  expect(screen.getByText('Verifying session').closest('li')).toHaveTextContent('complete')
  expect(screen.getByText('Loading workspace').closest('li')).toHaveAttribute('aria-current', 'step')
  await act(async () => { finishNavigation(null) })
  expect(await screen.findByRole('heading', { name: 'Workspace ready' })).toBeVisible()
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
})

it.each([100, 6000])('keeps successful sign-in visible for at least five seconds with a %i ms request', async (requestMs) => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'performance'] })
  let finishLogin
  const request = new Promise((resolve) => { finishLogin = resolve })
  function SignInProvider({ children }) {
    const [user, setUser] = useState(null)
    async function login() { await request; setUser({ name: 'Admin' }) }
    return <AuthContext.Provider value={{ loading: false, user, login }}>{children}</AuthContext.Provider>
  }
  const router = createMemoryRouter([
    { path: '/login', element: <LoginPage /> },
    { path: '/', element: <h1>Workspace ready</h1> },
  ], { initialEntries: ['/login'] })
  render(<SignInProvider><RouterProvider router={router} /></SignInProvider>)
  fireEvent.submit(screen.getByRole('button', { name: 'Sign in' }).closest('form'))
  await act(async () => { await vi.advanceTimersByTimeAsync(requestMs) })
  expect(screen.getByRole('status')).toHaveTextContent('Signing you in')
  await act(async () => { finishLogin() })
  if (requestMs < 5000) {
    expect(screen.getByRole('status')).toHaveTextContent('Preparing your workspace')
    await act(async () => { await vi.advanceTimersByTimeAsync(5000 - requestMs - 1) })
    expect(screen.queryByRole('heading', { name: 'Workspace ready' })).not.toBeInTheDocument()
    await act(async () => { await vi.advanceTimersByTimeAsync(1) })
  }
  expect(screen.getByRole('heading', { name: 'Workspace ready' })).toBeVisible()
})

it('stops animation when unmounted', () => {
  const { unmount } = render(<RadialPulseLoader />)
  unmount()
  expect(cancelAnimationFrame).toHaveBeenCalledWith(7)
})

it('renders a static loader for reduced motion', () => {
  matchMedia.mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })
  render(<RadialPulseLoader text="Signing you in…" />)
  expect(requestAnimationFrame).not.toHaveBeenCalled()
  expect(screen.getByRole('status')).toHaveTextContent('Signing you in')
})
