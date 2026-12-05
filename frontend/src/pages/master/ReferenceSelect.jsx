import { useCallback, useState } from 'react'
import { api } from '../../lib/axios'
import { useResource } from '../../hooks/useResource'

export default function ReferenceSelect({ field, value, onChange, disabled = false, error, productId, eligibleOnly }) {
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const load = useCallback(async (signal) => {
    const { data } = await api.get(field.endpoint, { params: { q: query, page, page_size: 25, product_id: productId }, signal })
    // Retain a selected value even when it is outside this search page.
    let selected = data.items.find((row) => row.id === value)
    if (value && !selected && !field.endpoint.endsWith('/eligible-invoices') && !field.endpoint.startsWith('/accounting/party-options/') && !field.endpoint.startsWith('/commercial-notes/invoice-options/') && !field.endpoint.startsWith('/manufacturing/options/') && !['/parties', '/account-options', '/sales/warehouse-options', '/sales/batch-options', '/accounting/advance-parties', '/accounting/expense-suppliers', '/accounting/reminder-customers', '/manufacturing/cost-sources'].includes(field.endpoint)) {
      selected = (await api.get(`${field.endpoint}/${value}`, { signal })).data
    }
    return { ...data, items: selected && !data.items.some((row) => row.id === selected.id) ? [selected, ...data.items] : data.items }
  }, [field.endpoint, query, page, value, productId])
  const result = useResource(load, !disabled || !!value)
  const id = `ref-${field.name}`
  return <div>
    <label className="mb-1.5 block text-sm font-medium" htmlFor={id}>{field.label}{field.required ? ' *' : ''}</label>
    {!disabled && <input className="erp-input mb-2" aria-label={`Search ${field.label.toLowerCase()} options`} placeholder={field.placeholder || 'Search available records…'} value={query} onChange={(event) => { setQuery(event.target.value); setPage(1) }} />}
    <select id={id} className="erp-input" value={value || ''} onChange={(event) => onChange(event.target.value)} disabled={disabled || result.status === 'loading'} aria-invalid={!!error}>
      <option value="">{result.status === 'loading' ? 'Loading…' : 'Choose a record'}</option>
      {value && !result.data?.items.some((row) => row.id === value) && <option value={value}>Selected record</option>}
      {(result.data?.items || []).map((row) => <option key={row.id} value={row.id}
        disabled={eligibleOnly && row.effective_status !== 'eligible'}>{row.name || row.sku || row.code || row.reference || row.id}{row.active === false ? ' (inactive)' : ''}{row.effective_status && row.effective_status !== 'eligible' ? ` (${row.effective_status})` : ''}</option>)}
    </select>
    {result.status === 'error' && <p role="alert" className="mt-1 text-sm text-red-600">{result.error.userMessage || 'Unable to load choices.'} <button type="button" onClick={result.retry}>Retry</button></p>}
    {result.data?.total > 25 && !disabled && <div className="mt-1 flex gap-4 text-xs"><button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous choices</button><span>Page {page}</span><button type="button" disabled={page * 25 >= result.data.total} onClick={() => setPage(page + 1)}>More choices</button></div>}
    {error && <p className="mt-1 text-sm text-red-600">{error.message}</p>}
  </div>
}
