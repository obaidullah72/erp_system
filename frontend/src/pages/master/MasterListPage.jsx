import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../auth/useAuth'
import { useListState } from '../../hooks/useListState'
import { useResource } from '../../hooks/useResource'
import { serviceFor } from '../../services/resources'
import PageHeading from '../../components/workspace/PageHeading'
import DataTable from '../../components/tables/DataTable'
import StatePanel from '../../components/ui/StatePanel'
import { masterDefinitions } from './definitions'
import ReferenceSelect from './ReferenceSelect'

export default function MasterListPage({ resource }) {
  const definition = masterDefinitions[resource.id]
  const { can } = useAuth()
  const { state, update } = useListState()
  const params = JSON.stringify({ page: state.page, page_size: state.page_size, q: state.q, active: state.active, archived: state.archived || 'false', sort: state.sort, category_id: state.category_id, brand_id: state.brand_id })
  const load = useCallback((signal) => serviceFor(resource).list(JSON.parse(params), signal), [resource, params])
  const result = useResource(load, can(resource.readPermission))
  if (!can(resource.readPermission)) return <StatePanel state="denied" />
  return <>
    <PageHeading eyebrow={resource.group} title={definition.title} description="Manage your business records. Changes are saved to your workspace.">
      {can(resource.createPermission) && <Link className="rounded-lg bg-teal-700 px-4 py-2.5 text-sm text-white" to={`${resource.path}/new`}>Create {definition.title.toLowerCase()}</Link>}
    </PageHeading>
    {resource.id === 'opening-balances' && <p className="erp-panel mb-5 p-4 text-sm">These are pending opening balances. They do not affect financial statements until the accounting posting workflow is available.</p>}
    <section aria-label="Record filters" className="erp-panel mb-5 grid gap-4 p-4 sm:grid-cols-3">
      <label className="text-sm">Search<input aria-label="Search records" className="erp-input mt-1" value={state.q} onChange={(event) => update({ q: event.target.value })} placeholder="Name, code or identifier…" /></label>
      <label className="text-sm">Status<select className="erp-input mt-1" value={state.active || ''} onChange={(event) => update({ active: event.target.value })}><option value="">All statuses</option><option value="true">Active</option><option value="false">Inactive</option></select></label>
      <label className="text-sm">Archive<select className="erp-input mt-1" value={state.archived || 'false'} onChange={(event) => update({ archived: event.target.value })}><option value="false">Current records</option><option value="true">Archived records</option></select></label>
      {resource.id === 'products' && ['category', 'brand'].map((key) => <ReferenceSelect key={key} field={{ name: `${key}_filter`, label: `Filter by ${key}`, endpoint: key === 'category' ? '/categories' : '/brands' }} value={state[`${key}_id`]} onChange={(value) => update({ [`${key}_id`]: value })} />)}
      <label className="text-sm">Sort by<select className="erp-input mt-1" value={state.sort || 'name'} onChange={(event) => update({ sort: event.target.value })}><option value="name">Default order</option><option value="created_at">Oldest first</option><option value="-created_at">Newest first</option><option value="-updated_at">Recently updated</option></select></label>
    </section>
    {result.status === 'loading' ? <StatePanel state="loading" /> : result.status === 'error' ? <StatePanel state={result.error.response?.status === 403 ? 'denied' : 'error'} onRetry={result.retry}>{result.error.userMessage}</StatePanel> :
      <DataTable columns={definition.columns} rows={result.data.items} total={result.data.total} state={state} update={update} resourcePath={resource.path} caption={definition.title} sortable={false} />}
  </>
}
