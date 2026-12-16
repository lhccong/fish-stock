import { expect, test } from '@playwright/test'
for (const width of [1440, 390]) {
  test('名人分析 / 野人哥 ' + width, async ({ page }, info) => {
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text())
    })
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 })
    await page.goto('/#mentor')
    const shot = async (name: string) => {
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      await page.screenshot({
        path: process.env.XINGPAN_URL
          ? '../data/previews/' + name + '-' + width + '.png'
          : info.outputPath(name + '.png'),
      })
    }
    const click = (label: string) => page.getByRole('button', { name: label, exact: true }).click()
    await expect(page.locator('.mn-hero')).toBeVisible({ timeout: 15000 })
    await shot('mentor')
    await page.locator('.mn-evidence summary').click()
    await expect(page.locator('.mn-evidence')).toContainText('覆盖')
    if ((await page.locator('.mn-ranks button').count()) > 1) {
      await page.locator('.mn-ranks button').nth(1).click()
      await page.locator('.mn-focus .mn-tags button').first().click()
      await expect(page.locator('.mn-price')).toBeVisible()
    }
    await click('战法筛查')
    await expect(page.locator('.mn-hero')).toBeHidden()
    await expect(page.locator('.mn-modes button')).toHaveCount(16)
    await page.locator('.mn-modes button').filter({ hasText: '涨幅前' }).click()
    await expect(page.locator('button.mn-result')).toHaveCount(12)
    await shot('radar')
    await click('下页')
    await expect(page.locator('.mn-radar')).toContainText('2 / 5')
    await page.locator('button.mn-result').first().click()
    await expect(page.locator('.mn-price')).toBeVisible()
    await page.locator('.mn-search input').fill('600000')
    await page.locator('.mn-tags button').filter({ hasText: '600000.SH' }).first().click()
    await expect(page.locator('.mn-pair h2').first()).toContainText('600000.SH')
    await click('K 线')
    await expect(page.getByLabel('连续价格日线与成交量')).toBeVisible()
    if (process.env.XINGPAN_URL) await expect(page.locator('.chart-title')).toContainText('MA75')
    await page.keyboard.press('Escape')
    await expect(page.locator('.stock-detail')).toHaveCount(0)
    await click('持仓 · 查卖点')
    await page.getByLabel('成本价', { exact: true }).fill('1000')
    await expect(page.locator('.mn-call')).toContainText('卖出复核')
    await page.evaluate(() => window.scrollTo(0, 0))
    await shot('plan')
    await click('复盘日志')
    const note = page.getByLabel('热点与催化')
    await note.fill('逐个复核当日的首封')
    await click('记录一笔')
    await page.locator('.mn-trade input[type=text]').fill('测试')
    await page.locator('.mn-trade input[type=number]').fill('-20')
    await expect(page.locator('.mn-call').first()).toContainText('共 1 笔')
    await page.reload()
    await click('复盘日志')
    await expect(note).toHaveValue('逐个复核当日的首封')
    await click('清空当日日志')
    await click('确认清空当日')
    await expect(note).toHaveValue('')
    await click('笔记索引')
    await expect(page.locator('.mn-entry:visible').first()).toContainText('体系与纪律')
    await shot('notes')
    await page.getByLabel('上一交易日').click()
    await expect(page.locator('.mn-hero')).toBeVisible({ timeout: 15000 })
    await expect(page.getByLabel('下一交易日')).toBeEnabled()
    expect(errors).toEqual([])
  })
}
