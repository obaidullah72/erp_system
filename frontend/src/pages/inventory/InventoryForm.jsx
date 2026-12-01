import { useRef, useState } from 'react'
import Button from '../../components/ui/Button'
import { api } from '../../lib/axios'
import { label } from '../../workspaces/catalog'
import ReferenceSelect from '../master/ReferenceSelect'
import { issueFields } from './definitions'

export function InventoryField({ field, value, change, suffix = '' }) {
  const id = `inventory-${field.name}${suffix}`
  if (field.type === 'reference') {
    return <ReferenceSelect field={{ ...field, name: field.name + suffix, endpoint: field.options, required: !field.optional }}
      value={value} onChange={change} />
  }
  return <label className="block text-sm font-medium" htmlFor={id}>
    {field.label}{field.optional ? '' : ' *'}
    {field.type === 'select'
      ? <select id={id} className="erp-input mt-1.5" required={!field.optional} value={value || ''} onChange={(event) => change(event.target.value)}>
        <option value="">Choose an option</option>
        {field.options.map((option) => <option key={option} value={option}>{label(option)}</option>)}
      </select>
      : <input id={id} className="erp-input mt-1.5" required={!field.optional} value={value || ''}
        type={field.type === 'date' ? 'date' : 'text'} inputMode={field.type === 'decimal' ? 'decimal' : undefined}
        onChange={(event) => change(event.target.value)} />}
  </label>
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

export default function InventoryForm({ form, initial, onSaved, onCancel }) {
  const [values, setValues] = useState({ ...form.defaults, ...initial })
  const [lines, setLines] = useState([{ key: 0 }])
  const lineId = useRef(0)
  const request = useRef({})
  const [confirmed, setConfirmed] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const fields = form.path === '/inventory/adjustments' ? [...form.fields, ...(issueFields[values.kind] || [])] : form.fields
  const requiresConfirmation = /^(Post|Finalize|Reverse|Release)/.test(form.action)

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
    const signature = JSON.stringify(payload)
    if (request.current.signature !== signature) request.current = { signature, key: window.crypto.randomUUID() }
    setPending(true)
    try {
      const { data } = await api.request({ url: form.path, method: form.method || 'post', data: payload,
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
    <div className="grid gap-4 md:grid-cols-2">
      {fields.map((field) => <InventoryField key={field.name} field={field} value={values[field.name]}
        change={(value) => setValues((previous) => ({ ...previous, [field.name]: value }))} />)}
    </div>
    {form.lines && <div className="space-y-3">
      {lines.map((line, index) => <fieldset key={line.key} className="rounded border border-slate-500/30 p-3">
        <legend className="px-1 text-sm font-medium">Line {index + 1}</legend>
        <div className="grid gap-4 md:grid-cols-2">
          {form.lines.map((field) => <InventoryField key={field.name} suffix={`-${line.key}`} field={field}
            value={line[field.name]} change={(value) => setLines((previous) => previous.map((entry) =>
              entry.key === line.key ? { ...entry, [field.name]: value } : entry))} />)}
        </div>
        {lines.length > 1 && <Button className="mt-3" variant="secondary"
          onClick={() => setLines((previous) => previous.filter((entry) => entry.key !== line.key))}>Remove line {index + 1}</Button>}
      </fieldset>)}
      <Button variant="secondary" onClick={() => setLines((previous) => [...previous, { key: ++lineId.current }])}>Add line</Button>
    </div>}
    {requiresConfirmation && <label className="flex items-center gap-2 text-sm">
      <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
      I confirm this inventory action.
    </label>}
    {error && <p role="alert" className="text-sm text-red-600 dark:text-red-300">{error}</p>}
    <div className="flex flex-wrap gap-3">
      <Button type="submit" disabled={pending || (requiresConfirmation && !confirmed)}>{pending ? 'Saving…' : form.action}</Button>
      <Button variant="secondary" disabled={pending} onClick={onCancel}>Cancel</Button>
    </div>
  </form>
}
