import { useCallback, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../../lib/axios'
import { useAuth } from '../../auth/useAuth'
import { useResource } from '../../hooks/useResource'
import PageHeading from '../../components/workspace/PageHeading'
import Button from '../../components/ui/Button'
import StatePanel from '../../components/ui/StatePanel'
import InventoryForm, { InventoryField } from './InventoryForm'
import { forms, inventoryDefinitions } from './definitions'
import { purchaseActions, purchaseDefinitions, purchasePolicyForm } from '../purchases/definitions'
import { salesActions, salesDefinitions, salesPolicyForm, paymentMethodForm, paymentAction } from '../sales/definitions'
import { usePaymentMethods } from '../sales/usePaymentMethods'
import { manufacturingActions, manufacturingDefinitions, manufacturingPolicyForm } from '../manufacturing/definitions'
import { commercialActions } from '../commercial/definitions'
import ExpenseReceipts from '../accounting/ExpenseReceipts'
import { accountingActions, accountingDefinitions } from '../accounting/definitions'
import { label } from '../../workspaces/catalog'

const fieldLabels = {
  product_id: 'Product', warehouse_id: 'Warehouse', batch_id: 'Batch', batch_code: 'Batch',
  source_warehouse_id: 'Source warehouse', destination_warehouse_id: 'Destination warehouse',
  unit_id: 'Entered unit', original_quantity: 'Entered quantity', quantity: 'Base quantity',
  journal_id: 'Journal reference', transaction_id: 'Stock transaction', created_at: 'Recorded at',
  value: 'Stock value', expected_at_cutoff: 'Expected at count cutoff',
}

function columnLabel(key) {
  const name = key.split('.').at(-1)
  return fieldLabels[name] || label(name)
}

function display(row, key) {
  const value = key.split('.').reduce((data, field) => data?.[field], row)
  if (key === 'posted') return value ? 'Posted' : 'Draft'
  if (key === 'transaction_id') return value ? 'Posted' : 'Draft'
  if (value == null || value === '') return '—'
  if (key === 'unit_id') return row.unit_name || value
  if (key.endsWith('product_id')) return <Link className="text-teal-700 dark:text-teal-300" to={`/products/${value}`}>{row.product_name || value}</Link>
  if (key.endsWith('warehouse_id')) return <Link className="text-teal-700 dark:text-teal-300" to={`/warehouses/${value}`}>{row[key.replace('id', 'name')] || value}</Link>
  if (key === 'batch_id') return <Link className="text-teal-700 dark:text-teal-300" to={`/batches/${value}`}>{row.batch_code || value}</Link>
  if (key === 'batch_code' && row.order_reference) return <Link className="text-teal-700 dark:text-teal-300"
    to={`/batch-traceability?batch_id=${row.batch_id}`}>{value}</Link>
  if (key === 'batch_code' && row.batch_id) return display(row, 'batch_id')
  if (['account_id', 'parent_id'].includes(key)) return <Link className="text-teal-700 dark:text-teal-300" to={`/accounts/${value}`}>{row[key === 'parent_id' ? 'parent_label' : 'account_label'] || value}</Link>
  if (key === 'weekdays') return value.map((day) => ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][day]).join(', ')
  if (key === 'order_id' && (row.source_line_id || row.use)) return <Link className="text-teal-700 dark:text-teal-300" to={`/work-orders/${value}`}>{value}</Link>
  if (key === 'created_at') return new Date(value).toLocaleString()
  return String(value)
}

function Records({ resource, definition, data }) {
  if (!data.items.length) return <StatePanel state="empty">No records match these filters.</StatePanel>
  return <div className="erp-panel overflow-x-auto">
    <table className="w-full text-left text-sm">
      <thead className="border-b border-slate-500/25">
        <tr>{definition.columns.map((key) => <th key={key} scope="col" className="whitespace-nowrap px-4 py-3">{columnLabel(key)}</th>)}
          {definition.detail && <th scope="col" className="px-4 py-3">Details</th>}</tr>
      </thead>
      <tbody>{data.items.map((row, index) => <tr key={row.id || index} className="border-b border-slate-500/15 last:border-0">
        {definition.columns.map((key) => <td key={key} className="whitespace-nowrap px-4 py-3">{display(row, key)}</td>)}
        {definition.detail && <td className="px-4 py-3"><Link className="text-teal-700 dark:text-teal-300"
          to={`${resource.path}/${row.id}`}>View</Link></td>}
      </tr>)}</tbody>
    </table>
  </div>
}

function useInventoryRequest(path, params, permitted) {
  const get = useCallback(async (signal) => (await api.get(path, { params, signal })).data, [path, params])
  return useResource(get, permitted)
}

export function InventoryList({ resource }) {
  const definition = inventoryDefinitions[resource.id]
  const { can } = useAuth()
  const [locationParams] = useSearchParams()
  const [params, setParams] = useState(() => ({
    ...definition.params, page: 1,
    ...Object.fromEntries(definition.filters?.filter(({ name }) => locationParams.has(name))
      .map(({ name }) => [name, locationParams.get(name)]) || []),
  }))
  const [showForm, setShowForm] = useState(false)
  const [notice, setNotice] = useState('')
  const [showPurchasePolicy, setShowPurchasePolicy] = useState(false)
  const [alertHistory, setAlertHistory] = useState(false)
  const [salesEditor, setSalesEditor] = useState('')
  const salesResource = !!salesDefinitions[resource.id]
  const manufacturingResource = !!manufacturingDefinitions[resource.id]
  const [showManufacturingPolicy, setShowManufacturingPolicy] = useState(false)
  const accountingResource = !!accountingDefinitions[resource.id] || resource.id === 'commercial-notes'
  const administeringSales = resource.id === 'sales-invoices' && can('settings:update') && can('accounting:post')
  const canRead = can(resource.readPermission)
  const result = useInventoryRequest(definition.endpoint, params, canRead)
  const detailDefinition = alertHistory ? { ...definition, columns: [...definition.columns, 'active', 'created_at'] } : definition

  function changeFilter(name, value) {
    setParams((previous) => {
      const next = { ...previous, page: 1 }
      if (value) next[name] = value
      else delete next[name]
      return next
    })
  }

  return <>
    <PageHeading title={resource.title} back={purchaseDefinitions[resource.id] ? '/workspace/purchases' : salesResource ? '/workspace/sales' : accountingResource ? '/workspace/accounting' : manufacturingResource ? '/workspace/manufacturing' : '/workspace/inventory'}>
      {resource.id === 'work-orders' && can('settings:update') && can('accounting:post') &&
        <Button variant="secondary" onClick={() => setShowManufacturingPolicy(!showManufacturingPolicy)}>Manufacturing accounts</Button>}
      {resource.id === 'purchase-orders' && can('settings:update') && can('accounting:post') && <Button variant="secondary" onClick={() => setShowPurchasePolicy(!showPurchasePolicy)}>Purchase account mappings</Button>}
      {administeringSales && <>
        <Button variant="secondary" onClick={() => setSalesEditor(salesEditor === 'policy' ? '' : 'policy')}>Sales account mappings</Button>
        <Button variant="secondary" onClick={() => setSalesEditor(salesEditor === 'method' ? '' : 'method')}>Payment methods</Button>
      </>}
      {resource.id === 'stock' && can('settings:update') && can('accounting:post') && <Link className="erp-panel px-4 py-2 text-sm" to="/inventory-policy">Inventory policy</Link>}
      {definition.form && can(definition.form.permission) && (!definition.form.additionalPermission || can(definition.form.additionalPermission)) && <Button onClick={() => setShowForm(!showForm)}>{definition.form.action}</Button>}
    </PageHeading>
    {!canRead ? <StatePanel state="denied" /> : <>
      {resource.id === 'inventory-reconciliation' && <ReconciliationSummary />}
      {notice && <p className="mb-4 text-sm text-teal-700 dark:text-teal-300" role="status">{notice}</p>}
      {salesEditor === 'policy' && <SalesPolicyForm onDone={() => setSalesEditor('')} />}
      {salesEditor === 'method' && <InventoryForm form={paymentMethodForm} onCancel={() => setSalesEditor('')} onSaved={() => setSalesEditor('')} />}
      {showManufacturingPolicy && <ManufacturingPolicyForm onDone={() => setShowManufacturingPolicy(false)} />}
      {showPurchasePolicy && <PurchasePolicyForm onDone={() => setShowPurchasePolicy(false)} />}
      {showForm && <InventoryForm form={definition.form} onCancel={() => setShowForm(false)} onSaved={(data) => {
        const journal = data.journal_id ? `Saved. Journal reference ${data.journal_id}.` : 'Record saved.'
        setNotice(data.value == null ? journal : `${journal} Inventory value change ${data.currency} ${data.value}.`)
        setShowForm(false)
        result.retry()
      }} />}
      {!!definition.filters?.length && <div className="erp-panel mb-5 grid gap-4 p-4 sm:grid-cols-2 xl:grid-cols-3">
        {definition.filters.map((field) => <InventoryField key={field.name} field={{ ...field, optional: true }}
          suffix="-filter" value={params[field.name]} change={(value) => changeFilter(field.name, value)} />)}
      </div>}
      {resource.id === 'stock-alerts' && <label className="mb-4 flex items-center gap-2 text-sm"><input type="checkbox"
        checked={alertHistory} onChange={(event) => {
          setAlertHistory(event.target.checked)
          changeFilter('history', event.target.checked)
        }} /> Show alert history</label>}
      {result.status === 'ready' ? <>
        {result.data.total_value != null && <p className="mb-4 font-medium">Total inventory value {result.data.currency} {result.data.total_value}</p>}
        <Records resource={resource} definition={detailDefinition} data={result.data} />
        {!!result.data.total && <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
          <Button variant="secondary" disabled={params.page === 1} onClick={() => setParams({ ...params, page: params.page - 1 })}>Previous</Button>
          <span>Page {params.page} · {result.data.total} records</span>
          <Button variant="secondary" disabled={params.page * result.data.page_size >= result.data.total}
            onClick={() => setParams({ ...params, page: params.page + 1 })}>Next</Button>
        </div>}
      </> : <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>}
    </>}
  </>
}

function detailAction(resource, row, can) {
  if (resource.id === 'batches' && can('batches:update')) return { ...forms.batchStatus, path: `/batches/${row.id}`, defaults: { status: row.status } }
  if (resource.id === 'reservations' && row.status === 'active' && can('inventory:update')) {
    return { action: 'Release reservation', fields: [], path: `/inventory/reservations/${row.id}/release` }
  }
  if (resource.id === 'warehouse-transfers' && !row.transaction_id && can('inventory:post')) {
    return { ...forms.postDate, action: 'Post transfer', path: `/inventory/transfers/${row.id}/post` }
  }
  if (resource.id === 'physical-counts' && !row.transaction_id && can('inventory:post') && can('inventory:approve')) {
    return { ...forms.postDate, action: 'Finalize count', path: `/inventory/counts/${row.id}/finalize` }
  }
  if (row.transaction && !['purchase_receipt', 'purchase_return', 'sale_issue', 'sale_return'].includes(row.transaction.kind) && !row.transaction.reverses_id && can('inventory:reverse')) {
    return { ...forms.reversal, path: `/inventory/transactions/${row.transaction.id}/reverse` }
  }
}

export function InventoryDetail({ resource }) {
  const { id } = useParams()
  const definition = inventoryDefinitions[resource.id]
  const { can } = useAuth()
  const [destination, setDestination] = useState(null)
  const [selectedAction, setSelectedAction] = useState('')
  const [notice, setNotice] = useState('')
  const canRead = can(resource.readPermission)
  const sale = resource.id === 'sales-invoices'
  const purchase = resource.id === 'supplier-invoices'
  const methods = usePaymentMethods(canRead && (sale || purchase))
  const result = useInventoryRequest(`${definition.endpoint}/${id}`, undefined, canRead)
  if (!canRead) return <StatePanel state="denied" />
  if (result.status !== 'ready') return <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>
  const row = result.data
  const inventoryAction = detailAction(resource, row, can)
  const actions = inventoryAction ? [inventoryAction] : sale
    ? salesActions(row, methods.data || [], can)
    : purchaseActions(resource, row, can)
  actions.push(...accountingActions(resource, row, can), ...commercialActions(resource, row, can), ...manufacturingActions(resource, row, can))
  if (purchase && row.posted && Number(row.outstanding) > 0 && (can('purchases:post') || can('cash_bank:post'))) {
    actions.push(paymentAction(row, methods.data || [], 'purchase'))
  }
  const action = actions.find((entry) => entry.action === selectedAction)
  const lines = row.lines || row.allocations

  async function printInvoice() {
    setDestination(null)
    try {
      const { data } = await api.get(`/sales/invoices/${row.id}/print`, { responseType: 'text' })
      const url = URL.createObjectURL(new Blob([data], { type: 'text/html' }))
      setDestination({ url, label: 'Open printable invoice', temporary: true })
      setNotice('Print preview ready.')
      window.setTimeout(() => URL.revokeObjectURL(url), 60000)
    } catch (error) {
      setNotice(error.userMessage || 'Unable to load the printable invoice.')
    }
  }
  return <>
    <Link className="mb-4 inline-block text-sm text-teal-700 dark:text-teal-300" to={resource.path}>Back to {resource.title.toLowerCase()}</Link>
    <PageHeading title={row.code || row.reference || row.number || row.transaction?.reference || resource.title}>
      {sale && <Button variant="secondary" onClick={printInvoice}>Prepare print preview</Button>}
      {actions.map((entry) => <Button key={entry.action} onClick={() => setSelectedAction(selectedAction === entry.action ? '' : entry.action)}>{entry.action}</Button>)}
    </PageHeading>
    {resource.id === 'bank-reconciliation' && row.bank_import_id && <div className="mb-4 flex gap-4 text-sm text-teal-700 dark:text-teal-300">
      <Link to={`/bank-imports/${row.bank_import_id}`}>View statement lines</Link>
      <span role="status">{row.match_groups ?? 0} matched groups</span>
      <Link to={`/bank-book?account_id=${row.account_id}&as_of=${row.as_of}`}>Find bank ledger lines</Link>
    </div>}
    {notice && <p className="mb-4 text-sm" role="status">{notice}
      {destination?.temporary && <> <a className="text-teal-700 dark:text-teal-300" href={destination.url} target="_blank" rel="noopener noreferrer">{destination.label}</a></>}
      {destination && !destination.temporary && <> <Link className="text-teal-700 dark:text-teal-300" to={destination.path}>{destination.label}</Link></>}
    </p>}
    {action && <InventoryForm key={action.action} form={action} initial={action.initial} onCancel={() => setSelectedAction('')} onSaved={(data) => {
      setNotice(data.reference || data.number ? `${data.reference || data.number} saved.` : 'Action completed.')
      if (action.path === '/purchases/receipts') setDestination({ path: `/goods-receipts/${data.id}`, label: 'View receipt' })
      else if (action.path === '/purchases/invoices') setDestination({ path: `/supplier-invoices/${data.id}`, label: 'View supplier invoice' })
      else if (action.path.startsWith('/purchases/returns')) setDestination({ path: `/purchase-returns/${data.id}`, label: 'View purchase return' })
      else if (action.path === '/sales/returns') setDestination({ path: `/sales-returns/${data.id}`, label: 'View sales return' })
      else setDestination(null)
      setSelectedAction('')
      result.retry()
    }} />}
    <dl className="erp-panel mb-6 grid gap-4 p-5 sm:grid-cols-2">
      {[...new Set([...definition.columns, ...(sale ? ['due_date', 'subtotal', 'tax', 'profit', 'refunded', 'advance_applied', 'note_adjustment'] : purchase ? ['discount', 'tax', 'reimbursed', 'advance_applied', 'note_adjustment'] : []), ...(row.reason ? ['reason'] : []), ...(row.transaction ? ['transaction.reason', 'id'] : [])])].map((key) => <div key={key} className="min-w-0">
        <dt className="text-sm text-slate-500">{key === 'id' ? 'Movement ID' : columnLabel(key)}</dt>
        <dd className="mt-1 break-all text-sm font-medium">{display(row, key)}</dd>
      </div>)}
    </dl>
    {resource.id === 'batches' && <div className="mb-6 flex flex-wrap gap-4 text-sm">
      <Link className="text-teal-700 dark:text-teal-300" to={`/stock?batch_id=${row.id}`}>View batch stock</Link>
      <Link className="text-teal-700 dark:text-teal-300" to={`/stock-movements?batch_id=${row.id}`}>View batch movements</Link>
    </div>}
    {resource.id === 'goods-receipts' && row.freight_invoice_id && <Link
      className="mb-4 inline-block text-teal-700 dark:text-teal-300" to={`/supplier-invoices/${row.freight_invoice_id}`}>View carrier payable</Link>}
    {resource.id === 'commercial-notes' && row.sale_id && can('sales:read') && <Link
      className="mb-4 mr-4 inline-block text-teal-700 dark:text-teal-300" to={`/sales-invoices/${row.sale_id}`}>View sales invoice</Link>}
    {resource.id === 'commercial-notes' && row.supplier_invoice_id && can('purchases:read') && <Link
      className="mb-4 mr-4 inline-block text-teal-700 dark:text-teal-300" to={`/supplier-invoices/${row.supplier_invoice_id}`}>View supplier invoice</Link>}
    {resource.id === 'advances' && row.commercial_note_id && can('credit_debit:read') && <Link
      className="mb-4 inline-block text-teal-700 dark:text-teal-300" to={`/commercial-notes/${row.commercial_note_id}`}>View originating note</Link>}
    {resource.id === 'commercial-notes' && (row.reverses_id || row.reversed_by_id) && <Link
      className="mb-4 inline-block text-teal-700 dark:text-teal-300" to={`/commercial-notes/${row.reverses_id || row.reversed_by_id}`}>
      {row.reverses_id ? 'View original note' : 'View reversal'}
    </Link>}
    {resource.id === 'expenses' && row.supplier_invoice_id && can('purchases:read') &&
      <Link className="mb-4 inline-block text-teal-700 dark:text-teal-300" to={`/supplier-invoices/${row.supplier_invoice_id}`}>View supplier payable</Link>}
    {resource.id === 'expenses' && <ExpenseReceipts expenseId={row.id} />}
    {!!row.payments?.length && <section className="erp-panel mb-6 space-y-3 p-5">
      <h2 className="font-semibold">Posted payments</h2>
      <ul className="space-y-2 text-sm">{row.payments.map((payment) => <li key={payment.id} className="flex flex-wrap justify-between gap-2 border-t border-slate-500/25 pt-2">
        <span>{payment.reference} · {payment.accounting_date}</span><span>{row.currency} {payment.amount}</span>
      </li>)}</ul>
    </section>}
    {row.costs && <section className="erp-panel mb-6 space-y-4 p-5">
      <h2 className="font-semibold">Production costs</h2>
      <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Object.entries(row.costs).map(([name, value]) => <div key={name}>
          <dt className="text-sm text-slate-500">{columnLabel(name)}</dt><dd className="font-medium tabular-nums">{value}</dd>
        </div>)}
      </dl>
    </section>}
    {!!row.versions?.length && <section className="erp-panel mb-6 space-y-4 p-5">
      <h2 className="font-semibold">Recipe versions</h2>
      {row.versions.map((version) => <div key={version.id} className="border-t border-slate-500/25 pt-3">
        <h3 className="font-semibold">Version {version.version} · {version.approved ? 'Approved' : 'Draft'}</h3>
        <p className="text-sm">Yield {version.yield_quantity}</p>
        <ul className="mt-2 space-y-1 text-sm">{version.lines.map((line) => <li key={line.id}>
          {line.product_name} · {line.quantity} {line.unit_name} · {line.base_quantity} base units
        </li>)}</ul>
      </div>)}
    </section>}
    {row.output_quantities && <section className="erp-panel mb-6 space-y-4 p-5">
      <h2 className="font-semibold">Output batches</h2>
      <dl className="grid gap-3 sm:grid-cols-3 xl:grid-cols-5">
        {Object.entries(row.output_quantities).map(([name, value]) => <div key={name}>
          <dt className="text-sm text-slate-500">{columnLabel(name)}</dt>
          <dd className="font-medium tabular-nums">{value} base units</dd>
        </div>)}
      </dl>
      {row.outputs.length === 0 && <p className="text-sm">No output recorded.</p>}
      <ul className="space-y-3">{row.outputs.map((output) => <li key={output.id} className="border-t border-slate-500/25 pt-3">
        <Link className="font-semibold text-teal-700 dark:text-teal-300" to={`/batch-traceability?batch_id=${output.batch_id}`}>{output.batch_code}</Link>
        <p className="text-sm">{output.produced_on} · {output.quantity} base units · {output.disposition ? label(output.disposition) : 'Awaiting inspection'}
          {' · '}{label(output.batch_status)}
          {output.expiry_date && ` · Expires ${output.expiry_date}`}</p>
      </li>)}</ul>
    </section>}
    {!!row.quality_history?.length && <section className="erp-panel mb-6 space-y-4 p-5">
      <h2 className="font-semibold">Quality history</h2>
      <ul className="space-y-3 text-sm">{row.quality_history.map((check) => <li key={check.id} className="border-t border-slate-500/25 pt-3">
        <p className="font-semibold">{row.outputs.find((output) => output.id === check.output_id)?.batch_code} · {check.accounting_date} · {label(check.disposition)}</p>
        <p>{check.checks.map((result) => `${result.name} (${result.passed ? 'pass' : 'fail'})`).join(', ')}</p>
        <p>{check.notes}</p>
      </li>)}</ul>
    </section>}
    {!!lines?.length && <section className="erp-panel space-y-4 p-5"><h2 className="font-semibold">{['work-orders', 'material-availability'].includes(resource.id) ? 'Materials and reservations' : resource.id === 'production-schedules' ? 'Schedule exceptions' : 'Lines'}</h2>
      {lines.map((line, index) => <dl key={index} className="grid gap-3 border-t border-slate-500/25 pt-3 sm:grid-cols-2">
        {Object.keys(line).filter((key) => !key.endsWith('_name') && !['batch_code', 'allocations', 'business_id', 'tolerance_remaining'].includes(key)).map((key) => <div key={key}><dt className="text-sm text-slate-500">
          {['warehouse-transfers', 'purchase-orders'].includes(resource.id) && key === 'quantity' ? 'Entered quantity' : columnLabel(key)}</dt>
          <dd className="break-all text-sm">{display(line, key)}</dd></div>)}
      </dl>)}
    </section>}
  </>
}

function ManufacturingPolicyForm({ onDone }) {
  const result = useInventoryRequest('/manufacturing/policy', undefined, true)
  if (result.status !== 'ready') return <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>
  return <InventoryForm form={manufacturingPolicyForm} initial={result.data} onCancel={onDone} onSaved={onDone} />
}

function SalesPolicyForm({ onDone }) {
  const result = useInventoryRequest('/sales/policy', undefined, true)
  if (result.status !== 'ready') return <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>
  return <InventoryForm form={salesPolicyForm} initial={result.data} onCancel={onDone} onSaved={onDone} />
}

function PurchasePolicyForm({ onDone }) {
  const result = useInventoryRequest('/purchases/policy', undefined, true)
  if (result.status !== 'ready') return <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>
  return <InventoryForm form={purchasePolicyForm} initial={result.data} onCancel={onDone} onSaved={onDone} />
}

function ReconciliationSummary() {
  const result = useInventoryRequest('/inventory/reconciliation', undefined, true)
  if (result.status !== 'ready') return <div className="mb-5"><StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel></div>
  const data = result.data
  return <dl className="erp-panel mb-5 grid gap-4 p-5 sm:grid-cols-2 xl:grid-cols-4">
    {[
      ['Stock ledger value', `${data.currency} ${data.stock_value}`],
      ['Posted inventory value', data.journal_value == null ? 'Configure inventory accounts' : `${data.currency} ${data.journal_value}`],
      ['Value difference', data.value_difference ?? '—'],
      ['Stock records with differences', data.balance_differences],
      ['Transactions with journal differences', data.journal_differences ?? '—'],
    ].map(([title, value]) => <div key={title}><dt className="text-sm text-slate-500">{title}</dt><dd className="mt-1 font-medium">{value}</dd></div>)}
  </dl>
}

export function InventoryPolicy() {
  const { can } = useAuth()
  const [editor, setEditor] = useState('')
  const [notice, setNotice] = useState('')
  const allowed = can('settings:update') && can('accounting:post')
  const result = useInventoryRequest('/inventory/policy', undefined, allowed)
  if (!allowed) return <StatePanel state="denied" />
  return <>
    <PageHeading title="Inventory policy" back="/workspace/inventory">
      {can('chart_of_accounts:create') && <Button variant="secondary" onClick={() => setEditor('accounts')}>Create account</Button>}
      <Button onClick={() => setEditor('policy')}>Edit account mappings</Button>
    </PageHeading>
    {notice && <p className="mb-4 text-sm" role="status">{notice}</p>}
    {result.status === 'ready' ? <>
      <dl className="erp-panel mb-6 grid gap-4 p-5 sm:grid-cols-2">
        {['valuation', 'allocation', 'negative_stock', 'asset_account_id', 'opening_account_id', 'adjustment_account_id'].map((key) => <div key={key}>
          <dt className="text-sm text-slate-500">{columnLabel(key)}</dt><dd className="break-all text-sm">{display(result.data, key)}</dd>
        </div>)}
      </dl>
      {editor && <InventoryForm key={editor} form={forms[editor]} initial={editor === 'policy' ? result.data : undefined}
        onCancel={() => setEditor('')} onSaved={() => {
          setNotice(editor === 'policy' ? 'Inventory policy saved.' : 'Account created.')
          setEditor('')
          result.retry()
        }} />}
    </> : <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>}
  </>
}
