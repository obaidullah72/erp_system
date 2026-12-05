import { useCallback, useState } from 'react'
import { useAuth } from '../../auth/useAuth'
import Button from '../../components/ui/Button'
import StatePanel from '../../components/ui/StatePanel'
import { useResource } from '../../hooks/useResource'
import { api } from '../../lib/axios'

export default function ExpenseReceipts({ expenseId }) {
  const { can } = useAuth()
  const [file, setFile] = useState(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const path = `/expenses/${expenseId}/attachments`
  const load = useCallback(async (signal) => (await api.get(path, { signal })).data, [path])
  const result = useResource(load)

  async function upload(event) {
    event.preventDefault()
    if (!file || saving) return
    const form = event.currentTarget
    setError('')
    setSaving(true)
    try {
      await api.post(path, file, { params: { filename: file.name }, headers: { 'Content-Type': file.type || 'application/octet-stream' } })
      form.reset()
      setFile(null)
      result.retry()
    } catch (failure) {
      setError(failure.userMessage)
    } finally {
      setSaving(false)
    }
  }

  async function download(receipt) {
    setError('')
    try {
      const { data } = await api.get(`${path}/${receipt.id}`, { responseType: 'blob' })
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = receipt.filename
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (failure) {
      setError(failure.userMessage)
    }
  }

  return <section className="erp-panel mb-6 space-y-4 p-5">
    <h2 className="font-semibold">Expense receipts</h2>
    {result.status === 'ready'
      ? result.data.length
        ? <ul className="space-y-2">{result.data.map((receipt) => <li key={receipt.id}>
          <Button variant="secondary" onClick={() => download(receipt)}>{receipt.filename}</Button>
        </li>)}</ul>
        : <p className="text-sm">No receipts attached.</p>
      : <StatePanel state={result.status} onRetry={result.retry}>{result.error?.userMessage}</StatePanel>}
    {can('expenses:update') && <form onSubmit={upload} className="flex flex-wrap items-end gap-3">
      <label className="text-sm">Receipt file (PDF, PNG or JPEG)
        <input className="mt-2 block max-w-full" type="file" accept=".pdf,.png,.jpg,.jpeg" disabled={saving}
          onChange={(event) => setFile(event.target.files[0] || null)} />
      </label>
      <Button type="submit" disabled={!file || saving}>{saving ? 'Uploading…' : 'Attach receipt'}</Button>
    </form>}
    {error && <p role="alert" className="text-sm text-red-600 dark:text-red-300">{error}</p>}
  </section>
}
