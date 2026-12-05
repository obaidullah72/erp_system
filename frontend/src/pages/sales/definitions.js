const field = (name, label, type = 'text', options, optional = false) => ({ name, label, type, options, optional })
const reference = field('reference', 'Reference')
const date = field('accounting_date', 'Posting date', 'date')
const reason = field('reason', 'Reason')
const product = field('product_id', 'Product', 'reference', '/products')
const customer = field('customer_id', 'Customer', 'reference', '/customers', true)
const amounts = ['total', 'paid', 'credited', 'outstanding']

const salesForm = {
  path: '/sales/invoices', action: 'Save sales invoice', permission: 'sales:create', saleLines: true,
  fields: [
    reference, date, customer, field('warehouse_id', 'Warehouse', 'reference', '/sales/warehouse-options'),
    field('price_type', 'Price list', 'select', ['retail', 'wholesale']),
  ],
  initial: { price_type: 'retail' },
  lines: [
    { ...product, placeholder: 'Search by name, SKU, or barcode…' }, field('unit_id', 'Unit', 'reference', '/units'), field('quantity', 'Entered quantity', 'decimal'),
    field('discount', 'Line discount', 'decimal', undefined, true),
    field('batch_id', 'Batch', 'reference', '/sales/batch-options', true),
  ],
}

export const salesDefinitions = {
  'sales-invoices': {
    endpoint: '/sales/invoices', columns: ['reference', 'customer_name', 'accounting_date', 'price_type', 'status', ...amounts],
    filters: [field('q', 'Search by reference'), customer, product], form: salesForm, detail: true,
  },
  'sales-returns': {
    endpoint: '/sales/returns', columns: ['reference', 'accounting_date', 'subtotal', 'tax', 'reason', 'journal_id'], detail: true,
  },
}

export const salesPolicyForm = {
  path: '/sales/policy', method: 'put', action: 'Save sales account mappings',
  fields: [
    field('receivable_account_id', 'Receivables account', 'reference', '/account-options'),
    field('revenue_account_id', 'Sales revenue account', 'reference', '/account-options'),
    field('cost_account_id', 'Cost of goods sold account', 'reference', '/account-options'),
    field('tax_account_id', 'Sales tax account', 'reference', '/account-options', true),
    field('tax_rate', 'Sales tax rate (%)', 'decimal', undefined, true),
  ],
}

export const paymentMethodForm = {
  path: '/payments/methods', method: 'put', action: 'Save payment method',
  initial: { status: 'active' },
  fields: [
    field('name', 'Payment method name'), field('account_id', 'Cash or bank account', 'reference', '/account-options'),
    field('status', 'Status', 'select', ['active', 'inactive']),
  ],
  transform: ({ status, ...payload }) => ({ ...payload, active: status === 'active' }),
}

function methodField(methods, optional = false) {
  return field('method_id', 'Payment method', 'select', methods.filter((method) => method.active)
    .map((method) => ({ value: method.id, label: method.name })), optional)
}

export function checkoutForm(methods, canApprove) {
  return {
    ...salesForm, path: '/sales/checkout', action: 'Post checkout',
    lines: salesForm.lines.filter((entry) => canApprove || entry.name !== 'discount'),
    fields: [...salesForm.fields, methodField(methods, true),
      field('payment_amount', 'Amount received', 'decimal', undefined, true)],
    transform: ({ method_id, payment_amount, ...payload }) =>
      method_id || payment_amount ? { ...payload, payment: { method_id, amount: payment_amount, reference: payload.reference } } : payload,
  }
}

export function paymentAction(row, methods, type) {
  return {
    action: 'Post payment', path: '/payments', initial: { amount: row.outstanding },
    defaults: { invoice_type: type, invoice_id: row.id },
    fields: [reference, date, methodField(methods), field('amount', 'Settlement amount', 'decimal')],
  }
}

export function salesActions(row, methods, can) {
  const path = `/sales/invoices/${row.id}`
  if (row.status === 'draft' && can('sales:post')) {
    return [{ action: 'Post sales invoice', path: path + '/post', fields: [] }]
  }
  if (row.status !== 'posted') return []
  const actions = []
  if (Number(row.outstanding) > 0 && (can('sales:post') || can('cash_bank:post'))) {
    actions.push(paymentAction(row, methods, 'sale'))
  }
  if (row.price_type !== 'opening' && can('returns_adjustments:post')) {
    const options = row.lines.flatMap((line) => line.allocations.map((entry) => ({
      value: entry.id, label: `${line.product_name} · ${entry.batch_code || 'Unbatched'} · ${entry.quantity} base units sold`,
    })))
    actions.push({
      action: 'Post sales return', path: '/sales/returns', defaults: { invoice_id: row.id },
      fields: [reference, date, reason, ...(can('returns_adjustments:reverse') && row.payments?.length
        ? [field('refund_payment_id', 'Original payment to refund', 'select', row.payments.map((payment) => ({
            value: payment.id, label: `${payment.reference} · ${row.currency} ${payment.amount}`,
          })), true)] : [])],
      lines: [field('allocation_id', 'Original stock allocation', 'select', options),
        field('quantity', 'Base quantity returned', 'decimal'),
        field('disposition', 'Disposition', 'select', ['resalable', 'damaged', 'quarantined'])],
    })
  }
  if (row.price_type !== 'opening' && !Number(row.paid) && !Number(row.credited) && can('sales:reverse')) {
    actions.push({ action: 'Reverse sales invoice', path: path + '/reverse', fields: [reference, date, reason] })
  }
  return actions
}
