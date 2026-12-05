import { useCallback, useRef, useState } from 'react'
import Button from '../../components/ui/Button'
import { useResource } from '../../hooks/useResource'
import { api } from '../../lib/axios'
import { label } from '../../workspaces/catalog'
import ReferenceSelect from '../master/ReferenceSelect'
import { issueFields } from './definitions'

export function InventoryField({ field, value, change, suffix = '', productId, eligibleOnly }) {
  const id = `inventory-${field.name}${suffix}`
  if (field.type === 'checkbox-group') {
    const selected = value || []
    return <fieldset>
      <legend className="text-sm font-medium">{field.label}</legend>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2">{field.options.map((option) => (
        <label key={option.value} className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={selected.includes(option.value)} onChange={(event) =>
            change(event.target.checked ? [...selected, option.value] : selected.filter((day) => day !== option.value))} />
          {option.label}
        </label>
      ))}</div>
    </fieldset>
  }
  if (field.type === 'reference') {
    return <ReferenceSelect key={productId} field={{ ...field, name: field.name + suffix, endpoint: field.options, required: !field.optional }}
      value={value} onChange={change} productId={productId} eligibleOnly={eligibleOnly} />
  }
  return <div>
    <label className="block text-sm font-medium" htmlFor={id}>{field.label}{field.optional ? '' : ' *'}</label>
    {field.type === 'select'
      ? <select id={id} className="erp-input mt-1.5" required={!field.optional} value={value || ''} onChange={(event) => change(event.target.value)}>
        <option value="">Choose an option</option>
        {field.options.map((option) => typeof option === 'string'
          ? <option key={option} value={option}>{label(option)}</option>
          : <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
      : field.type === 'textarea' ? <textarea id={id} className="erp-input mt-1.5" rows={4}
        required={!field.optional} value={value || ''} onChange={(event) => change(event.target.value)} />
      : <input id={id} className="erp-input mt-1.5" required={!field.optional} value={value || ''}
        type={field.type === 'date' ? 'date' : 'text'} inputMode={field.type === 'decimal' ? 'decimal' : undefined}
        onChange={(event) => change(event.target.value)} />}
  </div>
}

function SalesAvailability({ productId, warehouseId, priceType }) {
  const load = useCallback(async (signal) => (await api.get('/sales/availability', {
    params: { product_id: productId, warehouse_id: warehouseId }, signal,
  })).data, [productId, warehouseId])
  const { data, status, error } = useResource(load, Boolean(productId && warehouseId))
  if (!productId || !warehouseId) return null
  if (status === 'error') return <p className="mt-3 text-sm" role="status">{error.userMessage}</p>
  if (status !== 'ready') return null
  return <p className="mt-3 text-sm" role="status">
    {data.available} base units available · {priceType === 'wholesale' ? 'Wholesale' : 'Retail'} price {data.currency}{' '}
    {priceType === 'wholesale' ? data.wholesale_price : data.retail_price} per base unit
  </p>
}

function CustomerCredit({ customerId }) {
  const load = useCallback(async (signal) => (await api.get(`/sales/customer-credit/${customerId}`, { signal })).data, [customerId])
  const { data, status } = useResource(load, Boolean(customerId))
  if (!customerId || status !== 'ready') return null
  return <p className="text-sm" role="status">
    {Number(data.available) > 0
      ? `Customer credit available: ${data.currency} ${data.available}`
      : 'This customer has no available credit. Record full payment before posting.'}
  </p>
}

function errorMessage(error) {
  const details = error.response?.data?.error?.details
  if (Array.isArray(details)) {
    const fields = details.map((entry) => entry.loc?.slice(1).join(' › ') || entry.field).filter(Boolean)
    if (fields.length) return `Check ${fields.join(', ')}.`
  }
  return error.userMessage || error.message
}

function pick(fields, values) {
  return Object.fromEntries(fields.filter(({ name }) => values[name] !== '' && values[name] != null)
    .map(({ name }) => [name, values[name]]))
}

function updateField(values, name, value) {
  const next = { ...values, [name]: value }
  if (['product_id', 'kind', 'order_line_id'].includes(name)) next.batch_id = ''
  if (['product_id', 'warehouse_id', 'kind'].includes(name)) next.reservation_id = ''
  if (name === 'invoice_type') next.invoice_id = ''
  return next
}

export default function InventoryForm({ form, initial, onSaved, onCancel }) {
  const [values, setValues] = useState({ ...form.defaults, ...form.initial, ...initial })
  const [lines, setLines] = useState(() => form.initialLines?.map((line, key) => ({ ...line, key })) || [{ key: 0 }])
  const lineId = useRef(lines.length - 1)
  const request = useRef({})
  const [confirmed, setConfirmed] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const fields = form.path === '/inventory/adjustments' ? [...form.fields, ...(issueFields[values.kind] || [])] : (form.fieldsFor?.(values) || form.fields)
  const requiresConfirmation = /^(Post|Finalize|Reverse|Release|Approve|Close|Reopen|Correct)/.test(form.action)
  const eligibleOnly = form.saleLines || ['/inventory/transfers', '/inventory/reservations'].includes(form.path) || values.kind === 'stock_out'

  function changeField(name, value, lineKey) {
    setConfirmed(false)
    if (lineKey == null) setValues((previous) => updateField(previous, name, value))
    else setLines((previous) => previous.map((line) => line.key === lineKey ? updateField(line, name, value) : line))
  }

  async function submit(event) {
    event.preventDefault()
    setError('')
    const missing = fields.find(({ name, optional }) => !optional && !values[name])
    const missingLine = form.lines && lines.some((line) => form.lines.some(({ name, optional }) => !optional && !line[name]))
    if (missing || missingLine) {
      setError(missing ? `Enter ${missing.label.toLowerCase()}.` : 'Complete the required fields on every line.')
      return
    }
    const payload = { ...form.defaults, ...pick(fields, values) }
    if (form.lines) payload.lines = lines.map((line) => pick(form.lines, line))
    const validation = form.validate?.(payload)
    if (validation) {
      setError(validation)
      return
    }
    const body = form.transform ? form.transform(payload) : payload
    const signature = JSON.stringify(body)
    if (request.current.signature !== signature) request.current = { signature, key: window.crypto.randomUUID() }
    setPending(true)
    try {
      const { data } = await api.request({ url: form.path, method: form.method || 'post', data: body,
        headers: { 'Idempotency-Key': request.current.key } })
      onSaved(data)
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setPending(false)
    }
  }

  return <form className="erp-panel mb-6 space-y-4 p-5" onSubmit={submit}>
    <h2 className="font-semibold">{form.action}</h2>
    {form.path === '/inventory/counts' && <p className="text-sm">Enter quantities counted at the time you save the session. The system captures expected stock at that cutoff and applies the variance when you finalize.</p>}
    <div className="grid gap-4 md:grid-cols-2">
      {fields.map((field) => <InventoryField key={field.name} field={field} value={values[field.name]}
        productId={field.name === 'batch_id' ? values.product_id : undefined}
        eligibleOnly={field.name === 'batch_id' && eligibleOnly}
        change={(value) => changeField(field.name, value)} />)}
    </div>
    {form.saleLines && <CustomerCredit customerId={values.customer_id} />}
    {form.lines && <div className="space-y-3">
      {lines.map((line, index) => <fieldset key={line.key} className="rounded border border-slate-500/30 p-3">
        <legend className="px-1 text-sm font-medium">Line {index + 1}</legend>
        <div className="grid gap-4 md:grid-cols-2">
          {form.lines.map((field) => <InventoryField key={field.name} suffix={`-${line.key}`} field={field}
            value={line[field.name]} productId={field.name === 'batch_id' ? line.product_id || form.lineProducts?.[line.order_line_id] : undefined}
            eligibleOnly={field.name === 'batch_id' && eligibleOnly}
            change={(value) => changeField(field.name, value, line.key)} />)}
        </div>
        {form.saleLines && <SalesAvailability productId={line.product_id} warehouseId={values.warehouse_id} priceType={values.price_type} />}
        {(lines.length > 1 || form.allowEmptyLines) && <Button className="mt-3" variant="secondary"
          onClick={() => setLines((previous) => previous.filter((entry) => entry.key !== line.key))}>Remove line {index + 1}</Button>}
      </fieldset>)}
      <Button variant="secondary" onClick={() => setLines((previous) => [...previous, { key: ++lineId.current }])}>Add line</Button>
    </div>}
    {requiresConfirmation && <label className="flex items-center gap-2 text-sm">
      <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
      I confirm this action.
    </label>}
    {error && <p role="alert" className="text-sm text-red-600 dark:text-red-300">{error}</p>}
    <div className="flex flex-wrap gap-3">
      <Button type="submit" disabled={pending || (requiresConfirmation && !confirmed)}>{pending ? 'Saving…' : form.action}</Button>
      <Button variant="secondary" disabled={pending} onClick={onCancel}>Cancel</Button>
    </div>
  </form>
}
