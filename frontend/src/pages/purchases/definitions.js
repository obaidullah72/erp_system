const field = (name, label, type = 'text', options) => ({ name, label, type, options })
const reference = field('reference', 'Reference')
const date = field('accounting_date', 'Posting date', 'date')
const supplier = field('supplier_id', 'Supplier', 'reference', '/suppliers')
const quantity = field('quantity', 'Quantity in ordered unit', 'decimal')

const order = {
  path: '/purchases/orders', action: 'Save purchase order', permission: 'purchases:create',
  fields: [reference, supplier, field('warehouse_id', 'Warehouse', 'reference', '/warehouses')],
  lines: [
    field('product_id', 'Product', 'reference', '/products'),
    field('unit_id', 'Unit', 'reference', '/units'),
    quantity,
    field('unit_cost', 'Cost per base unit', 'decimal'),
  ],
}

export const purchaseDefinitions = {
  'purchase-orders': {
    endpoint: '/purchases/orders', columns: ['reference', 'supplier_name', 'warehouse_id', 'status'],
    filters: [field('q', 'Search by reference'), supplier], form: order, detail: true,
  },
  'goods-receipts': {
    endpoint: '/purchases/receipts', columns: ['reference', 'order_reference', 'supplier_name', 'accounting_date', 'journal_id'],
    filters: [supplier], detail: true,
  },
  'supplier-invoices': {
    endpoint: '/purchases/invoices', columns: ['reference', 'supplier_name', 'accounting_date', 'due_date', 'total', 'posted', 'journal_id'],
    filters: [supplier], detail: true,
  },
}

export const purchasePolicyForm = {
  path: '/purchases/policy', method: 'put', action: 'Save purchase account mappings',
  fields: [
    field('clearing_account_id', 'Receipt clearing account', 'reference', '/account-options'),
    field('payable_account_id', 'Supplier payable account', 'reference', '/account-options'),
  ],
}

export function purchaseActions(resource, row, can) {
  const actions = []
  if (resource.id === 'purchase-orders') {
    if (row.status === 'draft' && can('purchases:update')) {
      actions.push({ ...order, path: `/purchases/orders/${row.id}`, method: 'patch',
        action: 'Edit purchase order', initial: row, initialLines: row.lines })
    }
    if (row.status === 'draft' && can('purchases:approve')) {
      actions.push({ action: 'Approve order', path: `/purchases/orders/${row.id}/approve`, fields: [] })
    }
    const outstanding = row.lines.filter((line) => Number(line.remaining) > 0)
    if (row.status === 'approved' && outstanding.length && can('purchases:post') && can('accounting:post')) {
      actions.push({
        action: 'Post receipt', path: '/purchases/receipts', fields: [reference, date],
        defaults: { order_id: row.id }, lineProducts: Object.fromEntries(outstanding.map((line) => [line.id, line.product_id])),
        lines: [
          { ...field('order_line_id', 'Order line', 'select', outstanding.map((line, index) => ({
            value: line.id, label: `${index + 1}. ${line.product_name} · ${line.remaining} base units outstanding`,
          }))) },
          quantity,
          { ...field('batch_id', 'Batch', 'reference', '/batches'), optional: true },
        ],
      })
    }
  }
  if (resource.id === 'goods-receipts' && can('purchases:create')) {
    const unmatched = row.lines.filter((line) => Number(line.unmatched) > 0)
    if (unmatched.length) actions.push({
      action: 'Create supplier invoice', path: '/purchases/invoices', defaults: { supplier_id: row.supplier_id },
      fields: [reference, date],
      lines: [
        field('receipt_line_id', 'Receipt line', 'select', unmatched.map((line, index) => ({
          value: line.id, label: `${index + 1}. ${line.product_name} · ${line.unmatched} base units unmatched`,
        }))),
        field('base_quantity', 'Base quantity to invoice', 'decimal'),
      ],
    })
  }
  if (resource.id === 'supplier-invoices' && !row.posted && can('purchases:post') && can('accounting:post')) {
    actions.push({ action: 'Post supplier invoice', path: `/purchases/invoices/${row.id}/post`, fields: [] })
  }
  return actions
}
