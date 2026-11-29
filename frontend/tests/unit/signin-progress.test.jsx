import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import AuthProvider from '../../src/auth/AuthProvider'
import LoginPage from '../../src/pages/LoginPage'
import { api } from '../../src/lib/axios'

vi.mock('../../src/components/ui/RadialPulseLoader', () => ({ default: () => null }))
vi.mock('../../src/lib/axios', () => {
  let listener
  return {
    api: { post: vi.fn() },
    refreshSession: vi.fn(async () => { throw new Error('No session') }),
    onSessionChange: (callback) => { listener = callback; return () => { listener = null } },
    setSession: (data) => listener?.(data?.user),
  }
})
afterEach(() => vi.useRealTimers())

function deferred() {
  let resolve, reject
  const promise = new Promise((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

async function startSignIn(workspace) {
  const login = deferred()
  api.post.mockReturnValueOnce(login.promise)
  const router = createMemoryRouter([
    { path: '/login', element: <LoginPage /> },
    { path: '/saved-page', loader: () => workspace.promise, element: <h1>Workspace content</h1>, errorElement: <h1>Workspace error</h1> },
  ], { initialEntries: [{ pathname: '/login', state: { from: '/saved-page' } }] })
  const openWorkspace = vi.fn(async (path) => {
    await router.navigate(path, { replace: true })
    if (router.state.errors) throw new Error('Navigation failed')
  })
  await act(async () => {
    render(<AuthProvider openWorkspace={openWorkspace}><RouterProvider router={router} /></AuthProvider>)
  })
  fireEvent.submit(screen.getByRole('button', { name: 'Sign in' }).closest('form'))
  return { login, openWorkspace }
}

function expectSteps(states) {
  const steps = within(screen.getByRole('list', { name: 'Sign-in progress' })).getAllByRole('listitem')
  states.forEach((state, index) => expect(steps[index]).toHaveClass(`is-${state}`))
}

it.each([100, 6000])('completes all steps before revealing the workspace after a %i ms sign-in', async (requestMs) => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'performance'] })
  const workspace = deferred()
  const { login, openWorkspace } = await startSignIn(workspace)
  expectSteps(['current', 'pending', 'pending'])
  await act(async () => { await vi.advanceTimersByTimeAsync(requestMs); login.resolve({ data: { user: { name: 'Admin' } } }) })
  expect(openWorkspace).toHaveBeenCalledWith('/saved-page')
  expectSteps(['complete', 'current', 'pending'])
  await act(async () => { await vi.advanceTimersByTimeAsync(700) })
  // Time alone must not complete a route that is still loading.
  expectSteps(['complete', 'current', 'pending'])
  await act(async () => { workspace.resolve(null) })
  expectSteps(['complete', 'complete', 'current'])
  expect(screen.queryByRole('heading', { name: 'Workspace content' })).not.toBeInTheDocument()
  const readyDuration = Math.max(600, 4200 - requestMs - 700)
  await act(async () => { await vi.advanceTimersByTimeAsync(readyDuration) })
  expectSteps(['complete', 'complete', 'complete'])
  expect(screen.getByRole('status')).toHaveAttribute('aria-busy', 'false')
  await act(async () => { await vi.advanceTimersByTimeAsync(799) })
  expect(screen.getByRole('heading', { name: 'Ready to work' })).toBeVisible()
  await act(async () => { await vi.advanceTimersByTimeAsync(1) })
  expect(screen.getByRole('heading', { name: 'Workspace content' })).toBeVisible()
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
  expect(performance.now()).toBeGreaterThanOrEqual(5000)
})

it('returns to the form immediately on failed authentication without completing steps', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'performance'] })
  const { login, openWorkspace } = await startSignIn(deferred())
  await act(async () => { login.reject({ userMessage: 'Invalid credentials' }) })
  expect(openWorkspace).not.toHaveBeenCalled()
  expect(screen.getByRole('alert')).toHaveTextContent('Invalid credentials')
  expect(screen.queryByRole('list', { name: 'Sign-in progress' })).not.toBeInTheDocument()
  expect(performance.now()).toBe(0)
})

it('reveals navigation errors without showing successful completion', async () => {
  const workspace = deferred()
  const { login } = await startSignIn(workspace)
  await act(async () => { login.resolve({ data: { user: { name: 'Admin' } } }) })
  expectSteps(['complete', 'current', 'pending'])
  await act(async () => { workspace.reject(new Error('Route unavailable')) })
  expect(screen.getByRole('heading', { name: 'Workspace error' })).toBeVisible()
  expect(screen.queryByRole('list', { name: 'Sign-in progress' })).not.toBeInTheDocument()
})
