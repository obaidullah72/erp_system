import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import InventoryForm from '../inventory/InventoryForm'
import { api } from '../../lib/axios'
import { useAuth } from '../../auth/useAuth'
import { useResource } from '../../hooks/useResource'
import { useNotification } from '../../hooks/useNotification'
import { serviceFor } from '../../services/resources'
import PageHeading from '../../components/workspace/PageHeading'
import StatePanel from '../../components/ui/StatePanel'
import Button from '../../components/ui/Button'
import ConfirmDialog from '../../components/ui/ConfirmDialog'
import Badge from '../../components/ui/Badge'
import { masterDefinitions } from './definitions'
import ReferenceSelect from './ReferenceSelect'

function StoredImage({ path, alt }) {
  const [url, setUrl] = useState('')
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    let objectUrl
    api.get(path, { responseType: 'blob', signal: controller.signal }).then(({ data }) => {
      if (!controller.signal.aborted) { objectUrl = URL.createObjectURL(data); setUrl(objectUrl) }
    }).catch(() => { if (!controller.signal.aborted) setFailed(true) })
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [path])
  return failed ? <p role="alert">Image unavailable.</p> : url ? <img src={url} alt={alt} className="max-h-52 max-w-full rounded-lg bg-white object-contain" /> : <span role="status">Loading image…</span>
}

function ProductDetails({ record, canEdit }) {
  const { can } = useAuth()
  const base = `/products/${record.id}`
  const [file, setFile] = useState(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [remove, setRemove] = useState(null)
  const [page, setPage] = useState(1)
  const { notify } = useNotification()
  const load = useCallback(async (signal) => {
    const results = await Promise.all([api.get(`${base}/images`, { signal }), api.get(`${base}/history`, { params: { page, page_size: 10 }, signal }), api.get('/product-unit-conversions', { params: { product_id: record.id, page_size: 100 }, signal })])
    return { images: results[0].data, history: results[1].data, conversions: results[2].data.items }
  }, [base, record.id, page])
  const result = useResource(load)
  async function upload() {
    if (!file || pending) return
    setPending(true); setError('')
    try {
      await api.post(`${base}/images`, file, { headers: { 'Content-Type': file.type || 'application/octet-stream' } })
      setFile(null); result.retry(); notify('Product image saved.')
    } catch (failure) { setError(failure.userMessage) } finally { setPending(false) }
  }
  async function removeImage() {
    setPending(true); setError('')
    try { await api.delete(`${base}/images/${remove}`); setRemove(null); result.retry(); notify('Image removed.') } catch (failure) { setError(failure.userMessage) } finally { setPending(false) }
  }
  return <div className="mt-6 space-y-6">
    {error && <p role="alert" className="text-red-600">{error}</p>}
    <section className="erp-panel p-5"><h2 className="mb-3 font-semibold">Product images</h2>
      <p className="mb-4 text-sm text-slate-500">PNG, JPEG or WebP · up to 5 MB · up to 10 images.</p>
      {result.status === 'error' ? <StatePanel state="error" onRetry={result.retry}>{result.error.userMessage}</StatePanel> : <div className="flex flex-wrap gap-5">{result.data?.images.map((image) => <div key={image.id} className="space-y-2"><StoredImage path={`${base}/images/${image.id}`} alt={record.name} />{canEdit && <Button variant="secondary" onClick={() => setRemove(image.id)}>Remove image</Button>}</div>)}{result.data?.images.length === 0 && <p>No product images yet.</p>}</div>}
      {canEdit && <div className="mt-5 flex flex-wrap gap-3"><label className="text-sm">Choose product image<input className="mt-2 block max-w-full" type="file" accept="image/png,image/jpeg,image/webp" disabled={pending} onChange={(event) => setFile(event.target.files[0] || null)} /></label><Button onClick={upload} disabled={!file || pending}>{pending ? 'Uploading…' : 'Upload image'}</Button></div>}
    </section>
    <section className="erp-panel p-5"><h2 className="mb-3 font-semibold">Unit conversions</h2><p className="mb-3 text-sm text-slate-500">Factors and base units are immutable to preserve quantity meaning.</p>
      <ul className="space-y-2">{result.data?.conversions.map((row) => <li key={row.id}><Link className="text-teal-700 dark:text-teal-300" to={`/unit-conversions/${row.id}`}>{row.factor} base units per alternative unit · View conversion</Link></li>)}</ul>
      {!result.data?.conversions.length && <p className="text-sm">No alternative units configured.</p>}
      {canEdit && <Link className="mt-3 inline-block text-teal-700 dark:text-teal-300" to={`/unit-conversions/new?product_id=${record.id}`}>Add unit conversion</Link>}
    </section>
    <section className="erp-panel p-5"><h2 className="font-semibold">Barcode & QR labels</h2><div className="erp-print my-4 flex flex-wrap gap-5"><StoredImage path={`${base}/barcode`} alt={`Barcode for ${record.sku}`} /><StoredImage path={`${base}/barcode?format=qr`} alt={`QR code for ${record.sku}`} /></div><Button variant="secondary" onClick={() => window.print()}>Print identifier labels</Button></section>
    <section className="erp-panel p-5"><h2 className="mb-3 font-semibold">Product history</h2><p className="mb-3 text-sm text-slate-500">Material changes are recorded here.</p>
      {can('sales:read') && <Link className="mb-3 mr-4 inline-block text-sm text-teal-700 dark:text-teal-300" to={`/sales-invoices?product_id=${record.id}`}>View product sales</Link>}
      {result.data?.history.transactions_available && <Link className="mb-3 inline-block text-sm text-teal-700 dark:text-teal-300" to={`/stock-movements?product_id=${record.id}`}>View stock movements for this product</Link>}
      <ol className="space-y-4">{result.data?.history.items.map((entry) => <li key={entry.id} className="border-b border-slate-200 pb-3 dark:border-slate-700"><strong className="capitalize">{entry.action.replaceAll('_', ' ')}</strong><time className="ml-3 text-xs text-slate-500">{new Date(entry.created_at).toLocaleString()}</time><p className="mt-1 text-sm">Changed: {Object.keys(entry.changes).filter((key) => !['created_at', 'updated_at', 'created_by', 'updated_by', 'id', 'business_id'].includes(key)).join(', ')}</p></li>)}</ol>
      <div className="mt-4 flex items-center gap-3"><Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous history</Button><span>Page {page}</span><Button variant="secondary" disabled={!result.data || page * 10 >= result.data.history.total} onClick={() => setPage(page + 1)}>Next history</Button></div>
    </section>
    <ConfirmDialog open={!!remove} title="Remove product image" onCancel={() => setRemove(null)} onConfirm={removeImage} pending={pending} confirmLabel="Remove image">Remove this image from the product?</ConfirmDialog>
  </div>
}

function PartySummary({ id }) {
  const load = useCallback(async (signal) => (await api.get(`/parties/${id}/summary`, { signal })).data, [id])
  const result = useResource(load)
  return <section className="erp-panel mt-6 p-5"><h2 className="mb-3 font-semibold">Party activity and pending openings</h2>{result.status === 'loading' ? <StatePanel state="loading" /> : result.status === 'error' ? <StatePanel state="error" onRetry={result.retry}>{result.error.userMessage}</StatePanel> : <div className="space-y-4">{Object.entries(result.data.roles).map(([role, totals]) => <div key={role}><h3 className="font-medium capitalize">{role}</h3><p>Pending opening drafts: {totals.opening_drafts} {result.data.currency}</p><p className="text-sm text-slate-500">{totals.status}</p></div>)}</div>}</section>
}

export default function MasterDetailPage({ resource }) {
  const { id } = useParams()
  const { can } = useAuth()
  const { notify } = useNotification()
  const [confirm, setConfirm] = useState(false)
  const [postOpening, setPostOpening] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const definition = masterDefinitions[resource.id]
  const load = useCallback((signal) => serviceFor(resource).get(id, signal), [resource, id])
  const result = useResource(load, can(resource.readPermission))
  if (!can(resource.readPermission)) return <StatePanel state="denied" />
  if (result.status === 'loading') return <StatePanel state="loading" />
  if (result.status === 'error') return <StatePanel state="error" onRetry={result.retry}>{result.error.userMessage}</StatePanel>
  const record = result.data
  const opening = resource.id === 'opening-balances'
  const canEdit = can(resource.updatePermission) && !record.archived && (!opening || record.status !== 'posted')
  const canPost = opening && record.active && record.status === 'draft' && can('accounting:post') && can('accounting:approve')
  async function mutate(archive) {
    setPending(true); setError('')
    try {
      if (archive) await serviceFor(resource).archive(id, { version: record.version })
      else await serviceFor(resource).update(id, { version: record.version, active: !record.active })
      notify(archive ? 'Record archived.' : 'Status updated.'); setConfirm(false); result.retry()
    } catch (failure) { setError(failure.userMessage) } finally { setPending(false) }
  }
  return <>
    <PageHeading eyebrow={definition.title} title={record.name || record.reference || definition.title} back={resource.path} description={`Version ${record.version}`}>
      {canPost && <Button onClick={() => setPostOpening(!postOpening)}>Post opening balance</Button>}
      <Badge>{opening && record.status === 'posted' ? 'Posted' : record.archived ? 'Archived' : record.active ? 'Active' : 'Inactive'}</Badge>
      {canEdit && <><Link className="rounded-lg bg-teal-700 px-4 py-2.5 text-sm text-white" to={`${resource.path}/${id}/edit`}>Edit record</Link><Button variant="secondary" disabled={pending} onClick={() => mutate(false)}>{record.active ? 'Deactivate' : 'Activate'}</Button><Button variant="secondary" disabled={pending} onClick={() => setConfirm(true)}>Archive record</Button></>}
    </PageHeading>
    {error && <p role="alert" className="mb-5 text-red-600">{error}</p>}
    <div className="erp-panel grid gap-5 p-5 sm:grid-cols-2">{definition.fields.map((field) => field.type === 'reference' && record[field.name] ? <ReferenceSelect key={field.name} field={field} value={record[field.name]} disabled /> : <div key={field.name}><p className="text-xs text-slate-500">{field.label}</p><p className="mt-1 whitespace-pre-wrap break-words">{typeof record[field.name] === 'boolean' ? record[field.name] ? 'Yes' : 'No' : record[field.name] || '—'}</p></div>)}
      {record.attributes && Object.keys(record.attributes).length > 0 && <section className="sm:col-span-2"><h2 className="font-semibold">Attributes</h2>{Object.entries(record.attributes).map(([key, value]) => <p key={key}>{key}: {value}</p>)}</section>}
      {record.contacts?.length > 0 && <section><h2 className="font-semibold">Contacts</h2>{record.contacts.map((contact, index) => <p key={index} className="mt-2 break-words">{contact.name} · {contact.email} · {contact.phone}</p>)}</section>}
      {record.addresses?.length > 0 && <section><h2 className="font-semibold">Addresses</h2>{record.addresses.map((address, index) => <p key={index} className="mt-2 capitalize">{address.kind}: {address.address}</p>)}</section>}
      {record.supplier_ids?.map((uid, index) => <ReferenceSelect key={uid} field={{ name: `supplier-detail-${index}`, label: `Supplier ${index + 1}`, endpoint: '/suppliers' }} value={uid} disabled />)}
    </div>
    {resource.id === 'products' && <ProductDetails record={record} canEdit={canEdit} />}
    {resource.id === 'customers' && can('sales:read') && <Link className="mt-5 inline-block text-sm text-teal-700 dark:text-teal-300"
      to={`/sales-invoices?customer_id=${id}`}>View customer invoices</Link>}
    {resource.id === 'suppliers' && can('purchases:read') && <div className="mt-5 flex flex-wrap gap-4 text-sm text-teal-700 dark:text-teal-300">
      <Link to={`/purchase-orders?supplier_id=${id}`}>View supplier orders</Link>
      <Link to={`/goods-receipts?supplier_id=${id}`}>View supplier receipts</Link>
      <Link to={`/supplier-invoices?supplier_id=${id}`}>View supplier invoices</Link>
    </div>}
    {definition.role && <PartySummary id={id} />}
    {opening && record.status === 'posted' && <p className="erp-panel mt-5 p-5">
      Posted to the party ledger. {record.sale_id && can('sales:read') && <Link to={`/sales-invoices/${record.sale_id}`}>View receivable</Link>}
      {record.supplier_invoice_id && can('purchases:read') && <Link to={`/supplier-invoices/${record.supplier_invoice_id}`}>View payable</Link>}
    </p>}
    {postOpening && canPost && <div className="mt-5"><InventoryForm form={{
      action: 'Post opening balance', path: `/opening-balance-drafts/${record.id}/post`, fields: [],
    }} onCancel={() => setPostOpening(false)} onSaved={() => {
      setPostOpening(false)
      result.retry()
      notify('Opening balance posted.')
    }} /></div>}
    <ConfirmDialog open={confirm} title="Archive record" onCancel={() => setConfirm(false)} onConfirm={() => mutate(true)} pending={pending} confirmLabel="Archive">This record will remain available in history. Referenced records may be protected from archival.</ConfirmDialog>
  </>
}
