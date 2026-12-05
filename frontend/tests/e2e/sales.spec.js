import { expect, test } from '@playwright/test'

test('POS checkout shows stock, posts payment and opens a printable invoice', async ({ page, request }) => {
  test.setTimeout(90000)
  const credentials = { business: 'demo', email: 'admin@example.com', password: 'browser-test-password' }
  const login = await request.post('/api/v1/auth/login', { data: credentials, headers: { 'X-ERP-CSRF': '1' } })
  expect(login.ok(), await login.text()).toBe(true)
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  async function save(path, data, method = 'POST') {
    const response = await request.fetch('/api/v1' + path, {
      method, data, headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    })
    expect(response.ok(), await response.text()).toBe(true)
    return response.json()
  }
  const unit = await save('/units', { code: 'POS-EA', name: 'POS each' })
  const product = await save('/products', {
    sku: 'POS-ITEM', barcode: '120273765', name: 'POS test item', base_unit_id: unit.id, retail_price: '100',
  })
  const warehouse = await save('/warehouses', { code: 'POS-WH', name: 'POS warehouse' })
  async function account(code, kind) {
    return (await save('/accounts', { code, name: code, kind })).id
  }
  const inventory = await request.get('/api/v1/inventory/policy', { headers })
  if (!(await inventory.json()).asset_account_id) {
    await save('/inventory/policy', {
      asset_account_id: await account('POS-INV', 'asset'),
      opening_account_id: await account('POS-OPEN', 'equity'),
      adjustment_account_id: await account('POS-ADJ', 'expense'),
    }, 'PUT')
  }
  await save('/sales/policy', {
    receivable_account_id: await account('POS-AR', 'asset'),
    revenue_account_id: await account('POS-REV', 'income'),
    cost_account_id: await account('POS-COGS', 'expense'),
  }, 'PUT')
  const payment = await save('/payments/methods', { name: 'POS cash', account_id: await account('POS-CASH', 'asset') }, 'PUT')
  await save('/inventory/openings', {
    product_id: product.id, unit_id: unit.id, warehouse_id: warehouse.id, quantity: '1',
    unit_cost: '25', reference: 'POS-OPEN', accounting_date: '2026-01-01', reason: 'Browser test opening',
  })
  await page.goto('/pos')
  await page.getByLabel('Business code').fill(credentials.business)
  await page.getByLabel('Email', { exact: true }).fill(credentials.email)
  await page.getByLabel('Password', { exact: true }).fill(credentials.password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'POS checkout' })).toBeVisible({ timeout: 15000 })
  await page.getByLabel('Posting date *').fill('2026-01-01')
  await page.getByLabel('Warehouse *').selectOption(warehouse.id)
  await page.getByLabel('Search product options').fill('120273765')
  await page.getByLabel('Product *', { exact: true }).selectOption(product.id)
  await page.getByLabel('Unit *', { exact: true }).selectOption(unit.id)
  await page.getByLabel('Entered quantity *').fill('1')
  await expect(page.getByText(/base units available/)).toBeVisible()
  await page.getByLabel('Payment method', { exact: true }).selectOption(payment.id)
  await page.getByLabel('Amount received').fill('100')
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Post checkout' }).click()
  await expect(page.getByText('100.00', { exact: false }).first()).toBeVisible()
  await page.getByRole('link', { name: 'View or print invoice' }).click()
  await page.getByRole('button', { name: 'Prepare print preview' }).click()
  await expect(page.getByRole('link', { name: 'Open printable invoice' })).toBeVisible()
})
