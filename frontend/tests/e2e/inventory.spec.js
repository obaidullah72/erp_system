import { expect, test } from '@playwright/test'

test('opening stock posts through the workspace and balance and journal are visible', async ({ page, request }) => {
  test.setTimeout(90000)
  const credentials = { business: 'demo', email: 'admin@example.com', password: 'browser-test-password' }
  const login = await request.post('/api/v1/auth/login', { data: credentials, headers: { 'X-ERP-CSRF': '1' } })
  expect(login.ok()).toBe(true)
  const token = (await login.json()).access_token

  async function create(path, data) {
    const response = await request.post('/api/v1' + path, { data, headers: {
      Authorization: `Bearer ${token}`, 'Idempotency-Key': crypto.randomUUID(),
    } })
    expect(response.status(), await response.text()).toBe(201)
    return (await response.json()).id
  }

  const unit = await create('/units', { code: 'INV-EA', name: 'Inventory each' })
  const product = await create('/products', { sku: 'INV-OPEN', name: 'Inventory opening item', base_unit_id: unit })
  const warehouse = await create('/warehouses', { code: 'INV-WH', name: 'Inventory main' })
  const asset = await create('/accounts', { code: 'INV-ASSET', name: 'Inventory asset', kind: 'asset' })
  const equity = await create('/accounts', { code: 'INV-OPENING', name: 'Opening equity', kind: 'equity' })
  const expense = await create('/accounts', { code: 'INV-EXPENSE', name: 'Stock adjustment', kind: 'expense' })
  const policy = await request.put('/api/v1/inventory/policy', {
    data: { asset_account_id: asset, opening_account_id: equity, adjustment_account_id: expense },
    headers: { Authorization: `Bearer ${token}` },
  })
  expect(policy.ok(), await policy.text()).toBe(true)

  await page.goto('/login')
  await page.getByLabel('Business code').fill(credentials.business)
  await page.getByLabel('Email', { exact: true }).fill(credentials.email)
  await page.getByLabel('Password', { exact: true }).fill(credentials.password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Welcome, First administrator' })).toBeVisible({ timeout: 15000 })
  await page.goto('/opening-stock')
  await page.getByRole('button', { name: 'Post opening stock', exact: true }).click()
  const form = page.locator('form').filter({ has: page.getByRole('heading', { name: 'Post opening stock' }) })
  await form.getByLabel('Reference *', { exact: true }).fill('Browser opening')
  await form.getByLabel('Reason *', { exact: true }).fill('Opening balance verification')
  await form.getByLabel('Posting date *', { exact: true }).fill('2026-01-01')
  await form.getByLabel('Warehouse *', { exact: true }).selectOption(warehouse)
  await form.getByLabel('Product *', { exact: true }).selectOption(product)
  await form.getByLabel('Unit *', { exact: true }).selectOption(unit)
  await form.getByLabel('Quantity *', { exact: true }).fill('100')
  await form.getByLabel('Cost per base unit *', { exact: true }).fill('3.50')
  await form.getByRole('checkbox').check()
  await form.getByRole('button', { name: 'Post opening stock', exact: true }).click()
  await expect(page.getByText(/Saved\. Journal reference/)).toBeVisible()
  await expect(page.getByRole('cell', { name: 'Browser opening', exact: true })).toBeVisible()
  await page.goto(`/stock?product_id=${product}`)
  const row = page.getByRole('row').filter({ hasText: 'Inventory opening item' })
  await expect(row.getByRole('cell', { name: '100.000000', exact: true })).toHaveCount(2)
  await expect(row.getByRole('cell', { name: '350.00', exact: true })).toBeVisible()
})
