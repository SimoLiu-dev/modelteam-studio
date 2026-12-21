const { test, expect } = require('../../.venv/model-ui/node_modules/@playwright/test');
const { useNarrowRoom } = require('./narrow_room.cjs');

useNarrowRoom(test, expect);

test('390px at 125%: tapping the rename button edge opens the channel editor', async ({ page }, testInfo) => {
    const channel = page.locator('#channel-tabs [data-channel="q3"]');
    await channel.tap();
    await expect(channel).toHaveClass(/\bactive\b/);
    await channel.tap();
    await expect(channel).toHaveAttribute('aria-expanded', 'true');

    const edit = page.locator('#channel-actions-q3').getByRole('button', { name: '重命名频道' });
    await expect(edit).toBeVisible();
    const target = await edit.evaluate(button => {
        const box = button.getBoundingClientRect();
        const rail = button.closest('#channel-tabs').getBoundingClientRect();
        const glyph = button.querySelector('svg').getBoundingClientRect();
        // Aim just inside the lower-left corner, outside the visible pencil.
        const x = Math.ceil(box.left + 4);
        const y = Math.floor(box.bottom - 4);
        return {
            x, y,
            width: button.offsetWidth,
            height: button.offsetHeight,
            scaledWidth: box.width,
            scaledHeight: box.height,
            insideRail: box.left >= rail.left - 1 && box.right <= rail.right + 1,
            outsideGlyph: x < glyph.left || x > glyph.right || y < glyph.top || y > glyph.bottom,
            hitsButton: button.contains(document.elementFromPoint(x, y)),
        };
    });
    expect(target.width, 'unscaled edit button width').toBeGreaterThanOrEqual(44);
    expect(target.height, 'unscaled edit button height').toBeGreaterThanOrEqual(44);
    expect(target.scaledWidth, 'scaled edit button width').toBeGreaterThanOrEqual(55);
    expect(target.scaledHeight, 'scaled edit button height').toBeGreaterThanOrEqual(55);
    expect(target).toMatchObject({ insideRail: true, outsideGlyph: true, hitsButton: true });
    await testInfo.attach('tap-target', { body: JSON.stringify(target), contentType: 'application/json' });

    const name = page.locator('#channel-tabs [data-rename-channel="q3"]').getByRole('textbox', { name: '新频道名称' });
    await expect(name).toBeHidden();
    await page.touchscreen.tap(target.x, target.y);
    await expect(name).toBeVisible();
    await expect(name).toBeFocused();
    await expect(name).toHaveValue('q3');
    await page.screenshot({ path: testInfo.outputPath('channel-rename-390px-125.png') });
});
