import { test, expect, type Page } from '@playwright/test'

const date = '2025-06-23'
const at = date + 'T14:36:00+08:00'
const row = {
  code: '600000.SH',
  name: '示例科技',
  close: 10.4,
  pct: 0.04,
  time: at,
  volume_ratio: 1.25,
  market_cap: 120e8,
  turn: 0.08,
  volumes: [100000, 152000, 201000],
  ma: [10.02, 9.8, 9.64],
  previous_ma: [9.9, 9.76, 9.6],
  last_closes: [10.37, 10.4],
  stock_pct: 0.04,
  index_pct: -0.002,
  minute: '14:35',
  wins: 4,
}
async function fixture(page: Page, time = at) {
  let run = ''
  let calls = 0
  let state = 'open'
  await page.route('**/api/v1/calendar', async (route) => {
    const cal = await (await route.fetch()).json()
    await route.fulfill({ json: { ...cal, today: date, today_status: 'before_close', as_of: time } })
  })
  await page.route('**/market/tail', async (route) => {
    const args = route.request().postDataJSON()
    run = args.run_id
    ++calls
    await route.fulfill({ json: { id: args.cursor || 'first' } })
  })
  await page.route('**/market/live/*', async (route) => {
    await route.fulfill({
      json: {
        run_id: run,
        trade_date: date,
        previous_date: '2025-06-20',
        started_at: at,
        as_of: at,
        status: state,
        warnings: state === 'error' ? ['行情不可用'] : [],
        retry_after: 0.3,
        cursor: route.request().url().endsWith('/first') ? 'second' : null,
        coverage: { expected: 42, valid: 42 },
        processed: 42,
        pending: 1,
        sample: 448,
        missing_count: 0,
        items: [row],
        excluded: { 涨幅: 41 },
      },
    })
  })
  await page.goto('/#tail')
  return {
    calls: () => calls,
    fail: () => {
      state = 'error'
    },
  }
}

for (const width of [1440, 390]) {
  test('尾盘确认依据、次日跟踪和日期切换 ' + width, async ({ page }, info) => {
    test.skip(!!process.env.XINGPAN_URL, '使用隔离库')
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 })
    const job = await fixture(page)
    const start = page.getByRole('button', { name: '开始筛选' })
    await expect(start).toBeEnabled()
    expect(job.calls()).toBe(0)
    await start.focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('.tail-stock')).toContainText('示例科技')
    expect(job.calls()).toBe(2)
    await page.getByLabel('查看入选依据 示例科技').click()
    await expect(page.locator('.evidence')).toContainText('沪深 300 -0.20%')
    await expect(page.locator('.evidence')).toContainText('10.37 → 10.40')
    await expect(page.locator('.tail-results')).toContainText('+4.00%')
    await page.screenshot({ path: info.outputPath('tail.png'), fullPage: true })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await page.getByRole('button', { name: '记录次日跟踪' }).click()
    await page.getByRole('tab', { name: /次日跟踪/ }).click()
    await expect(page.locator('.note-row')).toContainText('尾盘参考 10.40')
    await page.getByRole('tab', { name: /尾盘候选/ }).click()
    await page.locator('.tail-stock').click()
    await expect(page.locator('.stock-detail')).toContainText('600000.SH')
    await page.keyboard.press('Escape')
    job.fail()
    await page.getByRole('button', { name: '重新筛选' }).click()
    await expect(page.getByRole('alert')).toContainText('保留上次结果')
    await expect(page.locator('.tail-stock')).toBeVisible()
    await page.getByLabel('上一交易日').click()
    await expect(page.locator('.tail-stock')).toHaveCount(0)
    await page.getByRole('button', { name: '返回最新收盘日' }).click()
    await expect(page.locator('.tail-stock')).toBeVisible()
    await page.reload()
    await page.getByRole('tab', { name: /次日跟踪/ }).click()
    await page.getByLabel('移除跟踪 示例科技').click()
    await expect(page.locator('.note-row')).toHaveCount(0)
    expect(errors).toEqual([])
  })
}
test('尾盘开始前不提交选股任务', async ({ page }, info) => {
  test.skip(!!process.env.XINGPAN_URL)
  await page.setViewportSize({ width: 1440, height: 900 })
  const job = await fixture(page, date + 'T14:25:00+08:00')
  await expect(page.getByRole('button', { name: '开始筛选' })).toBeDisabled()
  await expect(page.locator('.tail-title')).toContainText('等待 14:30')
  await page.screenshot({ path: info.outputPath('before.png') })
  expect(job.calls()).toBe(0)
})
test('离开尾盘选股后停止分批请求', async ({ page }) => {
  test.skip(!!process.env.XINGPAN_URL)
  const job = await fixture(page)
  await page.getByRole('button', { name: '开始筛选' }).click()
  await expect(page.locator('.tail progress')).toBeVisible()
  await page.getByTitle('市场总览').click()
  await page.waitForTimeout(650)
  expect(job.calls()).toBe(1)
})
