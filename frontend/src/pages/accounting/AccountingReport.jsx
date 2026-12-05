import { useCallback, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useAuth } from '../../auth/useAuth'
import Button from '../../components/ui/Button'
import StatePanel from '../../components/ui/StatePanel'
import PageHeading from '../../components/workspace/PageHeading'
import { useResource } from '../../hooks/useResource'
import { api } from '../../lib/axios'
import { label } from '../../workspaces/catalog'
import { InventoryField } from '../inventory/InventoryForm'
import { accountingReports } from './reportDefinitions'

const columnLabels = { date: 'Accounting date', code: 'Account code', name: 'Account name', id: 'Ledger line ID' }
const ledgerColumns = ['date', 'code', 'name', 'source_type', 'debit', 'credit', 'running_balance', 'id']
const agingColumns = ['reference', 'party_name', 'accounting_date', 'due_date', 'aging_bucket', 'total', 'paid', 'credited', 'note_adjustment', 'outstanding']

function Title({ name }) {
  return columnLabels[name] || label(name)
}

function Summary({ values, title }) {
  if (!values || !Object.keys(values).length) return null
  return <section className="erp-panel mb-5 p-5">
    <h2 className="mb-4 font-semibold">{title}</h2>
    <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{Object.entries(values).map(([name, value]) =>
      <div key={name}><dt className="text-sm text-slate-600 dark:text-slate-300"><Title name={name} /></dt>
        <dd className="mt-1 font-semibold tabular-nums">{value}</dd></div>)}</dl>
  </section>
}

function ReportTable({ rows, columns }) {
  if (!rows.length) return <StatePanel state="empty">No posted records match the selected filters.</StatePanel>
  return <div className="erp-panel overflow-x-auto"><table className="w-full text-left text-sm">
    <thead><tr>{columns.map((name) => <th key={name} scope="col" className="whitespace-nowrap px-4 py-3"><Title name={name} /></th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={row.id || row.account_id || row.category || index} className="border-t border-slate-500/20">
      {columns.map((name) => <td key={name} className="whitespace-nowrap px-4 py-3 tabular-nums">{row[name] ?? '—'}</td>)}
    </tr>)}</tbody>
  </table></div>
}

export default function AccountingReport({ resource }) {
  const definition = accountingReports[resource.id]
  const { can } = useAuth()
  const [query] = useSearchParams()
  const [filters, setFilters] = useState(() => Object.fromEntries(
    ['as_of', 'from_date', 'account_id', 'party_id'].filter((key) => query.has(key)).map((key) => [key, query.get(key)]),
  ))
  const permitted = can(resource.readPermission)
  const enabled = permitted && (!definition.party || Boolean(filters.party_id))
  const load = useCallback(async (signal) => (await api.get(definition.endpoint, { params: filters, signal })).data, [definition.endpoint, filters])
  const result = useResource(load, enabled)
  function change(name, value) {
    setFilters((current) => {
      const next = { ...current, page: 1 }
      if (value) next[name] = value
      else delete next[name]
      return next
    })
  }

  const data = result.data
  const columns = definition.ledger ? ledgerColumns : definition.aging ? agingColumns
    : resource.id === 'cash-flow' ? ['category', 'amount']
      : ['code', 'name', 'kind', ...(resource.id === 'trial-balance' ? ['debit', 'credit'] : ['balance'])]
  return <>
    <PageHeading title={resource.title} back="/workspace/accounting" />
    {!permitted ? <StatePanel state="denied" /> : <>
      <div className="erp-panel mb-5 grid gap-4 p-4 sm:grid-cols-2">
        {definition.party && <InventoryField field={{ name: 'party_id', label: 'Party', type: 'reference',
          options: definition.party, optional: true }} value={filters.party_id} change={(value) => change('party_id', value)} />}
        {definition.account && can('chart_of_accounts:read') && <InventoryField field={{ name: 'account_id', label: 'Account', type: 'reference',
          options: '/accounting/accounts', optional: true }} value={filters.account_id} change={(value) => change('account_id', value)} />}
        {definition.dateRange && <InventoryField field={{ name: 'from_date', label: 'From date', type: 'date', optional: true }}
          value={filters.from_date} change={(value) => change('from_date', value)} />}
        <InventoryField field={{ name: 'as_of', label: 'As of date', type: 'date', optional: true }}
          value={filters.as_of} change={(value) => change('as_of', value)} />
      </div>
      {!enabled ? <StatePanel state="empty">Choose a party to view its posted invoices and settlements.</StatePanel>
        : result.status !== 'ready' ? <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>
          : <>
            <Summary title="Statement totals" values={data.totals} />
            <Summary title="Outstanding by days overdue" values={data.aging} />
            {definition.ledger && definitionsForBalances(filters, definition) && <Summary title="Ledger balances"
              values={{ opening_balance: data.opening_balance, closing_balance: data.closing_balance }} />}
            <ReportTable rows={data.items} columns={columns.filter((name) => name !== 'running_balance' || definitionsForBalances(filters, definition))} />
            {!!data.movements?.length && <section className="mt-6">
              <h2 className="mb-3 font-semibold">Dated party activity</h2>
              <ReportTable rows={data.movements} columns={['date', 'event', 'reference', 'amount', 'running_balance']} />
            </section>}
            {!!data.control_reconciliation?.length && <section className="mt-6">
              <h2 className="mb-3 font-semibold">Control account reconciliation</h2>
              <ReportTable rows={data.control_reconciliation} columns={[...(data.control_reconciliation[0].control ? ['control'] : []), 'account_id', 'ledger', 'subledger', 'difference']} />
            </section>}
            {!!data.page_size && <div className="mt-4 flex items-center gap-3">
              <Button variant="secondary" disabled={data.page <= 1} onClick={() => setFilters({ ...filters, page: data.page - 1 })}>Previous</Button>
              <span>Page {data.page}</span>
              <Button variant="secondary" disabled={data.page * data.page_size >= data.total}
                onClick={() => setFilters({ ...filters, page: data.page + 1 })}>Next</Button>
            </div>}
          </>}
    </>}
  </>
}

function definitionsForBalances(filters, definition) {
  return Boolean(filters.account_id || definition.endpoint.includes('/cash-bank-books/'))
}
