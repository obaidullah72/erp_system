import { test, expect } from '@playwright/test'

async function fillLogin(page, password = 'browser-test-password') {
  await page.goto('/login')
  await page.getByLabel('Business code').fill('demo')
  await page.getByLabel('Email', { exact: true }).fill('admin@example.com')
  await page.getByLabel('Password', { exact: true }).fill(password)
}

test('canvas loader remains visible during sign-in, then reaches workspace and restores session', async ({ page }, testInfo) => {
  await page.emulateMedia({ colorScheme: 'light' })
  await fillLogin(page)
  let releaseLogin
  const gate = new Promise((resolve) => { releaseLogin = resolve })
  await page.route('**/api/v1/auth/login', async (route) => { await gate; await route.continue() })
  const startedAt = Date.now()
  try {
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    const loader = page.getByRole('status').filter({ hasText: 'Signing you in' })
    await expect(loader).toBeVisible()
    await expect(loader.locator('canvas')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeHidden()
    await page.screenshot({ path: testInfo.outputPath('signin-loader-desktop.png') })
    await page.setViewportSize({ width: 390, height: 844 })
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await expect(loader).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy()
    await page.screenshot({ path: testInfo.outputPath('signin-loader-mobile.png') })
  } finally {
    releaseLogin()
  }
  const progress = page.getByRole('list', { name: 'Sign-in progress' })
  await expect(progress.locator('.is-complete')).toHaveCount(1)
  await expect(progress.locator('[aria-current="step"]')).toContainText('Loading workspace')
  await expect(progress.locator('[aria-current="step"]')).toContainText('Ready to work')
  await expect(progress.locator('.is-complete')).toHaveCount(3)
  await expect(page.getByRole('status')).toHaveAttribute('aria-busy', 'false')
  await page.screenshot({ path: testInfo.outputPath('signin-all-steps-complete.png') })
  await expect(page.getByRole('heading', { name: 'Welcome, First administrator' })).toBeVisible({ timeout: 15000 })
  expect(Date.now() - startedAt).toBeGreaterThanOrEqual(5000)
  await expect(page).toHaveURL(/\/$/)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Welcome, First administrator' })).toBeVisible()
  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible()
})

test('full-screen loading design matches reference size and scales to mobile', async ({ page }, testInfo) => {
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.setViewportSize({ width: 1672, height: 941 })
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' })
  await page.goto('/tests/visual/workspace-loader.html')
  await expect(page.getByRole('heading', { name: 'Preparing your workspace…' })).toBeVisible()
  await expect(page.locator('[aria-current="step"]')).toContainText('Loading workspace')
  await expect(page.locator('.workspace-loading-footer')).toBeInViewport({ ratio: 1 })
  await page.screenshot({ path: testInfo.outputPath('workspace-loading-reference.png') })
  for (const [theme, width, height] of [['dark', 1672, 941], ['light', 390, 844], ['dark', 320, 740]]) {
    await page.setViewportSize({ width, height })
    await page.emulateMedia({ colorScheme: theme })
    await page.reload()
    await expect(page.getByRole('heading', { name: 'Preparing your workspace…' })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy()
    await page.screenshot({ path: testInfo.outputPath(`workspace-loading-${theme}-${width}.png`), fullPage: true })
  }
  expect(errors).toEqual([])
})

test('site icons and manifest load with the application', async ({ page, request }) => {
  await page.goto('/login')
  await expect(page).toHaveTitle('TradeCore ERP')
  const manifest = await (await request.get('/site.webmanifest')).json()
  expect(manifest.name).toBe('TradeCore ERP')
  for (const path of ['/favicon.svg', '/favicon-32.png', '/apple-touch-icon.png', ...manifest.icons.map((icon) => icon.src)]) {
    const response = await request.get(path)
    expect(response.ok()).toBeTruthy()
    expect(response.headers()['content-type']).toMatch(/image\//)
  }
  await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveAttribute('href', '/apple-touch-icon.png')
})

test('login form is readable in both themes and fits small screens', async ({ page }, testInfo) => {
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' })
  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  await expect(page.locator('.auth-footer')).toBeInViewport({ ratio: 1 })
  await page.screenshot({ path: testInfo.outputPath('login-desktop-light.png') })
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.screenshot({ path: testInfo.outputPath('login-desktop-dark.png') })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.screenshot({ path: testInfo.outputPath('login-mobile-dark.png') })
  await page.getByRole('button', { name: 'Switch to light theme' }).click()
  await page.screenshot({ path: testInfo.outputPath('login-mobile-light.png') })
  await page.setViewportSize({ width: 320, height: 740 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy()
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeInViewport()
  await page.getByLabel('Password', { exact: true }).fill('test-visibility')
  await page.getByRole('button', { name: 'Show password' }).click()
  await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'text')
  await page.getByRole('button', { name: 'Hide password' }).click()
  await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'password')
})

test('failed sign-in removes loader and keeps form values available for retry', async ({ page }) => {
  await fillLogin(page, 'wrong-password')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Invalid credentials')
  await expect(page.getByLabel('Business code')).toHaveValue('demo')
  await expect(page.getByLabel('Email', { exact: true })).toHaveValue('admin@example.com')
  await expect(page.locator('.radial-pulse-loader')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeEnabled()
})
