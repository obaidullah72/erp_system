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
    endpoint: '/purchases/receipts', columns: ['reference', 'order_reference', 'supplier_name', 'accounting_date', 'freight_amount', 'journal_id'],
    filters: [supplier], detail: true,
  },
  'supplier-invoices': {
    endpoint: '/purchases/invoices', columns: ['reference', 'source_kind', 'supplier_name', 'accounting_date', 'due_date', 'total', 'paid', 'credited', 'outstanding', 'posted', 'journal_id'],
    filters: [supplier], detail: true,
  },
  'purchase-returns': {
    endpoint: '/purchases/returns', columns: ['reference', 'accounting_date', 'total', 'reason', 'journal_id'], detail: true,
  },
}

export const purchasePolicyForm = {
  path: '/purchases/policy', method: 'put', action: 'Save purchase account mappings',
  fields: [
    field('clearing_account_id', 'Receipt clearing account', 'reference', '/account-options'),
    field('payable_account_id', 'Supplier payable account', 'reference', '/account-options'),
    { ...field('tax_account_id', 'Recoverable tax account', 'reference', '/account-options'), optional: true },
    { ...field('variance_account_id', 'Purchase variance account', 'reference', '/account-options'), optional: true },
    { ...field('tax_rate', 'Purchase tax rate (%)', 'decimal'), optional: true },
    { ...field('over_receipt_percent', 'Over-receipt tolerance (%)', 'decimal'), optional: true },
  ],
}

export function purchaseActions(resource, row, can) {
  const actions = []
  const approve = can('purchases:approve')
  if (resource.id === 'purchase-orders') {
    if (row.status === 'draft' && can('purchases:update')) {
      actions.push({ ...order, path: `/purchases/orders/${row.id}`, method: 'patch',
        action: 'Edit purchase order', initial: row, initialLines: row.lines })
    }
    if (row.status === 'draft' && can('purchases:approve')) {
      actions.push({ action: 'Approve order', path: `/purchases/orders/${row.id}/approve`, fields: [] })
    }
    const outstanding = row.lines.filter((line) => Number(approve ? line.tolerance_remaining : line.remaining) > 0)
    if (row.status === 'approved' && outstanding.length && can('purchases:post') && can('accounting:post')) {
      actions.push({
        action: 'Post receipt', path: '/purchases/receipts',
        fields: [reference, date, ...(approve ? [
          { ...field('landed_charge', 'Goods supplier landed charge', 'decimal'), optional: true },
          { ...field('freight_supplier_id', 'Third-party freight supplier', 'reference', '/suppliers'), optional: true },
          { ...field('freight_reference', 'Carrier invoice number'), optional: true },
          { ...field('freight_amount', 'Third-party freight amount', 'decimal'), optional: true },
          { ...field('freight_due_date', 'Carrier invoice due date', 'date'), optional: true },
        ] : [])],
        validate: ({ freight_supplier_id: carrier, freight_reference: number, freight_amount: amount, freight_due_date: due }) =>
          (carrier || number || amount || due) && !(carrier && number && amount) ? 'Enter the carrier, invoice number and freight amount.' : '',
        transform: ({ freight_supplier_id: supplier_id, freight_reference: reference, freight_amount: amount, freight_due_date: due_date, ...values }) =>
          supplier_id ? { ...values, external_freight: { supplier_id, reference, amount, due_date } } : values,
        defaults: { order_id: row.id }, lineProducts: Object.fromEntries(outstanding.map((line) => [line.id, line.product_id])),
        lines: [
          { ...field('order_line_id', 'Order line', 'select', outstanding.map((line, index) => ({
            value: line.id, label: `${index + 1}. ${line.product_name} · ${approve ? line.tolerance_remaining : line.remaining} base units allowed`,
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
      fields: [reference, date, ...(approve ? [{ ...field('discount', 'Invoice discount', 'decimal'), optional: true }] : [])],
      lines: [
        field('receipt_line_id', 'Receipt line', 'select', unmatched.map((line, index) => ({
          value: line.id, label: `${index + 1}. ${line.product_name} · ${line.unmatched} base units unmatched`,
        }))),
        field('base_quantity', 'Base quantity to invoice', 'decimal'),
      ],
    })
  }
  if (resource.id === 'goods-receipts' && can('returns_adjustments:post')) {
    const unmatched = row.lines.filter((line) => Number(line.unmatched) > 0)
    if (unmatched.length) actions.push({
      action: 'Post unmatched receipt return', path: '/purchases/returns/receipt', defaults: { receipt_id: row.id },
      fields: [reference, date, field('reason', 'Reason')],
      lines: [field('receipt_line_id', 'Unmatched receipt line', 'select', unmatched.map((line) => ({
        value: line.id, label: `${line.product_name} · ${line.unmatched} base units unmatched`,
      }))), field('quantity', 'Base quantity returned', 'decimal')],
    })
  }
  if (resource.id === 'supplier-invoices' && !row.posted && can('purchases:post') && can('accounting:post')) {
    actions.push({ action: 'Post supplier invoice', path: `/purchases/invoices/${row.id}/post`, fields: [] })
  }
  if (resource.id === 'supplier-invoices' && row.posted && row.source_kind === 'purchase' && can('returns_adjustments:post')) {
    actions.push({
      action: 'Post purchase return', path: '/purchases/returns', defaults: { invoice_id: row.id },
      fields: [reference, date, field('reason', 'Reason'),
        ...(can('returns_adjustments:reverse') && row.payments?.length
          ? [{ ...field('reimbursement_payment_id', 'Original reimbursed payment', 'select', row.payments.map((payment) => ({
              value: payment.id, label: `${payment.reference} · ${payment.amount}`,
            }))), optional: true }] : [])],
      lines: [field('invoice_line_id', 'Matched invoice line', 'select', row.lines.map((line, index) => ({
        value: line.id, label: `Line ${index + 1} · ${line.base_quantity} base units billed`,
      }))), field('quantity', 'Base quantity returned', 'decimal')],
    })
  }
  return actions
}
