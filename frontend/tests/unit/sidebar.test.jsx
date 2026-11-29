import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { expect, it, vi } from 'vitest'
import Sidebar from '../../src/components/layout/Sidebar'
import { AuthContext } from '../../src/auth/useAuth'
import { resources } from '../../src/workspaces/catalog'

const product = resources.find((resource) => resource.id === 'products')
function renderSidebar({ path = '/', can = () => true, open = false, onClose = vi.fn() } = {}) {
  render(<AuthContext.Provider value={{ can, user: { name: 'Test Administrator', roles: ['Super Admin'] } }}>
    <MemoryRouter initialEntries={[path]}><Sidebar open={open} onClose={onClose} /></MemoryRouter>
  </AuthContext.Provider>)
  return screen.getByRole('navigation', { name: 'Workspace navigation' })
}

it('highlights the parent workspace on a resource detail page', () => {
  const nav = renderSidebar({ path: `${product.path}/123/edit` })
  expect(within(nav).getByRole('link', { name: 'Master data' })).toHaveClass('is-active')
  expect(within(nav).getByRole('link', { name: 'Dashboard' })).not.toHaveClass('is-active')
})

it('normalizes search, matches categories, and restores navigation when cleared', () => {
  const nav = renderSidebar()
  const input = screen.getByLabelText('Find a workspace', { selector: '#module-search' })
  fireEvent.change(input, { target: { value: '  MASTER   products  ' } })
  expect(within(nav).getByRole('link', { name: /Products Master data/ })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Clear workspace search' }))
  expect(input).toHaveFocus()
  expect(within(nav).getByRole('link', { name: 'Dashboard' })).toBeInTheDocument()
  fireEvent.change(input, { target: { value: '   ' } })
  expect(within(nav).getByRole('link', { name: 'Dashboard' })).toBeInTheDocument()
})

it('does not reveal restricted resources or groups in search', () => {
  const nav = renderSidebar({ can: () => false })
  expect(within(nav).queryByRole('link', { name: 'Master data' })).not.toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('Find a workspace', { selector: '#module-search' }), { target: { value: 'products' } })
  expect(within(nav).queryByRole('link')).not.toBeInTheDocument()
  expect(within(nav).getByRole('status')).toHaveTextContent('0 results')
  expect(within(nav).getByText('No matching workspaces')).toBeInTheDocument()
})

it('closes mobile navigation after selecting a result', () => {
  const onClose = vi.fn()
  renderSidebar({ open: true, onClose })
  const dialog = screen.getByRole('dialog', { name: 'Navigation' })
  fireEvent.change(within(dialog).getByLabelText('Find a workspace'), { target: { value: 'products' } })
  fireEvent.click(within(dialog).getByRole('link', { name: /Products Master data/ }))
  expect(onClose).toHaveBeenCalledOnce()
})
