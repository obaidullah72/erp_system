import { useCallback, useState } from 'react'
import { useAuth } from '../../auth/useAuth'
import Button from '../../components/ui/Button'
import StatePanel from '../../components/ui/StatePanel'
import PageHeading from '../../components/workspace/PageHeading'
import { useResource } from '../../hooks/useResource'
import { api } from '../../lib/axios'
import InventoryForm, { InventoryField } from '../inventory/InventoryForm'

const customerField = { name: 'customer_id', label: 'Customer', type: 'reference', options: '/accounting/reminder-customers' }
const fields = [
  { name: 'recipient', label: 'Approved recipient email' },
  { name: 'subject', label: 'Subject template' },
  { name: 'body', label: 'Message template', type: 'textarea' },
  { name: 'grace_days', label: 'Grace period in days (0–90)' },
  { name: 'repeat_days', label: 'Repeat after days (1–90)' },
  { name: 'delivery', label: 'Delivery', type: 'select', options: ['disabled', 'approved'] },
]

function ReminderTable({ title, result, columns, page, setPage, select }) {
  return <section className="erp-panel mb-5 space-y-4 p-5">
    <h2 className="font-semibold">{title}</h2>
    {result.status !== 'ready' ? <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>
      : !result.data.items.length ? <p className="text-sm">No records yet.</p>
        : <>
          <div className="overflow-x-auto"><table className="w-full text-left text-sm">
            <thead><tr>{columns.map(([key, label]) => <th key={key} className="px-3 py-2" scope="col">{label}</th>)}
              {select && <th scope="col" className="px-3 py-2">Actions</th>}</tr></thead>
            <tbody>{result.data.items.map((row) => <tr key={row.id} className="border-t border-slate-500/25">
              {columns.map(([key]) => <td key={key} className="px-3 py-2">{key === 'enabled' ? (row.enabled ? 'Approved' : 'Disabled') : row[key]}</td>)}
              {select && <td className="px-3 py-2"><Button variant="secondary" onClick={() => select(row)}>Edit rule</Button></td>}
            </tr>)}</tbody>
          </table></div>
          {result.data.total > result.data.page_size && <div className="flex items-center gap-4 text-sm">
            <Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <span>Page {page}</span>
            <Button variant="secondary" disabled={page * result.data.page_size >= result.data.total} onClick={() => setPage(page + 1)}>Next</Button>
          </div>}
        </>}
  </section>
}

export default function PaymentReminders() {
  const { can } = useAuth()
  const allowed = can('receivables:read') && can('settings:update')
  const administer = allowed && can('receivables:approve')
  const [customer, setCustomer] = useState('')
  const [editing, setEditing] = useState(null)
  const [rulePage, setRulePage] = useState(1)
  const [deliveryPage, setDeliveryPage] = useState(1)
  const [notice, setNotice] = useState('')
  const loadRules = useCallback(async (signal) => (await api.get('/accounting/reminders/rules', { params: { page: rulePage }, signal })).data, [rulePage])
  const loadDeliveries = useCallback(async (signal) => (await api.get('/accounting/reminders/deliveries', { params: { page: deliveryPage }, signal })).data, [deliveryPage])
  const rules = useResource(loadRules, allowed)
  const deliveries = useResource(loadDeliveries, allowed)
  const editRule = (rule) => {
    setNotice('')
    setCustomer(rule.customer_id)
    setEditing(rule)
  }

  if (!allowed) return <StatePanel state="denied" />
  return <>
    <PageHeading title="Payment reminders" back="/workspace/accounting" />
    {rules.status === 'ready' && <p className="mb-4 text-sm">
      {rules.data.delivery_enabled ? 'Email delivery is configured.' : 'Email delivery is disabled on this server.'}
    </p>}
    {notice && <p role="status" className="mb-4 text-sm">{notice}</p>}
    {administer && <>
      <div className="erp-panel mb-5 p-5"><InventoryField field={customerField} value={customer} change={(value) => {
        setCustomer(value)
        setEditing(rules.data?.items.find((rule) => rule.customer_id === value) || null)
      }} /></div>
      {customer && <InventoryForm key={`${customer}-${editing?.id || 'new'}`} initial={{
        subject: 'Payment reminder for $invoice',
        body: 'Hello $customer, invoice $invoice had a due date of $due_date. The current balance is $currency $amount.',
        ...editing,
        grace_days: String(editing?.grace_days ?? 0), repeat_days: String(editing?.repeat_days ?? 7),
        delivery: editing?.enabled ? 'approved' : 'disabled',
      }} form={{
        action: 'Save reminder rule', path: `/accounting/reminders/rules/${customer}`, method: 'put', fields,
        validate: ({ grace_days, repeat_days }) => /^\d+$/.test(grace_days) && /^\d+$/.test(repeat_days) ? '' : 'Enter whole numbers for the schedule.',
        transform: ({ grace_days, repeat_days, delivery, ...values }) => ({
          ...values, grace_days: Number(grace_days), repeat_days: Number(repeat_days), enabled: delivery === 'approved',
        }),
      }} onCancel={() => { setCustomer(''); setEditing(null) }} onSaved={() => {
        setCustomer('')
        setEditing(null)
        setNotice('Reminder rule saved.')
        rules.retry()
      }} />}
    </>}
    <ReminderTable title="Customer rules" result={rules} page={rulePage} setPage={setRulePage}
      columns={[[ 'recipient', 'Recipient' ], [ 'subject', 'Subject template' ], [ 'enabled', 'Delivery' ]]}
      select={administer ? editRule : undefined} />
    <ReminderTable title="Delivery history" result={deliveries} page={deliveryPage} setPage={setDeliveryPage}
      columns={[[ 'scheduled_on', 'Scheduled date' ], [ 'recipient', 'Recipient' ], [ 'subject', 'Subject' ], [ 'status', 'Status' ]]} />
  </>
}
