import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

test('home page meets the accessibility policy', async ({ page }) => {
  // Set baseURL and webServer in playwright.config.ts for the built app.
  const response = await page.goto('/')
  expect(response?.ok()).toBe(true)
  await expect(page.getByRole('main')).toBeVisible()
  const { violations } = await new AxeBuilder({ page }).analyze()
  expect(violations).toEqual([])
})
