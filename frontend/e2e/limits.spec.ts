import { expect, test } from '@playwright/test'

const live = !!process.env.XINGPAN_URL
for (const width of [1440, 390]) {
  test('涨跌停榜天梯、列表和日期 ' + width, async ({ page }, info) => {
    test.setTimeout(45000)
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 })
    const shot = async (name: string) => {
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      await page.screenshot({
        animations: 'disabled',
        path: live ? '../data/previews/' + name + '-' + width + '.png' : info.outputPath(name + '.png'),
      })
    }
    const tab = (name: string) => page.getByRole('tab', { name, exact: true })
    const cards = page.locator('.limit-card')
    const watch = page.locator('.limit-watch').first()
    await page.goto('/')
    await page.getByTitle('涨跌停榜', { exact: true }).click()
    await expect(page).toHaveURL(/#limits$/)
    await expect(cards.first()).toBeVisible({ timeout: 15000 })
    await expect(cards.first().locator('.rise')).toContainText(/\+\d+\.\d{2}%/)
    const count = await cards.count()
    await expect(page.locator('.limit-status b')).toHaveText(String(count))
    await shot('limits')
    if (!live) {
      await expect(cards.first()).toContainText('3天3板')
      await expect(cards.nth(1)).toContainText('3天2板')
      await expect(cards.first()).toContainText('— 首封')
      await watch.click()
      await expect(watch).toHaveAttribute('aria-pressed', 'true')
      await expect(page.locator('.stock-detail')).toHaveCount(0)
      await page.reload()
      await expect(watch).toHaveAttribute('aria-pressed', 'true')
      await watch.click()
      await expect(watch).toHaveAttribute('aria-pressed', 'false')
    }
    await page.getByRole('button', { name: '查看榜单口径' }).click()
    await expect(page.locator('.limit-help')).toContainText('统计口径')
    await page.keyboard.press('Escape')
    await page.locator('.limit-open').first().focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('.candles canvas').first()).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.locator('.stock-detail')).toHaveCount(0)
    await tab('列表').click()
    await expect(page.locator('.limit-list tbody tr')).toHaveCount(count)
    await shot('limits-list')
    await tab('跌停').click()
    await expect(page.locator('.limit-list tbody .fall').nth(1)).toContainText(/-\d+\.\d{2}%/)
    await tab('天梯').click()
    await expect(cards.first().locator('.fall')).toBeVisible()
    await shot('limits-down')
    for (const kind of ['炸板', '冲刺']) {
      await tab(kind).click()
      if (live && !(await cards.count())) {
        await expect(page.locator('.limits .empty')).toContainText('没有符合' + kind + '条件')
      } else await expect(cards.first()).toContainText('距')
    }
    await tab('涨停').click()
    const date = await page.locator('.date-button').textContent()
    await page.getByLabel('上一交易日').click()
    await expect(page.locator('.date-button')).not.toHaveText(date!)
    await expect(cards.first()).toBeVisible({ timeout: 15000 })
    if (!live) await expect(cards.first()).toContainText('2天2板')
    await page.getByLabel('下一交易日').click()
    await expect(page.locator('.date-button')).toHaveText(date!)
    await expect(cards).toHaveCount(count, { timeout: 15000 })
    expect(errors).toEqual([])
  })
}

test('榜单加载失败、重试与有效空结果', async ({ page }) => {
  test.skip(live, '仅在隔离库模拟响应')
  await page.route(
    '**/api/v1/market/limits?*',
    async (route) => {
      await route.fulfill({ status: 422, json: { detail: '收盘窗口不全' } })
    },
    { times: 1 },
  )
  await page.goto('/#limits')
  await expect(page.getByRole('alert')).toContainText('收盘窗口不全')
  await page.route(
    '**/api/v1/market/limits?*',
    async (route) => {
      const response = await route.fetch()
      const json = await response.json()
      json.boards.up = []
      await route.fulfill({ response, json })
    },
    { times: 1 },
  )
  await page.getByText('重试', { exact: true }).click()
  await expect(page.locator('.limits .empty')).toContainText('没有符合涨停条件的股票')
  await expect(page.locator('.limit-status b')).toHaveText('0')
})

test('切换收盘日丢弃过期榜单，保留榜种与视图', async ({ page }) => {
  test.skip(live, '仅在隔离库延迟响应')
  await page.goto('/#limits')
  await expect(page.locator('.limit-card').first()).toBeVisible()
  await page.getByRole('tab', { name: '跌停' }).click()
  await page.getByRole('tab', { name: '列表' }).click()
  const first = page.locator('.limit-list tbody tr').first()
  await expect(first).toContainText('3天3板')
  let release!: () => void
  const hold = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(
    '**/api/v1/market/limits?*',
    async (route) => {
      const response = await route.fetch()
      await hold
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  const pending = page.waitForRequest('**/api/v1/market/limits?*')
  await page.getByLabel('上一交易日').click()
  const old = await pending
  await expect(page.locator('.limits [role=status]')).toBeVisible()
  const cancelled = page.waitForEvent('requestfailed', (r) => r === old)
  await page.getByLabel('下一交易日').click()
  await expect(first).toContainText('3天3板')
  release()
  await cancelled
  await expect(first).toContainText('3天3板')
  await expect(first.locator('.fall').first()).toBeVisible()
})

for (const width of [1440, 390]) {
  test('实时榜单更新成员、切换板块与收盘回退 ' + width, async ({ page }) => {
    test.skip(live, '只在隔离库模拟盘中报价')
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 })
    const calls: { kind: string; run_id: string }[] = []
    let status = 'open'
    await page.route('**/api/v1/market/limits/live', async (route) => {
      calls.push(route.request().postDataJSON())
      await route.fulfill({ status: 202, json: { id: String(calls.length) } })
    })
    await page.route('**/api/v1/market/live/*', async (route) => {
      const id = Number(route.request().url().split('/').at(-1))
      const { kind, run_id } = calls[id - 1]!
      const down = kind === 'down'
      const item = {
        code: id === 1 ? '600000.SH' : '000001.SZ',
        name: id === 1 ? '示例科技' : '星辰电子',
        pct: down ? -0.1 : 0.1,
        close: down ? 9 : 11,
        amount: 1.56e8,
        industry: '软件',
        first: down ? null : '092507',
        span: down ? 2 : 6,
        count: down ? 2 : 5,
        streak: 2,
        opened: 0,
      }
      await route.fulfill({
        json: {
          run_id,
          kind,
          status,
          items: status === 'open' ? [item] : [],
          as_of: '2025-06-23T10:00:05+08:00',
          trade_date: '2025-06-23',
          previous_date: '2025-06-20',
          coverage: { valid: 1, expected: 2 },
          source: '东方财富',
          warnings: [],
          retry_after: id === 1 ? 1 : 60,
        },
      })
    })
    await page.goto('/#limits')
    const toggle = page.getByRole('button', { name: '实时榜单' })
    const card = page.locator('.limit-card').first()
    await expect(card).toContainText('3天3板')
    expect(calls).toHaveLength(0)
    await toggle.click()
    await expect(card).toContainText('示例科技')
    await expect(card).toContainText('09:25:07 首封')
    await expect(page.locator('.pool-line')).toContainText('2025-06-23 交易中')
    await expect(card).toContainText('星辰电子')
    await expect(card).toContainText('6天5板')
    expect(calls.map((c) => c.kind)).toEqual(['up', 'up'])
    await page.getByRole('tab', { name: '列表' }).click()
    await expect(page.locator('.limit-list th').nth(1)).toHaveText('最新价')
    await page.getByRole('tab', { name: '跌停' }).click()
    await expect(page.locator('.limit-list tbody tr')).toHaveCount(1)
    await expect(page.locator('.limit-list tbody tr')).toContainText('-10.00%')
    expect(calls.at(-1)?.kind).toBe('down')
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await page.getByLabel('上一交易日').click()
    await expect(page.locator('.pool-line')).toContainText('历史日期')
    await expect(page.locator('.limit-list th').nth(1)).toHaveText('收盘价')
    expect(calls).toHaveLength(3)
    status = 'limited'
    await page.getByText('回到最新').click()
    await expect(page.locator('.pool-line')).toContainText('访问受限')
    await expect(page.locator('.pool-line')).toContainText('2025-06-20 收盘榜')
    status = 'lunch'
    await page.reload()
    await expect(toggle).toHaveAttribute('aria-pressed', 'true')
    await expect(page.locator('.pool-line')).toContainText('午间休市')
    await toggle.click()
    await expect(page.locator('.pool-line')).toHaveCount(0)
    await expect(card).toContainText('3天3板')
  })
}
