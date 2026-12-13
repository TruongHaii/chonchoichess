import { expect, type Page, test as base } from '@playwright/test';

/** Requests to any other origin are stopped before they leave the browser, and recorded. Origins are compared whole,
 * so another port that merely starts with the same digits is another server. */
const guard = (page: Page, baseURL: string, problems: string[]) => {
  const origin = new URL(baseURL).origin;
  return page.context().route((url) => url.protocol !== 'data:' && url.origin !== origin, (route) => {
    problems.push(`request: ${route.request().url()}`);
    return route.abort('blockedbyclient');
  });
};

/** Every test also fails on an unhandled error, an error in the console or a request to another server. */
const test = base.extend<{ allowed: RegExp[] }>({
  allowed: [[], { option: true }],
  page: async ({ page, allowed, baseURL }, use) => {
    const problems: string[] = [];
    page.on('pageerror', (error) => problems.push(`error: ${error.message}`));
    page.on('console', (message) => { if (['error', 'warning'].includes(message.type()) && !allowed.some((rule) => rule.test(message.text()))) problems.push(`console: ${message.text()}`); });
    await guard(page, baseURL!, problems);
    await use(page);
    expect(problems).toEqual([]);
  },
});

base('a request to another origin is stopped and recorded, even when it would reach this app', async ({ page, baseURL }) => {
  const problems: string[] = [];
  await guard(page, baseURL!, problems);
  const other = new URL('/api/v1/health', baseURL!);
  other.hostname = 'localhost';  // the same running app under another origin
  // A navigation, because the app's own content policy already stops scripts from calling other origins.
  const reached = await page.goto(other.href).then(() => true, () => false);
  expect(reached).toBe(false);
  expect(problems).toEqual([`request: ${other.href}`]);
});

const ply = (page: Page) => Number(new URL(page.url()).searchParams.get('ply') ?? 0);
const shot = (page: Page, name: string) => page.screenshot({ path: `${__dirname}/../../test-results/screens/${name}.png`, fullPage: true });
const enter = async (page: Page, name = 'alpha') => {
  await page.goto('/');
  await page.getByLabel('USERNAME CHESS.COM').fill(name);
  await page.keyboard.press('Enter');
  await expect(page.locator('.card').first()).toBeVisible();
};
const openGame = async (page: Page, rival: string) => {
  await page.locator('.card-main', { hasText: rival }).click();
  await expect(page.getByRole('group', { name: /^Bàn cờ/ })).toBeVisible();
};
const analyze = async (page: Page, preset = 'quick') => {
  await page.getByLabel('Mức phân tích').selectOption(preset);
  await page.getByRole('button', { name: 'Phân tích ván đấu' }).click();
};
const finished = (page: Page) => expect(page.getByRole('row', { name: /^Độ chính xác/ })).toBeVisible({ timeout: 60_000 });
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

test('from the name to a finished review, which is still there after a reload', async ({ page }) => {
  await page.goto('/');
  await shot(page, '1-entry');
  await enter(page);
  await expect(page.getByText('Đã bỏ qua: 1 ván biến thể')).toBeVisible();
  await openGame(page, 'Duke_and_Count');
  await analyze(page);
  await finished(page);
  await expect(page.locator('.card.selected')).toContainText('Đã phân tích');

  const counts = await page.locator('.counts tbody td').allTextContents();
  expect(counts.reduce((sum, text) => sum + Number(text), 0)).toBe(33);  // each half-move is counted once
  const accuracy = (await page.locator('.hero td').allTextContents()).map((text) => Number(text.replace(',', '.')));
  expect(accuracy).toHaveLength(2);
  for (const value of accuracy) expect(value > 0 && value <= 100).toBe(true);
  expect((await page.locator('.graph polyline').first().getAttribute('points'))!.split(' ')).toHaveLength(34);

  await page.getByRole('tab', { name: 'Các nước' }).click();
  await expect(page.locator('.moves tbody tr')).toHaveCount(33);
  await page.locator('.moves tbody tr', { hasText: 'Qb8+' }).click();
  await expect(page.locator('[data-square="b8"]')).toHaveAttribute('data-piece', 'wQ');
  expect(ply(page)).toBe(31);
  await expect(page.locator('.eval-bar')).toHaveAttribute('aria-label', /M1, theo phía Trắng/);
  await page.getByRole('tab', { name: 'Tổng quan' }).click();
  await shot(page, '2-desktop-light');

  await page.reload();
  await finished(page);
  expect(ply(page)).toBe(31);
  await expect(page.locator('[data-square="b8"]')).toHaveAttribute('data-piece', 'wQ');
  expect(await page.locator('.counts tbody td').allTextContents()).toEqual(counts);

  await page.getByLabel('Đổi giao diện sáng/tối').click();
  await shot(page, '3-desktop-dark');
  await page.getByLabel('Ẩn hoặc hiện lịch sử ván đấu').click();
  await expect(page.locator('.left')).toHaveCount(0);
  await shot(page, '4-desktop-collapsed');
});

test('no quick key press is lost, and back returns to the previous game', async ({ page }) => {
  await enter(page);
  await openGame(page, 'Duke_and_Count');
  for (let i = 0; i < 30; i++) await page.keyboard.press('ArrowRight');
  expect(ply(page)).toBe(30);
  for (let i = 0; i < 12; i++) await page.keyboard.press('ArrowLeft');
  expect(ply(page)).toBe(18);
  const first = page.url();
  await openGame(page, 'Beta');
  expect(ply(page)).toBe(0);
  await page.goBack();
  await expect(page).toHaveURL(first);
  await expect(page.locator('.position')).toContainText('18 / 33');
});

test('a running review can be cancelled, keeps its moves and can be started again', async ({ page }) => {
  await enter(page);
  await openGame(page, 'Duke_and_Count');
  await analyze(page, 'standard');
  await expect(page.getByText(/Đã chấm [1-9]\d* \/ 33/)).toBeVisible({ timeout: 40_000 });
  await page.getByRole('button', { name: 'Hủy' }).click();
  await expect(page.getByRole('progressbar')).toHaveCount(0, { timeout: 15_000 });
  await expect(page.getByRole('button', { name: 'Phân tích ván đấu' })).toBeEnabled();
  await page.getByRole('button', { name: 'Phân tích ván đấu' }).click();
  await expect(page.getByRole('progressbar')).toBeVisible();
  await page.reload();  // the stream connects again and goes on
  await expect(page.getByText(/Đã chấm [1-9]\d* \/ 33/)).toBeVisible({ timeout: 40_000 });
  await page.getByRole('button', { name: 'Hủy' }).click();
  await expect(page.getByRole('progressbar')).toHaveCount(0, { timeout: 15_000 });
});

test('another player starts clean, and older months can be loaded', async ({ page }) => {
  await enter(page);
  await openGame(page, 'Beta');
  const summer = page.locator('.card', { hasText: 'SummerRival' });
  await expect(summer).toHaveCount(0);
  await page.getByRole('button', { name: 'Tìm ở tháng cũ hơn' }).click();
  await expect(summer).toBeVisible();
  await expect(page.getByText('Đã hiển thị tất cả ván.')).toBeVisible();
  await page.getByRole('link', { name: 'Đổi tài khoản' }).click();
  await page.getByLabel('USERNAME CHESS.COM').fill('omega');
  await page.keyboard.press('Enter');
  await expect(page.locator('.card')).toHaveCount(1);
  await expect(page.locator('.card')).toContainText('Sigma');
  await expect(page.locator('.board')).toHaveCount(0);
  expect(new URL(page.url()).search).toBe('');
});

test('one day of the history, and the imported games beside it', async ({ page }) => {
  await enter(page);
  const day = page.getByLabel('Ngày xem lại');
  await day.fill('2025-09-10');  // a month that the import did not load
  await expect(page.locator('.card')).toHaveCount(1);
  await expect(page.locator('.card')).toContainText('SummerRival');
  await day.fill('2025-09-11');
  await expect(page.getByText('Không có ván nào trong ngày này.')).toBeVisible();
  await day.fill('2026-01-02');  // 20:40 on January 1 in UTC
  await expect(page.locator('.card')).toHaveCount(2);
  await page.getByRole('button', { name: 'PGN đã nhập' }).click();
  await expect(page.getByRole('button', { name: 'Nhập một ván PGN' })).toBeVisible();
  await expect(page.locator('.card', { hasText: 'Duke_and_Count' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Lịch sử người chơi' }).click();
  await expect(day).toHaveValue('2026-01-02');
  await expect(page.locator('.card')).toHaveCount(2);
  await shot(page, '7-day');
  await page.getByRole('button', { name: 'Tất cả các ngày' }).click();
  await expect(page.locator('.card')).toHaveCount(4);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole('button', { name: 'Ẩn hoặc hiện lịch sử ván đấu' }).click();
  expect(await overflow(page)).toBeLessThanOrEqual(0);
  const list = page.locator('dialog[open]');
  expect(await list.evaluate((box) => box.scrollWidth - box.clientWidth)).toBeLessThanOrEqual(0);
  expect(await list.locator('.source-switch button, .sidebar-day input').evaluateAll((all) => all.filter((b) => b.getBoundingClientRect().height < 40).length)).toBe(0);
  await shot(page, '8-phone-list');
});

test('works on a phone in both languages without sideways scrolling', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto('/');
  expect(await overflow(page)).toBeLessThanOrEqual(0);
  await page.getByLabel('USERNAME CHESS.COM').fill('omega');
  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: 'Lịch sử ván đấu', exact: true }).click();
  await page.locator('dialog .card-main').click();
  await expect(page.locator('dialog')).toHaveCount(0);
  await analyze(page);
  await finished(page);
  for (const tab of ['Các nước', 'Đã lưu', 'Tổng quan']) {
    await page.getByRole('tab', { name: tab }).click();
    expect(await overflow(page), tab).toBeLessThanOrEqual(0);
  }
  await shot(page, '5-phone-light');
  await page.getByLabel('Switch to English').click();
  await page.getByLabel('Switch between light and dark').click();
  await expect(page.getByRole('row', { name: /^Accuracy/ })).toBeVisible();
  expect(await overflow(page)).toBeLessThanOrEqual(0);
  const small = await page.locator('.controls button, .top button, .top a.button').evaluateAll((all) => all.filter((b) => b.getBoundingClientRect().height < 40).length);
  expect(small).toBe(0);
  await shot(page, '6-phone-dark-english');
});

test('the whole path works with the keyboard alone', async ({ page }) => {
  await page.goto('/');
  await page.keyboard.type('omega');
  await page.keyboard.press('Enter');
  await expect(page.locator('.card')).toHaveCount(1);
  const focused = () => page.evaluate(() => document.activeElement?.className ?? '');
  for (let i = 0; i < 20 && !(await focused()).includes('card-main'); i++) await page.keyboard.press('Tab');
  await page.keyboard.press('Enter');
  await expect(page.locator('.board')).toBeVisible();
  await page.keyboard.press('End');
  expect(ply(page)).toBe(7);
  await page.keyboard.press('Home');
  await page.keyboard.press('f');
  await expect(page.getByRole('group', { name: 'Bàn cờ, Đen ở phía dưới' })).toBeVisible();

  await page.getByRole('button', { name: 'PGN đã nhập' }).focus();
  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: 'Lịch sử người chơi' }).focus();
  await page.keyboard.press('Enter');
  await page.locator('.card-main').focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('.board')).toBeVisible();
  const menu = page.getByRole('button', { name: 'Xóa dữ liệu của omega' });
  await page.getByText('Dữ liệu trên máy này').click();
  await menu.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('ArrowRight');
  expect(ply(page)).toBe(0);  // the board behind the dialog stays where it is
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(menu).toBeFocused();
});

test.describe('refused input', () => {
  test.use({ allowed: [/status of (404|422|400)/] });
  test('is explained, and a correct game still opens', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('USERNAME CHESS.COM').fill('nobody_here');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('alert')).toContainText('không có người chơi này');
    await page.getByRole('button', { name: 'Nhập một ván PGN' }).click();
    await page.getByLabel('Nội dung PGN').fill('1. e4 e5 2. Ke3 1-0');
    await page.getByRole('button', { name: 'Nhập ván' }).click();
    await expect(page.getByRole('dialog').getByRole('alert')).toContainText('nước đi không hợp lệ');
    await page.getByLabel('Nội dung PGN').fill('[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1');
    await page.getByRole('button', { name: 'Nhập ván' }).click();
    await expect(page.getByRole('group', { name: /^Bàn cờ/ })).toBeVisible();
    await page.keyboard.press('End');
    await expect(page.locator('[data-square="h4"]')).toHaveAttribute('data-piece', 'bQ');
    expect(new URL(page.url()).pathname).toBe('/study');
  });
});
