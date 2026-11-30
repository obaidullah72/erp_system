const text = (name, label, extra = {}) => ({ name, label, type: 'text', ...extra })
const ref = (name, label, endpoint, required = false) => ({ name, label, type: 'reference', endpoint, required })
const money = (name, label, precision = 6) => ({ name, label, type: 'decimal', precision, required: true, default: '0' })
const named = [text('code', 'Code', { required: true, maxLength: 80 }), text('name', 'Name', { required: true, maxLength: 160 })]
const party = [...named, text('tax_id', 'Tax identifier'), money('credit_limit', 'Credit limit'), { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'integer', default: 0, min: 0, max: 3650 }]
export const masterDefinitions = {
  units: { title: 'Units', fields: [...named, { name: 'fractional', label: 'Allow fractional quantities', type: 'checkbox', default: false }, { name: 'precision', label: 'Quantity decimal places', type: 'integer', default: 0, min: 0, max: 6 }], columns: ['code', 'name', 'active'] },
  categories: { title: 'Categories', fields: [...named, ref('parent_id', 'Parent category', '/categories')], columns: ['code', 'name', 'active'] },
  brands: { title: 'Brands', fields: named, columns: ['code', 'name', 'active'] },
  manufacturers: { title: 'Manufacturers', fields: named, columns: ['code', 'name', 'active'] },
  warehouses: { title: 'Warehouses', fields: [...named, text('address', 'Address', { type: 'textarea', maxLength: 1000 })], columns: ['code', 'name', 'active'] },
  products: { title: 'Products', fields: [
    text('sku', 'SKU', { required: true, maxLength: 80 }), text('name', 'Name', { required: true, maxLength: 160 }),
    text('barcode', 'Barcode', { maxLength: 120 }), text('qr_code', 'QR identifier', { maxLength: 250 }),
    ref('base_unit_id', 'Base unit', '/units', true), ref('category_id', 'Category', '/categories'), ref('brand_id', 'Brand', '/brands'), ref('manufacturer_id', 'Manufacturer', '/manufacturers'),
    text('classification', 'Commercial classification', { default: 'general_trading', required: true }),
    { name: 'kind', label: 'Inventory behavior', type: 'select', default: 'stock', options: ['stock', 'service', 'raw_material', 'finished_good'], required: true },
    text('description', 'Description', { type: 'textarea', maxLength: 4000 }),
    money('purchase_price', 'Purchase reference price'), money('wholesale_price', 'Wholesale price'), money('retail_price', 'Retail price'), money('minimum_selling_price', 'Minimum selling price'), money('minimum_stock', 'Minimum stock'),
  ], columns: ['sku', 'name', 'retail_price', 'active'] },
  'unit-conversions': { title: 'Product unit conversions', endpoint: '/product-unit-conversions', fields: [ref('product_id', 'Product', '/products', true), ref('unit_id', 'Alternative unit', '/units', true), { ...money('factor', 'Base units per alternative unit'), positive: true, default: '1' }], columns: ['product_id', 'unit_id', 'factor', 'active'] },
  customers: { title: 'Customers', role: 'customer', fields: party, columns: ['code', 'name', 'active'] },
  suppliers: { title: 'Suppliers', role: 'supplier', fields: party, columns: ['code', 'name', 'active'] },
  vendors: { title: 'Vendors', role: 'vendor', fields: party, columns: ['code', 'name', 'active'] },
  'opening-balances': { title: 'Opening balance drafts', endpoint: '/opening-balance-drafts', fields: [
    ref('party_id', 'Party', '/parties', true), { name: 'role', label: 'Party role', type: 'select', options: ['customer', 'supplier', 'vendor'], required: true },
    text('reference', 'Opening reference', { required: true, maxLength: 80 }), { name: 'accounting_date', label: 'Opening date', type: 'date', required: true },
    { ...money('amount', 'Opening amount', 2), positive: true, default: '' }, text('currency', 'Currency', { required: true, pattern: 'currency' }),
    ref('account_id', 'Receivable/payable account (optional)', '/account-options'), ref('offset_account_id', 'Offset account (optional)', '/account-options'),
  ], columns: ['reference', 'role', 'amount', 'currency', 'status'] },
}
