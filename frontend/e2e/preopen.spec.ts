import { expect, test } from '@playwright/test'

test.skip(!!process.env.XINGPAN_URL, '仅在隔离环境验证盘前采集')
test('买盘限流后仍在 09:25 自动确认一次竞价，开盘后停止', async ({ page }) => {
  const day = '2025-06-23'
  const before = day + 'T09:24:53+08:00'
  const after = day + 'T09:25:15+08:00'
  await page.clock.install({ time: new Date(before) })
  let run = ''
  let submissions = 0
  await page.route('**/api/v1/calendar', async (route) => {
    const cal = await (await route.fetch()).json()
    await route.fulfill({ json: { ...cal, today: day, today_status: 'before_close', as_of: before } })
  })
  await page.route('**/market/preopen?*', async (route) => {
    run = new URL(route.request().url()).searchParams.get('run_id')!
    await route.fulfill({
      json: {
        trade_date: day,
        previous_date: '2025-06-20',
        run_id: run,
        status: 'ready',
        as_of: submissions > 1 ? after : before,
        auction_at: submissions > 1 ? after : null,
        ranks: {
          total: 10,
          valid: 10,
          source: '模拟',
          as_of: before,
          boards: [
            { id: '1', name: '示例概念', change: 0.03, change_rank: 1, flow: 1e8, flow_rank: 2, both: true },
          ],
        },
        groups: [{ id: '1', items: [], observed: 0, total: 1, priced: 0 }],
        warnings: [],
      },
    })
  })
  await page.route('**/market/preopen', async (route) => {
    expect(route.request().postDataJSON()).toEqual({ run_id: run, kind: 'auction' })
    submissions++
    await route.fulfill({ json: { id: 'mock' + submissions } })
  })
  await page.route('**/market/live/mock*', (route) =>
    route.fulfill({
      json: {
        source: submissions === 1 ? '自在量化' : '腾讯证券',
        status: submissions === 1 ? 'limited' : 'success',
        run_id: run,
        trade_date: day,
      },
    }),
  )
  await page.goto('/#preopen')
  const automatic = page.getByRole('button', { name: '自动采集' })
  await expect(automatic).toHaveAttribute('aria-pressed', 'false')
  expect(submissions).toBe(0)
  await automatic.click()
  await expect(page.getByRole('alert')).toContainText('限流')
  await page.clock.fastForward(20000)
  await expect(page.locator('.morning-time')).toContainText('09:25:15')
  await expect(automatic).toHaveAttribute('aria-pressed', 'false')
  await page.clock.fastForward(300000)
  await expect(automatic).toHaveCount(0)
  expect(submissions).toBe(2)
})

for (const width of [1440, 390]) {
  test('盘前主线、人工复核和选股结果 ' + width, async ({ page }, info) => {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 })
    const day = '2025-06-23'
    const quote = {
      preclose: 10,
      price: 10.2,
      volume: 5000000,
      amount: 51000000,
      imbalance: 0.61,
      ratio: null,
      time: day + 'T09:25:00+08:00',
    }
    const one = {
      code: '600000.SH',
      name: '示例科技',
      close: 10,
      volume: 1e8,
      turn: 0.03,
      height: 2,
      hits: 2,
      history: true,
      ma5: 9.8,
      ma10: 9.6,
      ma20: 9.4,
      prior20: 9.3,
      decline: false,
      high_close: true,
      quote,
      order: { rank: 1, buy: 1e6, samples: 3, stable: true },
    }
    const as_of = day + 'T09:26:20+08:00'
    const ranks = {
      total: 30,
      valid: 30,
      source: '模拟概念',
      as_of,
      boards: [
        { name: '示例概念', id: '1', change: 0.031, change_rank: 3, flow: 2e8, flow_rank: 5, both: true },
      ],
    }
    const items = [
      one,
      { ...one, name: '示例二', code: '000001.SZ', height: 1, turn: 0.16 },
      { ...one, name: '示例三', height: 1, code: '600002.SH', turn: 0.01 },
    ]
    let calls = 0
    await page.route('**/api/v1/calendar', async (route) => {
      const cal = await (await route.fetch()).json()
      await route.fulfill({ json: { ...cal, today: day, today_status: 'before_close', as_of } })
    })
    await page.route('**/market/preopen?*', (route) =>
      route.fulfill({
        json: {
          status: 'ready',
          trade_date: day,
          previous_date: '2025-06-20',
          run_id: new URL(route.request().url()).searchParams.get('run_id'),
          ranks,
          groups: [{ id: '1', height: 2, first: 2, ladder: true, observed: 3, total: 3, priced: 3, items }],
          as_of,
          auction_at: as_of,
          warnings: [],
        },
      }),
    )
    await page.route('**/market/preopen', async (route) => {
      calls++
      await route.fulfill({ status: 503, json: { detail: '竞价不可用' } })
    })
    await page.goto('/')
    await page.locator('.today-button').click()
    await expect(page.locator('.pending-close')).toBeVisible()
    await page.getByTitle('盘前选股', { exact: true }).click()
    const tab = (name: string) => page.getByRole('tab', { name, exact: true })
    await expect(tab('预筛 1')).toBeVisible()
    expect(calls).toBe(0)
    await page.getByLabel('隔夜催化').selectOption('行业利好')
    const check = page.getByRole('button', { name: '核对 示例科技' })
    await expect(check).toContainText('待核对')
    await check.focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('.morning-drawer')).toBeVisible()
    await page.getByLabel('09:25 量比').fill('3.1')
    await page.getByLabel(/近 3 日主力逐日/).selectOption('yes')
    await page.getByLabel(/竞价有大单/).selectOption('yes')
    await expect(page.locator('.morning-drawer')).toContainText('示例科技 · 已通过')
    await page.screenshot({ path: info.outputPath('核对.png') })
    await page.keyboard.press('Escape')
    await page.reload()
    await tab('已通过 1').click()
    await expect(check).toContainText('已通过')
    await page.getByRole('button', { name: '更新竞价' }).click()
    await expect(page.getByRole('alert')).toContainText('保留原快照')
    expect(calls).toBe(1)
    await expect(check).toContainText('已通过')
    await page.screenshot({ path: info.outputPath('盘前.png') })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await page.getByTitle('查看行情 示例科技').click()
    await expect(page.locator('.stock-detail')).toBeVisible()
    await page.keyboard.press('Escape')
    await page.getByLabel('隔夜催化').selectOption('无催化')
    await expect(tab('已通过 0')).toBeVisible()
  })
}
