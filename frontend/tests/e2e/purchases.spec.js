import { expect, test } from '@playwright/test'

test('partial goods receipt posts a carrier payable and a separate supplier debit note', async ({ page, request }) => {
  test.setTimeout(90000)
  const credentials = { business: 'demo', email: 'admin@example.com', password: 'browser-test-password' }
  const login = await request.post('/api/v1/auth/login', { data: credentials, headers: { 'X-ERP-CSRF': '1' } })
  expect(login.ok()).toBe(true)
  const token = (await login.json()).access_token
  const auth = { Authorization: `Bearer ${token}` }

  async function create(path, data) {
    const response = await request.post('/api/v1' + path, { data, headers: {
      ...auth, 'Idempotency-Key': crypto.randomUUID(),
    } })
    expect(response.status(), await response.text()).toBe(201)
    return (await response.json()).id
  }

  const unit = await create('/units', { code: 'PUR-EA', name: 'Purchase each' })
  const product = await create('/products', { sku: 'PUR-ITEM', name: 'Purchase item', base_unit_id: unit })
  const warehouse = await create('/warehouses', { code: 'PUR-WH', name: 'Purchase warehouse' })
  const supplier = await create('/suppliers', { code: 'PUR-SUP', name: 'Purchase supplier' })
  const carrier = await create('/suppliers', { code: 'PUR-CARRIER', name: 'Freight carrier' })
  const policy = await request.get('/api/v1/inventory/policy', { headers: auth })
  const inventory = await policy.json()
  // The inventory browser test may already have configured this shared test business.
  if (!inventory.asset_account_id) {
    const asset = await create('/accounts', { code: 'PUR-ASSET', name: 'Inventory asset', kind: 'asset' })
    const equity = await create('/accounts', { code: 'PUR-EQUITY', name: 'Opening equity', kind: 'equity' })
    const expense = await create('/accounts', { code: 'PUR-EXP', name: 'Stock adjustment', kind: 'expense' })
    const response = await request.put('/api/v1/inventory/policy', { headers: auth, data: {
      asset_account_id: asset, opening_account_id: equity, adjustment_account_id: expense,
    } })
    expect(response.ok(), await response.text()).toBe(true)
  }
  const clearing = await create('/accounts', { code: 'PUR-GRNI', name: 'Receipt clearing', kind: 'liability' })
  const payable = await create('/accounts', { code: 'PUR-AP', name: 'Supplier payables', kind: 'liability' })
  const variance = await create('/accounts', { code: 'PUR-VAR', name: 'Purchase variance', kind: 'expense' })
  const configured = await request.put('/api/v1/purchases/policy', { headers: auth, data: {
    clearing_account_id: clearing, payable_account_id: payable, variance_account_id: variance,
  } })
  expect(configured.ok(), await configured.text()).toBe(true)

  await page.goto('/login')
  await page.getByLabel('Business code').fill(credentials.business)
  await page.getByLabel('Email', { exact: true }).fill(credentials.email)
  await page.getByLabel('Password', { exact: true }).fill(credentials.password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Welcome, First administrator' })).toBeVisible({ timeout: 15000 })

  async function formFor(action) {
    await page.getByRole('button', { name: action, exact: true }).click()
    return page.locator('form').filter({ has: page.getByRole('heading', { name: action, exact: true }) })
  }

  await page.goto('/purchase-orders')
  let form = await formFor('Save purchase order')
  await form.getByLabel('Reference *', { exact: true }).fill('Browser purchase order')
  await form.getByLabel('Supplier *', { exact: true }).selectOption(supplier)
  await form.getByLabel('Warehouse *', { exact: true }).selectOption(warehouse)
  await form.getByLabel('Product *', { exact: true }).selectOption(product)
  await form.getByLabel('Unit *', { exact: true }).selectOption(unit)
  await form.getByLabel('Quantity in ordered unit *').fill('10')
  await form.getByLabel('Cost per base unit *').fill('5')
  await form.getByRole('button', { name: 'Save purchase order' }).click()
  await page.getByRole('row').filter({ hasText: 'Browser purchase order' }).getByRole('link', { name: 'View' }).click()

  form = await formFor('Approve order')
  await form.getByRole('checkbox').check()
  await form.getByRole('button', { name: 'Approve order' }).click()
  form = await formFor('Post receipt')
  await form.getByLabel('Reference *', { exact: true }).fill('Browser receipt')
  await form.getByLabel('Posting date *').fill('2026-01-01')
  await form.getByLabel('Order line *', { exact: true }).selectOption({ index: 1 })
  await form.getByLabel('Quantity in ordered unit *').fill('4')
  await form.getByRole('checkbox').check()
  await form.getByLabel('Third-party freight supplier', { exact: true }).selectOption(carrier)
  await form.getByLabel('Carrier invoice number').fill('FREIGHT-BROWSER-1')
  await form.getByLabel('Third-party freight amount').fill('8')
  await form.getByRole('checkbox').check()
  await form.getByRole('button', { name: 'Post receipt' }).click()
  await expect(page.getByText('6.000000', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'View receipt' }).click()

  await expect(page.getByRole('link', { name: 'View carrier payable' })).toBeVisible()
  form = await formFor('Create supplier invoice')
  await form.getByLabel('Reference *', { exact: true }).fill('Browser supplier invoice')
  await form.getByLabel('Posting date *').fill('2026-01-01')
  await form.getByLabel('Receipt line *', { exact: true }).selectOption({ index: 1 })
  await form.getByLabel('Base quantity to invoice *').fill('4')
  await form.getByRole('button', { name: 'Create supplier invoice' }).click()
  await page.getByRole('link', { name: 'View supplier invoice' }).click()

  form = await formFor('Post supplier invoice')
  await form.getByRole('checkbox').check()
  await form.getByRole('button', { name: 'Post supplier invoice' }).click()
  await expect(page.getByText('20.00', { exact: true }).first()).toBeVisible()
  const supplierInvoice = page.url().split('/').pop()
  await page.goto('/commercial-notes')
  form = await formFor('Post commercial note')
  await form.getByLabel('Invoice type *', { exact: true }).selectOption('purchase')
  await form.getByLabel('Posted invoice *', { exact: true }).selectOption(supplierInvoice)
  await form.getByLabel('Note type *', { exact: true }).selectOption('debit')
  await form.getByLabel('Note number *', { exact: true }).fill('NOTE-BROWSER-1')
  await form.getByLabel('Posting date *').fill('2026-01-01')
  await form.getByLabel('Reason *').fill('Supplier price concession')
  await form.getByLabel('Net adjustment *').fill('5')
  await form.getByLabel('Expense adjustment account *').selectOption(variance)
  await form.getByRole('checkbox').check()
  await form.getByRole('button', { name: 'Post commercial note' }).click()
  await expect(page.getByRole('row').filter({ hasText: 'NOTE-BROWSER-1' })).toContainText('-5.00')
  await page.goto('/roadmap')
  const phase = page.getByRole('listitem').filter({ has: page.getByRole('heading', { name: 'Purchasing, sales & POS', exact: true }) })
  await expect(phase).toContainText('Completed')
  const balances = await request.get(`/api/v1/inventory/balances?product_id=${product}`, { headers: auth })
  const balance = (await balances.json()).items[0]
  expect(balance.on_hand).toBe('4.000000')
  expect(balance.value).toBe('28.00')
})
