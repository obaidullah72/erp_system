import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../auth/useAuth'
import Button from '../../components/ui/Button'
import StatePanel from '../../components/ui/StatePanel'
import PageHeading from '../../components/workspace/PageHeading'
import InventoryForm from '../inventory/InventoryForm'
import { checkoutForm } from './definitions'
import { usePaymentMethods } from './usePaymentMethods'

const newReference = () => `POS-${crypto.randomUUID().slice(0, 12)}`

export default function PosPage() {
  const { can } = useAuth()
  const allowed = can('pos:post')
  const canApprove = can('sales:approve')
  const methods = usePaymentMethods(allowed)
  const [sale, setSale] = useState(null)
  const [reference, setReference] = useState(newReference)
  const form = checkoutForm(methods.data || [], canApprove)
  return <>
    <PageHeading title="POS checkout" back="/workspace/sales" />
    {!allowed ? <StatePanel state="denied" /> : methods.status !== 'ready'
      ? <StatePanel state={methods.status} onRetry={methods.retry}>{methods.error?.userMessage}</StatePanel>
      : sale ? <section className="erp-panel space-y-4 p-5">
        <h2 className="font-semibold">{sale.reference} posted</h2>
        <dl className="grid grid-cols-3 gap-4">
          {Object.entries({ Total: sale.total, Received: sale.paid, Outstanding: sale.outstanding }).map(([label, value]) =>
            <div key={label}><dt className="text-sm">{label}</dt><dd>{sale.currency} {value}</dd></div>)}
        </dl>
        <div className="flex flex-wrap items-center gap-4">
          <Button onClick={() => { setSale(null); setReference(newReference()) }}>New checkout</Button>
          <Link className="text-teal-700 dark:text-teal-300" to={`/sales-invoices/${sale.id}`}>View or print invoice</Link>
        </div>
      </section> : <InventoryForm key={reference} form={form} initial={{ ...form.initial, reference }}
        onSaved={setSale} onCancel={() => setReference(newReference())} />}
  </>
}
