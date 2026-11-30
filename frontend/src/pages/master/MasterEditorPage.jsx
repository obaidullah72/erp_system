import { masterSchema } from './schemas'
import { useCallback, useState } from 'react'
import { flushSync } from 'react-dom'
import { Controller, useFieldArray, useForm, useWatch } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useAuth } from '../../auth/useAuth'
import { useResource } from '../../hooks/useResource'
import { useNotification } from '../../hooks/useNotification'
import { useUnsavedChanges } from '../../hooks/useUnsavedChanges'
import { serviceFor } from '../../services/resources'
import { applyBackendErrors } from '../../forms/schemas'
import Field from '../../components/forms/Field'
import UnsavedDialog from '../../components/forms/UnsavedDialog'
import PageHeading from '../../components/workspace/PageHeading'
import StatePanel from '../../components/ui/StatePanel'
import Button from '../../components/ui/Button'
import ReferenceSelect from './ReferenceSelect'
import { masterDefinitions } from './definitions'


function CollectionFields({ form, name, columns, title }) {
  const { fields, append, remove } = useFieldArray({ control: form.control, name })
  return <section className="sm:col-span-2"><h2 className="mb-3 font-semibold">{title}</h2>
    {fields.map((row, index) => <div key={row.id} className="mb-4 grid gap-3 rounded-lg border border-slate-200 p-4 dark:border-slate-700 sm:grid-cols-2">
      {columns.map((field) => <Field key={field.name} field={field} register={form.register} prefix={`${name}.${index}.`} error={form.formState.errors[name]?.[index]?.[field.name]} />)}
      <button className="text-left text-sm text-red-600" type="button" onClick={() => remove(index)}>Remove {title.toLowerCase()} row {index + 1}</button>
    </div>)}
    {form.formState.errors[name]?.message && <p role="alert" className="text-red-600">{form.formState.errors[name].message}</p>}
    <Button variant="secondary" onClick={() => append(Object.fromEntries(columns.map((field) => [field.name, field.default || ''])))}>Add {title.toLowerCase()}</Button>
  </section>
}

function MasterForm({ resource, record }) {
  const definition = masterDefinitions[resource.id]
  const editing = !!record
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { notify } = useNotification()
  const [error, setError] = useState(null)
  const [supplier, setSupplier] = useState('')
  const defaults = Object.fromEntries(definition.fields.map((field) => [field.name, field.type === 'checkbox' ? !!(record?.[field.name] ?? field.default) : String(record?.[field.name] ?? (field.name==='product_id' ? searchParams.get('product_id') : null) ?? field.default ?? '')]))
  const form = useForm({ resolver: zodResolver(masterSchema(definition, editing)), defaultValues: {
    ...defaults, active: record?.active ?? true, party_id: '', contacts: record?.contacts || [], addresses: record?.addresses || [], supplier_ids: record?.supplier_ids || [], attribute_rows: Object.entries(record?.attributes || {}).map(([key, value]) => ({ key, value })),
  } })
  const blocker = useUnsavedChanges(form.formState.isDirty && !form.formState.isSubmitSuccessful)
  const partyId = useWatch({ control: form.control, name: 'party_id' })
  const suppliers = useWatch({ control: form.control, name: 'supplier_ids' })
  async function submit(values) {
    setError(null)
    const payload = Object.fromEntries(definition.fields.map((field) => [field.name, field.type === 'integer' ? Number(values[field.name]) : values[field.name] === '' && (field.type === 'reference' || ['barcode', 'qr_code'].includes(field.name)) ? null : values[field.name]]))
    payload.active = values.active
    if (definition.role) {
      if (!editing && partyId) {
        for (const key of ['code', 'name', 'tax_id']) delete payload[key]
        payload.party_id = partyId
      } else {
        payload.contacts = values.contacts; payload.addresses = values.addresses
        // Role-specific terms can be edited without resubmitting shared identity.
        if (editing) for (const key of ['code', 'name', 'tax_id', 'contacts', 'addresses']) {
          if (!form.formState.dirtyFields[key]) delete payload[key]
        }
      }
    }
    if (resource.id === 'products') { payload.supplier_ids = values.supplier_ids; payload.attributes = Object.fromEntries(values.attribute_rows.map((row) => [row.key, row.value])) }
    try {
      const service = serviceFor(resource)
      const saved = editing ? await service.update(record.id, { ...payload, version: record.version }) : await service.create(payload)
      // Clear the navigation guard before navigating away from the saved form.
      flushSync(() => form.reset(values))
      notify('Record saved.')
      navigate(`${resource.path}/${saved.id}`, { replace: true })
    } catch (failure) { setError(failure); applyBackendErrors(failure, form.setError) }
  }
  if (record?.archived) return <StatePanel state="denied" title="Archived record">Archived records are retained for history and cannot be edited.</StatePanel>
  return <>
    <PageHeading eyebrow={resource.group} title={`${editing ? 'Edit' : 'Create'} ${definition.title.toLowerCase()}`} back={editing ? `${resource.path}/${record.id}` : resource.path} description="Save validated records directly to your business workspace." />
    {resource.id === 'opening-balances' && <p className="erp-panel mb-5 p-4 text-sm">This creates a pending opening balance only. No journal or financial statement is changed.</p>}
    <form className="erp-panel space-y-6 p-5 sm:p-7" onSubmit={form.handleSubmit(submit)}>
      <fieldset disabled={form.formState.isSubmitting} className="grid gap-5 sm:grid-cols-2">
        <legend className="mb-5 font-semibold">Record details</legend>
        {definition.role && !editing && <div className="sm:col-span-2"><Controller name="party_id" control={form.control} render={({ field }) => <ReferenceSelect field={{ name: 'existing_party', label: 'Existing party (optional)', endpoint: '/parties' }} value={field.value} onChange={field.onChange} />} /><p className="mt-2 text-xs text-slate-500">Select an existing identity to add a {definition.role} role. Leave blank to create a new party.</p></div>}
        {definition.fields.filter((field) => !(definition.role && partyId && !editing && ['code', 'name', 'tax_id'].includes(field.name))).map((field) => field.type === 'reference' ?
          <Controller key={field.name} name={field.name} control={form.control} render={({ field: input }) => <ReferenceSelect field={field} value={input.value} onChange={input.onChange} error={form.formState.errors[field.name]} disabled={editing && (field.name === 'base_unit_id' || resource.id === 'unit-conversions')} />} /> :
          field.type === 'checkbox' ? <label key={field.name} className="flex items-center gap-2 text-sm"><input type="checkbox" {...form.register(field.name)} />{field.label}</label> :
          <Field key={field.name} field={field} register={form.register} error={form.formState.errors[field.name]} disabled={editing && resource.id === 'unit-conversions' && field.name === 'factor'} />)}
        <label className="flex items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" {...form.register('active')} />Active</label>
        {definition.role && (!partyId || editing) && <>
          <CollectionFields form={form} name="contacts" title="Contacts" columns={[{ name: 'name', label: 'Contact name', required: true }, { name: 'email', label: 'Contact email', type: 'email' }, { name: 'phone', label: 'Contact phone' }]} />
          <CollectionFields form={form} name="addresses" title="Addresses" columns={[{ name: 'kind', label: 'Address type', type: 'select', options: ['billing', 'shipping', 'office'], default: 'billing' }, { name: 'address', label: 'Address', type: 'textarea', required: true }]} />
        </>}
        {resource.id === 'products' && <>
          <CollectionFields form={form} name="attribute_rows" title="Attributes" columns={[{ name: 'key', label: 'Attribute name', required: true }, { name: 'value', label: 'Attribute value' }]} />
          <section className="space-y-3 sm:col-span-2"><h2 className="font-semibold">Supplier associations</h2>
            {suppliers.map((id, index) => <div key={id} className="flex items-end gap-3"><ReferenceSelect field={{ name: `supplier-${index}`, label: `Supplier ${index + 1}`, endpoint: '/suppliers' }} value={id} disabled /><Button variant="secondary" onClick={() => form.setValue('supplier_ids', suppliers.filter((value) => value !== id), { shouldDirty: true })}>Remove supplier {index + 1}</Button></div>)}
            <ReferenceSelect field={{ name: 'add_supplier', label: 'Choose supplier', endpoint: '/suppliers' }} value={supplier} onChange={setSupplier} />
            <Button variant="secondary" disabled={!supplier || suppliers.includes(supplier)} onClick={() => { form.setValue('supplier_ids', [...suppliers, supplier], { shouldDirty: true }); setSupplier('') }}>Add supplier</Button>
          </section>
        </>}
      </fieldset>
      {error && <StatePanel state={error.response?.status === 403 ? 'denied' : 'error'} title="Record was not saved">{error.userMessage || error.message} Your input has been preserved.</StatePanel>}
      <Button type="submit" disabled={form.formState.isSubmitting}>{form.formState.isSubmitting ? 'Saving…' : 'Save record'}</Button>
    </form>
    <UnsavedDialog blocker={blocker} />
  </>
}

export default function MasterEditorPage({ resource }) {
  const { id } = useParams()
  const { can } = useAuth()
  const allowed = can(id ? resource.updatePermission : resource.createPermission)
  const load = useCallback((signal) => serviceFor(resource).get(id, signal), [resource, id])
  const result = useResource(load, !!id && allowed)
  if (!allowed) return <StatePanel state="denied" />
  if (id && result.status === 'loading') return <StatePanel state="loading" />
  if (id && result.status === 'error') return <StatePanel state="error" onRetry={result.retry}>{result.error.userMessage}</StatePanel>
  return <MasterForm key={id || 'new'} resource={resource} record={id ? result.data : null} />
}
