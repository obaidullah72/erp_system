const field = (name, label, type = 'text', options, optional = false) => ({ name, label, type, options, optional })
const reference = field('reference', 'Reference')
const date = field('accounting_date', 'Posting date', 'date')
const reason = field('reason', 'Reason', 'textarea')
const quantity = field('quantity', 'Base quantity', 'decimal')
const warehouse = field('warehouse_id', 'Warehouse', 'reference', '/manufacturing/options/warehouse')
const version = field('bom_version_id', 'Approved BOM version', 'reference', '/manufacturing/bom-versions')
const weekdayLabels = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const weekdays = weekdayLabels.map((label, value) => ({ label, value }))
const stockBatch = field('batch_id', 'Batch', 'reference', '/batches', true)
const mutation = (action, path, permission, fields, rest = {}) => ({ action, path, permission, fields, ...rest })

const scheduleForm = mutation('Save schedule', '/manufacturing/schedules', 'production_planning:create', [
  field('code', 'Schedule code'), field('name', 'Schedule name'), version, warehouse, quantity,
  field('timezone', 'Schedule timezone'), field('starts_on', 'Effective start', 'date'),
  field('ends_on', 'Effective end', 'date'), field('weekdays', 'Production days', 'checkbox-group', weekdays),
  field('state', 'Schedule status', 'select', ['enabled', 'disabled']),
], {
  initial: { timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, state: 'enabled' },
  lines: [field('day', 'Exception date', 'date'), field('action', 'Exception action', 'select', ['skip', 'run'])],
  allowEmptyLines: true, initialLines: [],
  validate: ({ weekdays }) => weekdays?.length ? '' : 'Select at least one production day.',
  transform: ({ state, lines, ...values }) => ({ ...values, enabled: state === 'enabled', exceptions: lines }),
})

const orderForm = mutation('Save work order', '/manufacturing/orders', 'production_planning:create', [
  reference, version, warehouse, field('planned_date', 'Planned date', 'date'), quantity,
])

export const manufacturingPolicyForm = {
  path: '/manufacturing/policy', method: 'put', action: 'Save manufacturing accounts',
  fields: [
    field('wip_account_id', 'Work-in-progress asset account', 'reference', '/accounting/accounts'),
    field('loss_account_id', 'Production loss account', 'reference', '/accounting/accounts'),
    field('scrap_account_id', 'Scrap expense account', 'reference', '/accounting/accounts', true),
  ],
}

const orderColumns = ['reference', 'product_id', 'recipe', 'warehouse_id', 'planned_date', 'quantity', 'status']
const outputColumns = ['batch_code', 'order_reference', 'product_id', 'produced_on', 'expiry_date', 'quantity', 'disposition', 'batch_status', 'cost']
const costColumns = ['reference', 'order_id', 'source_line_id', 'accounting_date', 'amount', 'journal_id']
const consumeColumns = ['reference', 'order_reference', 'product_id', 'accounting_date', 'quantity', 'use', 'cost']

export const manufacturingDefinitions = {
  boms: {
    endpoint: '/manufacturing/boms', columns: ['code', 'name', 'product_id'], detail: true,
    filters: [field('q', 'Search BOMs')],
    form: mutation('Save BOM', '/manufacturing/boms', 'bom:create', [
      field('code', 'BOM code'), field('name', 'BOM name'),
      field('product_id', 'Finished product', 'reference', '/manufacturing/options/finished'),
    ]),
  },
  'production-schedules': {
    endpoint: '/manufacturing/schedules', columns: ['code', 'name', 'timezone', 'starts_on', 'ends_on', 'weekdays', 'generated_through', 'enabled'],
    form: scheduleForm, detail: true,
  },
  'work-orders': {
    endpoint: '/manufacturing/orders', columns: orderColumns, filters: [field('q', 'Search orders')], detail: true, form: orderForm,
  },
  'material-availability': {
    endpoint: '/manufacturing/orders', columns: orderColumns, detail: true, filters: [field('q', 'Search orders')],
  },
  'material-consumption': { endpoint: '/manufacturing/activity/consumption', columns: consumeColumns },
  'production-output': { endpoint: '/manufacturing/activity/outputs', columns: outputColumns },
  'finished-batches': { endpoint: '/manufacturing/finished-batches', columns: outputColumns },
  'labor-costs': { endpoint: '/manufacturing/activity/labor', columns: costColumns },
  'overhead-costs': { endpoint: '/manufacturing/activity/overhead', columns: costColumns },
  wastage: { endpoint: '/manufacturing/activity/wastage', columns: consumeColumns },
  'rejected-output': { endpoint: '/manufacturing/activity/rejected', columns: outputColumns },
  rework: { endpoint: '/manufacturing/activity/rework', columns: outputColumns },
  'quality-checks': { endpoint: '/manufacturing/activity/quality', columns: ['output_id', 'accounting_date', 'disposition', 'notes'] },
  'production-costs': {
    endpoint: '/manufacturing/production-costs', columns: ['reference', 'status', 'estimated_material_cost', 'material_cost', 'labor_cost',
      'overhead_cost', 'finished_cost', 'abnormal_material_cost', 'rejected_output_cost', 'closing_loss', 'remaining_wip'],
  },
}

function orderActions(row, can) {
  const path = `/manufacturing/orders/${row.id}`
  if (row.status === 'draft' && can('production_planning:approve')) return [{ action: 'Release work order', path: path + '/release', fields: [] }]
  if (row.status !== 'released') return []
  const actions = []
  const materials = row.lines.map((line) => ({
    value: line.product_id, label: `${line.product_name} · ${line.reserved_quantity} reserved`,
  }))
  const products = field('product_id', 'Order material', 'select', materials)
  const pending = row.outputs.filter((output) => !output.finalized_on)
  const outputOptions = pending.map((output) => ({ value: output.id, label: `${output.batch_code} · ${output.disposition || 'awaiting inspection'}` }))
  if (can('manufacturing:post')) {
    actions.push({
      action: 'Post material consumption', path: path + '/consume',
      fields: [reference, date, reason, products, field('unit_id', 'Issued unit', 'reference', '/manufacturing/options/unit'),
        stockBatch, field('quantity', 'Issued quantity', 'decimal'), field('use', 'Material use', 'select', ['production', 'normal_waste', 'abnormal_loss'])],
      initial: { use: 'production' },
    })
    const ready = outputOptions.filter((item) => ['pass', 'reject', 'scrap'].includes(pending.find((output) => output.id === item.value).disposition))
    if (ready.length) actions.push({
      action: 'Complete batch', path: path + '/complete',
      fields: [field('output_id', 'Inspected batch', 'select', ready), date, { ...reason, label: 'Approved variance reason', optional: true }],
    })
    if (!pending.length && can('manufacturing:approve')) actions.push({
      action: 'Close work order', path: path + '/complete', fields: [date, reason], defaults: { close_order: true },
    })
  }
  if (can('manufacturing:approve')) actions.push({
    action: 'Replace material reservation', path: path + '/reserve-material',
    fields: [products, stockBatch, { ...quantity, label: 'New reserved base quantity' }, reason],
  })
  if (can('manufacturing:create')) actions.push({
    action: 'Record production output', path: path + '/record-output',
    fields: [reference, field('code', 'Unique batch code'), field('produced_on', 'Production date', 'date'),
      field('expiry_date', 'Expiry date', 'date', undefined, true), quantity,
      field('kind', 'Output type', 'select', ['finished', 'rejected', 'rework', 'scrap'])],
    initial: { kind: 'finished' },
  })
  if (can('quality_control:post') && pending.length) actions.push({
    action: 'Record quality inspection', path: path + '/quality-checks',
    fields: [field('output_id', 'Batch', 'select', outputOptions), date,
      field('disposition', 'Disposition', 'select', ['pass', 'quarantine', 'reject', 'rework', 'scrap']), field('notes', 'Inspection notes', 'textarea')],
    lines: [field('name', 'Check criterion'), field('passed', 'Result', 'select', ['pass', 'fail'])],
    transform: ({ lines, ...values }) => ({ ...values, checks: lines.map(({ name, passed }) => ({ name, passed: passed === 'pass' })) }),
  })
  if (can('production_costing:post')) actions.push({
    action: 'Post production cost', path: path + '/costs',
    fields: [reference, date, reason, field('kind', 'Cost type', 'select', ['labor', 'overhead']),
      field('source_line_id', 'Posted expense debit', 'reference', '/manufacturing/cost-sources'), field('amount', 'Allocate amount', 'decimal')],
  })
  return actions
}

export function manufacturingActions(resource, row, can) {
  if (['work-orders', 'material-availability'].includes(resource.id)) return orderActions(row, can)
  if (resource.id === 'production-schedules') {
    return [
      ...(can('production_planning:update') ? [{ ...scheduleForm, action: 'Edit schedule',
        path: `/manufacturing/schedules/${row.id}`, method: 'patch', initialLines: row.lines,
        initial: { ...row, state: row.enabled ? 'enabled' : 'disabled' } }] : []),
      ...(can('production_planning:create') ? [{ action: 'Generate work orders', path: `/manufacturing/schedules/${row.id}/generate`,
        fields: [field('through', 'Generate through date', 'date', undefined, true)] }] : []),
    ]
  }
  if (resource.id !== 'boms') return []
  return [
    ...(can('bom:create') ? [{ action: 'Add recipe version', path: `/manufacturing/boms/${row.id}/versions`,
      fields: [field('yield_quantity', 'Yield in finished base units', 'decimal')],
      lines: [field('product_id', 'Component', 'reference', '/manufacturing/options/material'),
        field('unit_id', 'Recipe unit', 'reference', '/manufacturing/options/unit'), field('quantity', 'Recipe quantity', 'decimal')] }] : []),
    ...(can('bom:approve') ? row.versions.filter((item) => !item.approved).map((item) => ({
      action: `Approve version ${item.version}`, path: `/manufacturing/bom-versions/${item.id}/approve`, fields: [],
    })) : []),
  ]
}
