import { useCallback, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useAuth } from '../../auth/useAuth'
import PageHeading from '../../components/workspace/PageHeading'
import StatePanel from '../../components/ui/StatePanel'
import { useResource } from '../../hooks/useResource'
import { api } from '../../lib/axios'
import { label } from '../../workspaces/catalog'
import { InventoryField } from '../inventory/InventoryForm'

function WorkOrders({ orders }) {
  if (!orders.length) return <p className="text-sm">No work orders in this period.</p>
  return <ul className="space-y-3">{orders.map((order) => <li key={order.id} className="border-b border-slate-500/20 pb-3 last:border-0">
    <Link className="font-semibold text-teal-700 dark:text-teal-300" to={`/work-orders/${order.id}`}>{order.reference}</Link>
    <p className="text-sm">{order.planned_date} · {order.product_name} · {order.quantity} base units · {label(order.status)}</p>
  </li>)}</ul>
}

export default function ManufacturingOverview({ daily = false }) {
  const { can } = useAuth()
  const permitted = can('production_planning:read')
  const [filters, setFilters] = useState({})
  const endpoint = daily ? '/manufacturing/daily-summary' : '/manufacturing/calendar'
  const load = useCallback(async (signal) => (await api.get(endpoint, { params: filters, signal })).data, [endpoint, filters])
  const result = useResource(load, permitted)
  const dates = daily ? [['day', 'Production date']] : [['starts_on', 'Start date'], ['ends_on', 'End date']]
  return <>
    <PageHeading title={daily ? 'Daily production' : 'Production calendar'} back="/workspace/manufacturing" />
    {!permitted ? <StatePanel state="denied" /> : <>
      <div className="erp-panel mb-5 grid gap-4 p-4 sm:grid-cols-2">{dates.map(([name, title]) => <InventoryField
        key={name} field={{ name, label: title, type: 'date', optional: true }} value={filters[name]}
        change={(value) => setFilters((previous) => ({ ...previous, [name]: value || undefined }))} />)}</div>
      {result.status !== 'ready' ? <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>
        : <div className="grid gap-5 lg:grid-cols-2">
          <section className="erp-panel space-y-3 p-5"><h2 className="font-semibold">Work orders</h2>
            <p className="text-sm text-slate-500">{daily ? result.data.day : `${result.data.starts_on} to ${result.data.ends_on}`}</p>
            <WorkOrders orders={result.data.orders} />
          </section>
          {daily ? <section className="erp-panel space-y-3 p-5"><h2 className="font-semibold">Recorded activity</h2>
            <h3 className="text-sm font-medium">Material issues</h3>
            {!result.data.consumption.length && <p className="text-sm">No material issued on this date.</p>}
            <ul className="space-y-2">{result.data.consumption.map((issue) => <li key={issue.id} className="text-sm">
              <Link className="text-teal-700 dark:text-teal-300" to={`/work-orders/${issue.order_id}`}>{issue.order_reference}</Link>
              {' · '}{issue.product_name} · {issue.quantity} base units · {label(issue.use)}
            </li>)}</ul>
            <h3 className="text-sm font-medium">Output batches</h3>
            {!result.data.outputs.length && <p className="text-sm">No output recorded on this date.</p>}
            <ul className="space-y-2">{result.data.outputs.map((output) => <li key={output.id} className="text-sm">
              <Link className="text-teal-700 dark:text-teal-300" to={`/batch-traceability?batch_id=${output.batch_id}`}>{output.batch_code}</Link>
              {' · '}{output.quantity} base units · {output.disposition ? label(output.disposition) : 'Awaiting inspection'}
            </li>)}</ul>
          </section> : <section className="erp-panel space-y-3 p-5"><h2 className="font-semibold">Scheduled occurrences</h2>
            {!result.data.pending.length ? <p className="text-sm">No ungenerated occurrences in this period.</p>
              : <ul className="space-y-2">{result.data.pending.map((item) => <li key={`${item.schedule_id}-${item.day}`} className="text-sm">
                {item.day} · <Link className="text-teal-700 dark:text-teal-300" to={`/production-schedules/${item.schedule_id}`}>{item.name}</Link>
              </li>)}</ul>}
          </section>}
        </div>}
    </>}
  </>
}

export function BatchTraceability() {
  const { can } = useAuth()
  const permitted = can('batches:read')
  const [query] = useSearchParams()
  const [batch, setBatch] = useState(() => query.get('batch_id') || '')
  const load = useCallback(async (signal) => (await api.get(`/batches/${batch}/traceability`, { signal })).data, [batch])
  const result = useResource(load, permitted && Boolean(batch))
  const data = result.data
  const metrics = ['remaining_quantity', 'sold_quantity', 'returned_quantity', 'damaged_quantity',
    'net_revenue', 'net_cost_of_sales', 'recorded_losses', 'profit']
  return <>
    <PageHeading title="Batch traceability" back="/workspace/manufacturing" />
    {!permitted ? <StatePanel state="denied" /> : <>
      <div className="erp-panel mb-5 p-5"><InventoryField field={{ name: 'batch_id', label: 'Batch', type: 'reference', options: '/batches' }}
        value={batch} change={setBatch} /></div>
      {!batch ? <StatePanel state="empty">Choose a batch to see where it came from and where it was used.</StatePanel>
        : result.status !== 'ready' ? <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>
          : <>
            <section className="erp-panel mb-5 space-y-4 p-5">
              <h2 className="font-semibold">{data.batch.code}</h2>
              <p className="text-sm">{label(data.batch.status)} · Produced or received {data.batch.received_date}
                {data.batch.expiry_date && ` · Expires ${data.batch.expiry_date}`}
                {data.production && <> · <Link className="text-teal-700 dark:text-teal-300" to={`/work-orders/${data.production.order_id}`}>View production order</Link></>}
              </p>
              <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                {data.production && <>
                  <div><dt className="text-sm text-slate-500">Produced quantity</dt><dd className="font-medium tabular-nums">{data.production.quantity}</dd></div>
                  <div><dt className="text-sm text-slate-500">Production cost</dt><dd className="font-medium tabular-nums">
                    {data.production.finalized_on ? data.production.cost : 'Pending finalization'}
                  </dd></div>
                </>}
                {metrics.map((key) => <div key={key}>
                <dt className="text-sm text-slate-500">{label(key)}</dt><dd className="font-medium tabular-nums">{data[key]}</dd>
              </div>)}</dl>
            </section>
            <div className="grid gap-5 lg:grid-cols-2">
              <section className="erp-panel space-y-3 p-5"><h2 className="font-semibold">Supplier receipts and material inputs</h2>
                {!data.supplier_receipts.length && !data.upstream.length && <p className="text-sm">No linked supplier receipts or inputs.</p>}
                <ul className="space-y-2 text-sm">
                  {data.supplier_receipts.map((row) => <li key={row.receipt_line_id}>{row.reference} · {row.quantity} base units</li>)}
                  {data.upstream.map(({ movement, supplier_receipts: receipts }) => <li key={movement.id}>
                    {movement.batch_id ? <button type="button" className="text-teal-700 dark:text-teal-300"
                      onClick={() => setBatch(movement.batch_id)}>Trace input batch</button> : 'Unbatched input'} · {Math.abs(Number(movement.quantity))} base units
                    {receipts.length > 0 && ` · ${receipts.map((row) => row.reference).join(', ')}`}
                  </li>)}
                </ul>
              </section>
              <section className="erp-panel space-y-3 p-5"><h2 className="font-semibold">Finished output and sales</h2>
                {!data.downstream.length && !data.sales.length && <p className="text-sm">No linked output or sales.</p>}
                <ul className="space-y-2 text-sm">
                  {data.downstream.map(({ output, order_reference: reference }) => <li key={output.id}><button type="button"
                    className="text-teal-700 dark:text-teal-300" onClick={() => setBatch(output.batch_id)}>{reference}</button> · {output.quantity} base units</li>)}
                  {data.sales.map((sale, index) => <li key={`${sale.invoice_id}-${index}`}>{sale.reference} · {sale.quantity} sold · {sale.net_revenue} net revenue</li>)}
                </ul>
              </section>
            </div>
          </>}
    </>}
  </>
}
