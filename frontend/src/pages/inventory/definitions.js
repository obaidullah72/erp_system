import { manufacturingDefinitions } from '../manufacturing/definitions'
import { commercialDefinitions } from '../commercial/definitions'
import { accountingDefinitions } from '../accounting/definitions'
import { salesDefinitions } from '../sales/definitions'
import { purchaseDefinitions } from '../purchases/definitions'

const field = (name, label, type = 'text', options) => ({ name, label, type, options })
export const product = field('product_id', 'Product', 'reference', '/products')
export const warehouse = field('warehouse_id', 'Warehouse', 'reference', '/warehouses')
export const batch = { ...field('batch_id', 'Batch', 'reference', '/batches'), optional: true }
const reference = field('reference', 'Reference')
const reason = field('reason', 'Reason')
const date = field('accounting_date', 'Posting date', 'date')
const unit = field('unit_id', 'Unit', 'reference', '/units')
const quantity = field('quantity', 'Quantity', 'decimal')
const unitCost = field('unit_cost', 'Cost per base unit', 'decimal')
const item = [product, unit, quantity, batch]
const document = [reference, reason, date]
const countLines = [product, batch, field('counted', 'Counted base quantity', 'decimal'), { ...unitCost, label: 'Cost per base unit for previously empty stock', optional: true }]
const balanceColumns = ['product_id', 'warehouse_id', 'batch_code', 'batch_status', 'on_hand', 'reserved', 'available', 'value']
const movementColumns = ['transaction.accounting_date', 'transaction.reference', 'transaction.kind', 'product_id', 'warehouse_id', 'batch_id', 'unit_id', 'original_quantity', 'quantity', 'value', 'transaction.journal_id']
const status = field('status', 'Batch status', 'select', ['eligible', 'quarantined', 'rejected'])
const adjustmentKinds = ['stock_in', 'stock_out', 'increase', 'decrease', 'damage', 'customer_return', 'supplier_return']
const adjustment = {
  path: '/inventory/adjustments', permission: 'inventory:post', action: 'Post adjustment',
  fields: [...document, field('kind', 'Movement type', 'select', adjustmentKinds), warehouse, ...item],
}
const filters = [product, warehouse, batch]
const asOf = field('as_of', 'As of date', 'date')
const from = field('from_date', 'Start date', 'date')
const through = field('through_date', 'End date', 'date')

export const inventoryDefinitions = {
  ...purchaseDefinitions,
  ...salesDefinitions,
  ...accountingDefinitions,
  ...commercialDefinitions,
  ...manufacturingDefinitions,
  stock: { endpoint: '/inventory/balances', columns: balanceColumns, filters },
  'stock-movements': { endpoint: '/inventory/movements', columns: movementColumns, filters: [...filters, from, through], detail: true },
  'opening-stock': {
    endpoint: '/inventory/movements', params: { kind: 'opening' }, columns: movementColumns, filters, detail: true,
    form: { path: '/inventory/openings', permission: 'inventory:post', action: 'Post opening stock', fields: [...document, warehouse, ...item, unitCost] },
  },
  'stock-adjustments': {
    endpoint: '/inventory/movements', params: { kind: 'adjustment' }, columns: movementColumns, filters, detail: true,
    form: adjustment,
  },
  'damaged-stock': {
    endpoint: '/inventory/movements', params: { kind: 'damage' }, columns: movementColumns, filters, detail: true,
    form: { ...adjustment, action: 'Post damage', defaults: { kind: 'damage' }, fields: adjustment.fields.filter(({ name }) => name !== 'kind') },
  },
  reservations: {
    endpoint: '/inventory/reservations', columns: ['reference', 'status', 'created_at'], detail: true,
    form: { path: '/inventory/reservations', permission: 'inventory:create', action: 'Reserve stock', fields: [reference, warehouse, ...item] },
  },
  'warehouse-transfers': {
    endpoint: '/inventory/transfers', columns: ['reference', 'source_warehouse_id', 'destination_warehouse_id', 'accounting_date', 'transaction_id'], detail: true,
    form: { path: '/inventory/transfers', permission: 'inventory:create', action: 'Save transfer draft', fields: [...document, field('source_warehouse_id', 'Source warehouse', 'reference', '/warehouses'), field('destination_warehouse_id', 'Destination warehouse', 'reference', '/warehouses')], lines: item },
  },
  'physical-counts': {
    endpoint: '/inventory/counts', columns: ['reference', 'warehouse_id', 'created_at', 'transaction_id'], detail: true,
    form: { path: '/inventory/counts', permission: 'inventory:create', action: 'Save count session', fields: [...document, warehouse], lines: countLines },
  },
  'inventory-reconciliation': { endpoint: '/inventory/movements', params: { kind: 'count' }, columns: movementColumns, filters, detail: true },
  'stock-valuation': {
    endpoint: '/inventory/valuation', columns: ['product_id', 'warehouse_id', 'batch_id', 'opening_quantity', 'opening_value', 'closing_quantity', 'closing_value'], filters: [...filters, from, asOf],
  },
  batches: {
    endpoint: '/batches', columns: ['code', 'product_id', 'received_date', 'expiry_date', 'effective_status'], filters: [product, field('q', 'Search batch code')], detail: true,
    form: { path: '/batches', permission: 'batches:create', action: 'Create batch', fields: [product, field('code', 'Batch code'), field('received_date', 'Receipt date', 'date'), { ...field('expiry_date', 'Expiry date', 'date'), optional: true }, status], defaults: { status: 'eligible' } },
  },
  'stock-alerts': {
    endpoint: '/inventory/alerts', columns: ['product_id', 'warehouse_id', 'threshold', 'available'], filters: [product, warehouse],
    form: { path: '/inventory/alert-rules', method: 'put', permission: 'inventory:update', action: 'Save reorder threshold', fields: [product, warehouse, field('threshold', 'Reorder threshold', 'decimal')] },
  },
}

export const issueFields = {
  stock_in: [unitCost],
  increase: [unitCost],
  stock_out: [{ ...field('reservation_id', 'Reservation', 'reference', '/inventory/reservations'), optional: true }],
  customer_return: [field('original_movement_id', 'Original movement ID')],
  supplier_return: [field('original_movement_id', 'Original movement ID')],
}

export const forms = {
  accounts: {
    path: '/accounts', action: 'Create account',
    fields: [field('code', 'Account code'), field('name', 'Account name'), field('kind', 'Account type', 'select', ['asset', 'liability', 'equity', 'income', 'expense'])],
  },
  policy: {
    path: '/inventory/policy', method: 'put', action: 'Save inventory policy',
    fields: [field('asset_account_id', 'Inventory asset account', 'reference', '/account-options'),
      field('opening_account_id', 'Opening offset account', 'reference', '/account-options'),
      field('adjustment_account_id', 'Adjustment offset account', 'reference', '/account-options'),
      field('allocation', 'Allocation order', 'select', ['FEFO', 'FIFO'])],
  },
  reversal: { action: 'Reverse transaction', fields: document },
  postDate: { fields: [{ ...date, optional: true }] },
  batchStatus: { method: 'patch', action: 'Update batch status', fields: [status] },
}
