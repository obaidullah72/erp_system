import { expect, test } from '@playwright/test'

test('manual journal validation, opening balances and trial balance are connected', async ({ page, request }) => {
  test.setTimeout(90000)
  const credentials = { business: 'demo', email: 'admin@example.com', password: 'browser-test-password' }
  const login = await request.post('/api/v1/auth/login', { data: credentials, headers: { 'X-ERP-CSRF': '1' } })
  expect(login.ok(), await login.text()).toBe(true)
  const token = (await login.json()).access_token
  async function createAccount(code, kind) {
    const response = await request.post('/api/v1/accounting/accounts', {
      data: { code, name: code, kind },
      headers: { Authorization: `Bearer ${token}`, 'Idempotency-Key': code },
    })
    expect(response.ok(), await response.text()).toBe(true)
    return (await response.json()).id
  }
  const cash = await createAccount('A-CASH', 'asset')
  const capital = await createAccount('A-CAPITAL', 'equity')
  await page.goto('/journals')
  await page.getByLabel('Business code').fill(credentials.business)
  await page.getByLabel('Email', { exact: true }).fill(credentials.email)
  await page.getByLabel('Password', { exact: true }).fill(credentials.password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByRole('button', { name: 'Save journal draft' }).click({ timeout: 15000 })
  const form = page.locator('form')
  await form.getByLabel('Reference *').fill('Browser opening')
  await form.getByLabel('Description *').fill('Opening cash and capital')
  await form.getByLabel('Accounting date *').fill('2026-01-01')
  await form.getByLabel('Journal type *').selectOption('opening')
  await form.getByLabel('Posting account *', { exact: true }).nth(0).selectOption(cash)
  await form.getByLabel('Posting account *', { exact: true }).nth(1).selectOption(capital)
  await form.getByLabel('Debit', { exact: true }).nth(0).fill('100')
  await form.getByLabel('Credit', { exact: true }).nth(1).fill('90')
  await form.getByRole('button', { name: 'Save journal draft' }).click()
  await expect(form.getByRole('alert')).toHaveText('Journal debits and credits must balance.')
  await form.getByLabel('Credit', { exact: true }).nth(1).fill('100')
  await form.getByRole('button', { name: 'Save journal draft' }).click()
  await page.getByRole('row').filter({ hasText: 'Browser opening' }).getByRole('link', { name: 'View' }).click()
  await page.getByRole('button', { name: 'Post journal' }).click()
  await page.getByRole('checkbox').check()
  await page.locator('form').getByRole('button', { name: 'Post journal' }).click()
  await expect(page.getByRole('status')).toContainText('Browser opening saved.')
  await page.goto('/trial-balance')
  await expect(page.getByRole('heading', { name: 'Statement totals' })).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: 'A-CASH' })).toContainText('100.000000')
  await expect(page.getByRole('row').filter({ hasText: 'A-CAPITAL' })).toContainText('100.000000')
  await page.goto('/roadmap')
  const accounting = page.getByRole('listitem').filter({ has: page.getByRole('heading', { name: 'Accounting', exact: true }) })
  await expect(accounting).toContainText('aged receivables and payables')
  await expect(accounting).toContainText('Completed')
})


test('an approved operator can save a disabled reminder rule without an email transport', async ({ page, request }) => {
  test.setTimeout(90000)
  const credentials = { business: 'demo', email: 'admin@example.com', password: 'browser-test-password' }
  const login = await request.post('/api/v1/auth/login', { data: credentials, headers: { 'X-ERP-CSRF': '1' } })
  expect(login.ok(), await login.text()).toBe(true)
  const token = (await login.json()).access_token
  const customer = await request.post('/api/v1/customers', {
    data: { code: 'REMINDER-BROWSER', name: 'Reminder browser customer' },
    headers: { Authorization: `Bearer ${token}` },
  })
  expect(customer.ok(), await customer.text()).toBe(true)
  await page.goto('/payment-reminders')
  await page.getByLabel('Business code').fill(credentials.business)
  await page.getByLabel('Email', { exact: true }).fill(credentials.email)
  await page.getByLabel('Password', { exact: true }).fill(credentials.password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByText('Email delivery is disabled on this server.')).toBeVisible({ timeout: 15000 })
  await page.getByLabel('Customer *', { exact: true }).selectOption((await customer.json()).id)
  await page.getByLabel('Approved recipient email *').fill('billing@example.com')
  await page.getByRole('button', { name: 'Save reminder rule' }).click()
  await expect(page.getByRole('row').filter({ hasText: 'billing@example.com' })).toContainText('Disabled')
  await expect(page.getByRole('status')).toContainText('Reminder rule saved.')
})
