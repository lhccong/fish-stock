import { expect, test } from '@playwright/test'

test.skip(!!process.env.XINGPAN_URL, '仅使用隔离测试库和模拟日历')

for (const width of [1440, 390]) {
  test('题材热点可选今天，未发布时不沿用昨日内容 ' + width, async ({ page }, info) => {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 })
    const today = '2025-06-23'
    let status = 'before_close'
    let syncCalls = 0
    const overviews: string[] = []
    page.on('request', (req) => {
      if (req.url().includes('/market/overview')) overviews.push(req.url())
    })
    await page.route('**/api/v1/calendar', async (route) => {
      const cal = await (await route.fetch()).json()
      await route.fulfill({
        json: { ...cal, today, today_status: status, as_of: today + 'T14:00:00+08:00' },
      })
    })
    await page.route('**/jobs/sync', async (route) => {
      syncCalls++
      expect(route.request().postDataJSON().end).toBe(today)
      await route.fulfill({ json: { id: 'delayed' } })
    })
    await page.route('**/jobs/delayed', (route) =>
      route.fulfill({ json: { status: 'failed', message: '除权记录不全，请稍后重试' } }),
    )
    await page.goto('/#themes')
    const header = page.locator('.date-button')
    await expect(page.locator('.lab-line small').first()).toHaveText('2025-06-20')
    await page.locator('.today-button').click()
    await expect(header).toContainText(today)
    await expect(page.locator('.pending-close')).toContainText('尚未收盘')
    await expect(page.locator('.lab-line')).toHaveCount(0)
    await expect(page.getByLabel('搜索股票')).toBeDisabled()
    await expect(page.locator('.primary-action')).toBeDisabled()
    await expect(page.getByLabel('下一交易日')).toBeDisabled()
    await page.getByLabel('上一交易日').click()
    await expect(header).toContainText('2025-06-20')
    await expect(page.getByLabel('下一交易日')).toBeEnabled()
    status = 'pending'
    await header.click()
    await expect(page.locator('.calendar-foot')).toContainText('待更新')
    const cells = page.locator('[data-slot=calendar-cell-trigger]')
    await expect(cells.filter({ hasText: /^22$/ })).toHaveAttribute('data-disabled', '')
    await cells.filter({ hasText: /^23$/ }).click()
    await expect(page.locator('.pending-close')).toContainText('尚未发布')
    await expect(page.locator('.calendar-foot')).toBeHidden()
    await page.screenshot({ path: info.outputPath('pending.png') })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await page.getByRole('button', { name: '更新今天的数据' }).click()
    await expect(page.getByRole('alert')).toContainText('除权记录不全')
    expect(syncCalls).toBe(1)
    expect(overviews.every((url) => !url.includes(today))).toBe(true)
    await page.getByRole('button', { name: /查看 2025-06-20 收盘结果/ }).click()
    await expect(page.locator('.lab-line small').first()).toHaveText('2025-06-20')
    await page.getByLabel('下一交易日').click()
    await expect(header).toContainText(today)
  })
}

test('点击今天才核验未知日期，确认休市后仍可浏览收盘结果', async ({ page }) => {
  let verified = false
  await page.route('**/api/v1/calendar', async (route) => {
    const cal = await (await route.fetch()).json()
    await route.fulfill({
      json: { ...cal, today: '2025-06-23', today_status: verified ? 'holiday' : 'unknown' },
    })
  })
  await page.route('**/calendar/today', (route) => route.fulfill({ json: { id: 'verify' } }))
  await page.route('**/market/live/verify', (route) => {
    verified = true
    return route.fulfill({ json: { status: 'holiday' } })
  })
  await page.goto('/')
  await expect(page.locator('.identity').first()).toBeVisible()
  expect(verified).toBe(false)
  await page.locator('.today-button').click()
  await expect(page.locator('.today-button')).toHaveText('休市')
  await expect(page.locator('.today-button')).toBeDisabled()
  await expect(page.getByLabel('下一交易日')).toBeDisabled()
  await expect(page.locator('.date-button')).toContainText('2025-06-20')
  await expect(page.locator('.identity').first()).toBeVisible()
})

test('从历史日一键回到今天的已发布题材页', async ({ page }) => {
  await page.route('**/api/v1/calendar', async (route) => {
    const cal = await (await route.fetch()).json()
    await route.fulfill({ json: { ...cal, today: cal.dates.at(-1), today_status: 'published' } })
  })
  await page.goto('/#themes')
  await page.getByLabel('上一交易日').click()
  await expect(page.locator('.lab-line small').first()).toHaveText('2025-06-19')
  await page.locator('.today-button').click()
  await expect(page.locator('.lab-line small').first()).toHaveText('2025-06-20')
  await expect(page.getByLabel('下一交易日')).toBeDisabled()
  await expect(page.locator('.pending-close')).toHaveCount(0)
})

test('今天发布后自动显示新结果，等待期间切换历史日则保留用户选择', async ({ page }) => {
  const base = '/api/v1/'
  const cal = await (await page.request.get(base + 'calendar')).json()
  const latest = await (await page.request.get(base + 'market/overview')).json()
  const previous = cal.dates.at(-2)
  let ready = false
  let syncCalls = 0
  await page.route('**/api/v1/calendar', (route) =>
    route.fulfill({
      json: {
        ...cal,
        today: latest.date,
        today_status: ready ? 'published' : 'pending',
        dates: ready ? cal.dates : cal.dates.slice(0, -1),
      },
    }),
  )
  await page.route('**/market/overview', async (route) => {
    const response = await route.fetch({ url: route.request().url() + '?date=' + previous })
    await route.fulfill({ response })
  })
  await page.route('**/jobs/sync', async (route) => {
    syncCalls++
    await route.fulfill({ json: { id: 'publish' } })
  })
  let finish: () => void
  let gate: Promise<void>
  await page.route('**/jobs/publish', async (route) => {
    await gate
    ready = true
    await route.fulfill({ json: { status: 'success', message: latest.run_id } })
  })
  for (const switchBack of [true, false]) {
    ready = false
    gate = new Promise<void>((resolve) => {
      finish = resolve
    })
    await page.goto('/#themes')
    await page.locator('.today-button').click()
    await page.getByRole('button', { name: '更新今天的数据' }).click()
    await expect(page.locator('.primary-action')).toBeDisabled()
    if (switchBack) {
      await page.getByLabel('上一交易日').click()
      await expect(page.locator('.date-button')).toContainText(previous)
    }
    finish!()
    await expect(page.locator('.toast')).toContainText('收盘结果已更新')
    const expected = switchBack ? previous : latest.date
    await expect(page.locator('.date-button')).toContainText(expected)
    await expect(page.locator('.lab-line small').first()).toHaveText(expected)
  }
  expect(syncCalls).toBe(2)
})
