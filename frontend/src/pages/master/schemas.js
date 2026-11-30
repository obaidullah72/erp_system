import { z } from 'zod'
import { fieldSchema } from '../../forms/schemas'

export function masterSchema(definition, editing) {
  const shape = Object.fromEntries(definition.fields.map((field) => [field.name, field.type === 'checkbox' ? z.boolean() : fieldSchema({ ...field, required: definition.role && ['code', 'name'].includes(field.name) ? false : field.required })]))
  return z.object({ ...shape, active: z.boolean(), party_id: shape.party_id || z.string().default(''),
    contacts: z.array(z.object({ name: z.string().trim().min(1), email: z.union([z.literal(''), z.email()]), phone: z.string().max(50) })).max(30),
    addresses: z.array(z.object({ kind: z.enum(['billing', 'shipping', 'office']), address: z.string().trim().min(1).max(1000) })).max(30),
    supplier_ids: z.array(z.string()).max(100),
    attribute_rows: z.array(z.object({ key: z.string().trim().min(1).max(80), value: z.string().max(500) })).max(40),
  }).superRefine((data, context) => {
    const issue = (field, message) => context.addIssue({ code: 'custom', path: [field], message })
    if (definition.role && (editing || !data.party_id)) {
      if (!data.code?.trim()) issue('code', 'Code is required')
      if (!data.name?.trim()) issue('name', 'Name is required')
    }
    for (const key of ['code', 'sku', 'reference']) if (data[key] && !/^[A-Za-z0-9][A-Za-z0-9._/-]{0,79}$/.test(data[key])) issue(key, 'Use up to 80 letters, numbers, dots, underscores, slashes or hyphens')
    if (data.fractional === false && Number(data.precision) !== 0) issue('precision', 'Whole-number units require precision zero')
    if (new Set(data.attribute_rows.map((r) => r.key)).size !== data.attribute_rows.length) issue('attribute_rows', 'Attribute names must be unique')
  })
}

