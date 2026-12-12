import { expect, test } from '@playwright/test'

test('a planned work order shows BOM requirements and unrecorded output', async ({ page, request }) => {
  const credentials = { business: 'demo', email: 'admin@example.com', password: 'browser-test-password' }
  const login = await request.post('/api/v1/auth/login', { data: credentials, headers: { 'X-ERP-CSRF': '1' } })
  expect(login.ok()).toBe(true)
  const { access_token } = await login.json()

  async function post(path, data) {
    const response = await request.post('/api/v1' + path, { data, headers: {
      Authorization: `Bearer ${access_token}`, 'Idempotency-Key': crypto.randomUUID(),
    } })
    expect(response.ok(), await response.text()).toBe(true)
    return response.json()
  }

  const unit = await post('/units', { code: 'MFG-EA', name: 'Production each' })
  const warehouse = await post('/warehouses', { code: 'MFG-WH', name: 'Production floor' })
  const raw = await post('/products', { sku: 'MFG-RAW', name: 'Production material', base_unit_id: unit.id, kind: 'raw_material' })
  const finished = await post('/products', { sku: 'MFG-FG', name: 'Production item', base_unit_id: unit.id, kind: 'finished_good' })
  const bom = await post('/manufacturing/boms', { code: 'BROWSER-BOM', name: 'Production recipe', product_id: finished.id })
  const version = await post(`/manufacturing/boms/${bom.id}/versions`, {
    yield_quantity: '1', lines: [{ product_id: raw.id, unit_id: unit.id, quantity: '2' }],
  })
  await post(`/manufacturing/bom-versions/${version.id}/approve`, null)
  const order = await post('/manufacturing/orders', {
    reference: 'BROWSER-PRODUCTION', bom_version_id: version.id, warehouse_id: warehouse.id,
    planned_date: '2026-01-02', quantity: '4',
  })

  await page.goto('/login')
  await page.getByLabel('Business code').fill(credentials.business)
  await page.getByLabel('Email', { exact: true }).fill(credentials.email)
  await page.getByLabel('Password', { exact: true }).fill(credentials.password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Welcome, First administrator' })).toBeVisible({ timeout: 15000 })
  await page.goto(`/work-orders/${order.id}`)
  const output = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Output batches' }) })
  await expect(output.getByText('No output recorded.')).toBeVisible()
  await expect(output.getByText(/^4(?:\.0+)? base units$/)).toHaveCount(2)
  const materials = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Materials and reservations' }) })
  await expect(materials.getByRole('link', { name: 'Production material' })).toBeVisible()
  await expect(materials.getByText(/Remaining Planned Quantity/i)).toBeVisible()
  await expect(materials.getByText(/^8(?:\.0+)?$/)).toHaveCount(2)
})
