function useNarrowRoom(test, expect) {
    test.use({
        baseURL: process.env.MODELTEAM_TEST_URL,
        channel: 'chrome',
        launchOptions: { executablePath: process.env.CHROME_PATH },
        viewport: { width: 390, height: 844 },
        deviceScaleFactor: 1,
        hasTouch: true,
        colorScheme: 'light',
        reducedMotion: 'reduce',
        screenshot: 'only-on-failure',
        trace: 'retain-on-failure',
    });

    test.beforeEach(async ({ page }) => {
        await page.goto('/');
        await page.locator('.mt-onboarding-tip [data-skip]').tap();
        await expect(page.locator('.mm-start h2')).toBeVisible();

        const settings = page.getByRole('button', { name: '设置', exact: true });
        await settings.tap();
        await page.getByLabel('界面缩放').selectOption('125');
        await settings.tap();
        await expect(page.locator('html')).toHaveAttribute('data-zoom', '125');
        expect(await page.evaluate(() => ({ width: innerWidth, zoom: Number(getComputedStyle(document.documentElement).zoom) })))
            .toEqual({ width: 390, zoom: 1.25 });
    });
}

module.exports = { useNarrowRoom };
