import { test, expect } from '@playwright/test'

for (const width of [1440, 390]) {
  test('盘中报价、分钟图及历史隔离 ' + width, async ({ page }, info) => {
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 })
    let status = 'open'
    let tick = 0
    const requests: { run_id: string; codes: string[]; minutes: boolean; timeline: boolean }[] = []
    await page.route('**/api/v1/market/live', async (route) => {
      requests.push(route.request().postDataJSON())
      await route.fulfill({ status: 202, json: { id: String(requests.length) } })
    })
    await page.route('**/api/v1/market/live/*', async (route) => {
      const { run_id, codes, minutes, timeline } =
        requests[Number(route.request().url().split('/').at(-1)) - 1]
      const date = '2025-06-23'
      const down = timeline && tick++ > 0
      const quote = {
        date,
        time: date + 'T10:10:10+08:00',
        close: down ? 9.9 : 10.2,
        pct: down ? -0.01 : 0.02,
        preclose: 10,
        open: 10.05,
        high: 10.23,
        low: 9.85,
        volume: 950000,
        amount: 9600000,
        volume_ratio: 1.7,
        pb: 2.8,
        turn: 0.035,
        pe_ttm: 25.4,
        market_cap: 6000000000,
        trading: 1,
        delayed: false,
      }
      const quotes = Object.fromEntries(codes.map((code) => [code, quote]))
      const bars = Array.from({ length: 40 }, (_, i) => {
        const minute = 31 + i
        const open = 10 + 0.08 * Math.sin(i / 6) + i / 300
        const close = i === 39 ? quote.close : open + (i % 3 === 0 ? -0.04 : 0.03)
        return {
          date:
            date + 'T' + (minute < 60 ? '09:' : '10:') + String(minute % 60).padStart(2, '0') + ':00+08:00',
          open,
          close,
          high: Math.max(open, close) + 0.02,
          low: Math.min(open, close) - 0.02,
          volume: ((i % 7) + 1) * 5000,
          trading: 1,
        }
      })
      await route.fulfill({
        json: {
          status,
          run_id,
          trade_date: date,
          previous_date: '2025-06-20',
          as_of: quote.time,
          source: '腾讯证券',
          coverage: { valid: codes.length, expected: codes.length },
          quotes: status === 'open' ? quotes : {},
          missing: {},
          warnings: [],
          minutes: minutes ? bars : [],
          timeline: timeline
            ? bars.map((bar, i) => ({
                date: bar.date,
                price: bar.close,
                volume: bar.volume,
                average: 10.01 + i / 600,
              }))
            : [],
          retry_after: 2,
        },
      })
    })
    await page.goto('/')
    await expect(page.locator('.identity').first()).toBeVisible()
    expect(requests.length).toBe(0)
    await page.getByRole('button', { name: '盘中行情' }).click()
    await expect(page.locator('td.col-today').first()).toContainText('+2.00%')
    await expect(page.locator('td.col-last').first()).toContainText('10.20')
    expect(requests[0].codes.length).toBeLessThanOrEqual(15)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await page.screenshot({ path: info.outputPath('live-list.png') })
    await page.locator('.identity').first().click()
    const chart = page.getByRole('img', { name: /当日分时走势/ })
    await expect(chart.locator('canvas').first()).toBeVisible()
    await expect(page.locator('.trend-board')).toHaveCSS('background-color', 'rgb(18, 28, 46)')
    await expect(page.locator('.trend-board')).toHaveCSS('color-scheme', 'dark')
    await expect(page.locator('.trend-legend')).toContainText('均价 10.07')
    await expect(page.locator('.trend-stats')).toContainText('3.50%')
    expect(requests.at(-1)?.timeline).toBe(true)
    expect(requests.at(-1)?.minutes).toBe(false)
    await expect(page.locator('.detail-price')).toContainText('+2.00%')
    expect(requests.at(-1)?.codes.length).toBe(1)
    await page.waitForTimeout(420)
    const first = await chart.screenshot()
    await expect(page.locator('.detail-price')).toContainText('-1.00%')
    await expect(page.locator('.detail-price .fall').first()).toContainText('9.90')
    expect(await chart.screenshot()).not.toEqual(first)
    await page.screenshot({ path: info.outputPath('live-sheet.png') })
    const sheet = page.locator('.stock-detail')
    expect(await sheet.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
    await sheet.getByRole('button', { name: '1 分钟 K' }).click()
    await expect(page.getByRole('img', { name: '今日一分钟 K 线与成交量' })).toBeVisible()
    expect(requests.at(-1)?.minutes).toBe(true)
    expect(requests.at(-1)?.timeline).toBe(false)
    await sheet.getByRole('button', { name: '动态日 K' }).click()
    await expect(page.getByRole('img', { name: '盘中日 K 线与成交量' })).toBeVisible()
    status = 'lunch'
    await expect(page.locator('.live-note')).toContainText('午间休市')
    await expect(page.getByRole('img', { name: '未复权日线与成交量' })).toBeVisible()
    await page.keyboard.press('Escape')
    await page.getByLabel('上一交易日').click()
    await expect(page.locator('.live-summary')).toContainText('历史日期')
    await expect(page.locator('.col-last')).toHaveCount(0)
    await page.getByRole('button', { name: '盘中行情' }).click()
    await expect(page.locator('.live-summary')).toHaveCount(0)
    expect(errors).toEqual([])
  })
}
