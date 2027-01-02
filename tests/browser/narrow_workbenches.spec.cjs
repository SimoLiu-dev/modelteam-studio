const { test, expect } = require('../../.venv/model-ui/node_modules/@playwright/test');
const { useNarrowRoom } = require('./narrow_room.cjs');

useNarrowRoom(test, expect);

async function expectNoHorizontalOverflow(page, selectors) {
    const overflowing = await page.locator(selectors).evaluateAll(elements => elements
        .filter(element => element.clientWidth && element.scrollWidth - element.clientWidth > 2)
        .map(element => ({
            element: element.id || element.className || element.tagName,
            overflow: element.scrollWidth - element.clientWidth,
        })));
    expect(overflowing, `horizontal overflow in ${selectors}`).toEqual([]);
}

async function expectInViewport(locator) {
    await expect(locator).toBeVisible();
    await expect(locator).toBeInViewport({ ratio: 0.99 });
}

async function tapAfterScrolling(locator) {
    await locator.scrollIntoViewIfNeeded();
    await expectInViewport(locator);
    await locator.tap();
}

async function expectConfirmation(page, message) {
    const dialog = page.getByRole('alertdialog');
    await expectInViewport(dialog);
    await expect(dialog.locator('#mt-confirm-message')).toContainText(message);
    for (const selector of ['#mt-confirm-title', '#mt-confirm-message', '#mt-confirm-cancel', '#mt-confirm-ok']) {
        await expectInViewport(dialog.locator(selector));
    }
    await expectNoHorizontalOverflow(page, '#mt-confirm, #mt-confirm-message, .mt-confirm-actions');
    return dialog;
}

test('start page: heading, validation, example, and task draft', async ({ page }, testInfo) => {
    const heading = page.getByRole('heading', { name: '从一个问题开始' });
    const input = page.getByLabel('建模问题', { exact: true });
    const overflowScopes = 'html, #app, #timeline, .mm-start-layout, .mm-start-editor, .mm-start-actions';

    await expectInViewport(heading);
    await expectInViewport(input);
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('start-390px-125.png') });

    await tapAfterScrolling(page.getByRole('button', { name: '发送题目', exact: true }));
    await expectInViewport(page.locator('#mm-start-error'));
    await expect(input).toBeFocused();
    await expect(input).toHaveAttribute('aria-invalid', 'true');

    await tapAfterScrolling(page.getByRole('button', { name: '填入示例', exact: true }));
    await expect(input).toHaveValue(/负荷预测/);
    await expect(page.locator('#mm-start-error')).toBeHidden();
    await expectNoHorizontalOverflow(page, overflowScopes);

    await tapAfterScrolling(page.getByRole('button', { name: '生成审题草稿', exact: true }));
    const draft = page.locator('#mm-task-card');
    await expectInViewport(draft);
    await expectNoHorizontalOverflow(page, '#mm-task-card, #mm-task-card header, #mm-task-card footer');
    await tapAfterScrolling(draft.locator('[data-act="cancel"]'));
    await expect(draft).toBeHidden();
    await expect(input).toHaveValue(/负荷预测/);
});

test('modeler: open from start, navigate steps, add a symbol, and discard', async ({ page }, testInfo) => {
    await tapAfterScrolling(page.getByRole('button', { name: '打开建模手', exact: true }));
    const modeler = page.getByRole('dialog', { name: '建模手', exact: true });
    const next = modeler.getByRole('button', { name: '下一步 →', exact: true });
    const save = modeler.getByRole('button', { name: '保存本问', exact: true });
    const close = modeler.getByRole('button', { name: '关闭', exact: true });
    const overflowScopes = '#md-room, #md-room > header, #md-room > nav, #md-body, #md-room > footer, #md-symbols';

    await expect(modeler.locator('#md-body')).toBeVisible();
    await expectInViewport(modeler);
    await expectInViewport(close);
    await expectInViewport(save);
    await expectInViewport(next);
    await expectNoHorizontalOverflow(page, overflowScopes);

    await next.tap();
    await expect(modeler.getByRole('button', { name: /选型与推导/ })).toHaveAttribute('aria-current', 'step');
    await tapAfterScrolling(modeler.getByRole('button', { name: /添加符号/ }));
    const row = modeler.locator('#md-symbols .md-symbol');
    await expect(row).toHaveCount(1);
    const symbol = row.locator('[data-key="name"]');
    await symbol.fill('x');
    await row.scrollIntoViewIfNeeded();
    await expectInViewport(row);
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('modeler-symbols-390px-125.png') });

    const review = modeler.getByRole('button', { name: /审查与交接/ });
    await expectInViewport(review);
    await review.tap();
    await expect(review).toHaveAttribute('aria-current', 'step');
    await expect(modeler.getByRole('heading', { name: '交接预览' })).toBeVisible();
    const debate = modeler.getByRole('button', { name: /多模型论证/ });
    await expectInViewport(debate);
    await debate.tap();
    await expect(debate).toHaveAttribute('aria-current', 'step');
    const parallel = modeler.getByRole('checkbox', { name: /同题并行求解/ });
    await tapAfterScrolling(parallel);
    await expect(parallel).toBeChecked();
    await expect(modeler.getByLabel('入选候选数')).toHaveValue('2');
    await expectNoHorizontalOverflow(page, overflowScopes);

    await close.tap();
    const confirm = page.locator('#mt-confirm');
    await expectInViewport(confirm);
    await tapAfterScrolling(confirm.locator('#mt-confirm-ok'));
    await expect(modeler).toBeHidden();
});

test('programmer: code workspace, experiment modes, and preflight', async ({ page }, testInfo) => {
    await tapAfterScrolling(page.getByRole('button', { name: '编程手', exact: true }));
    const programmer = page.getByRole('dialog', { name: '编程手', exact: true });
    const close = programmer.getByRole('button', { name: '关闭', exact: true });
    const preflight = programmer.getByRole('button', { name: '重新预检', exact: true });
    const multi = programmer.getByRole('button', { name: /多方案对比/ });
    const single = programmer.getByRole('button', { name: /单方案求解/ });
    const overflowScopes = '#pg, #pg > header, #pg > footer, #pg .pg-toolbar, #pg-modes, #pg .pg-grid, #pg .pg-pair';

    await expect(close).toBeEnabled();
    await expectInViewport(programmer);
    await expectInViewport(close);
    await expect(programmer.locator('#ide')).toBeVisible();
    await expect(preflight).toBeHidden();
    await expectNoHorizontalOverflow(page, '#pg, #pg > header, #ide-modes, #ide, #ide .ide-body, #ide .ide-center, #ide .ide-status');
    const files = programmer.getByRole('button', { name: /资源管理器/ });
    const explorer = programmer.locator('#ide-explorer');
    await expect(explorer).toBeHidden();
    await tapAfterScrolling(files);
    await expectInViewport(explorer);
    await tapAfterScrolling(files);
    await expect(explorer).toBeHidden();

    await tapAfterScrolling(programmer.getByRole('button', { name: 'GPT 助手', exact: true }));
    const assistant = programmer.locator('#ide-assistant');
    await expectInViewport(assistant);
    await expectInViewport(assistant.getByRole('textbox', { name: '向 GPT 提问' }));
    await expectNoHorizontalOverflow(page, '#ide-assistant, .ide-compose');
    await tapAfterScrolling(assistant.getByRole('button', { name: '收起 GPT', exact: true }));
    await expect(assistant).toBeHidden();
    await page.screenshot({ path: testInfo.outputPath('programmer-code-390px-125.png') });

    await tapAfterScrolling(programmer.locator('#ide-experiment'));
    await expect(programmer.locator('#ide')).toBeHidden();
    const lab = programmer.locator('#pg-research');
    await tapAfterScrolling(lab.locator('summary').first());
    await tapAfterScrolling(lab.getByText('预览实验计划'));
    await expect(lab).toContainText('模型 0 回合');
    await expect(lab.getByText('自主科研（最多 2 回合）')).toBeVisible();
    await tapAfterScrolling(lab.getByText(/运行本地实验|查看已缓存结果/));
    await expect(lab).toContainText('末段 MAE 1');
    await tapAfterScrolling(lab.getByText(/逐项结果/));
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('research-390px-125.png') });
    if(process.env.MODELTEAM_TEST_RESEARCH==='1'){
        await tapAfterScrolling(lab.getByText('生成科研图并联动论文'));
        await expect(lab).toContainText('已生成图表及论文证据',{timeout:15000});
    }
    await tapAfterScrolling(lab.getByText('数据实验室 · 全表体检与清洗'));
    await tapAfterScrolling(lab.getByText('检查全部记录'));
    await expect(lab).toContainText('剩余重复');
    await expectNoHorizontalOverflow(page,overflowScopes);
    await lab.getByLabel('实验类型').selectOption('arena');
    await tapAfterScrolling(lab.getByText('预览实验计划'));
    await expect(lab).toContainText('验证 MAE 最小选型');
    await tapAfterScrolling(lab.getByText('运行本地实验'));
    await expect(lab).toContainText('留出 RMSE');
    await tapAfterScrolling(lab.getByText('留出稳定性与异常影响'));
    await expect(lab.getByText(/探索性 95% 区间/)).toBeVisible();
    await expectNoHorizontalOverflow(page,overflowScopes);
    await page.screenshot({path:testInfo.outputPath('arena-390px-125.png')});
    if(process.env.MODELTEAM_TEST_RESEARCH==='1'){
        await lab.getByLabel('数据文件').selectOption('inputs/series.xlsx');
        await tapAfterScrolling(lab.getByRole('button',{name:'预览工作表',exact:true}));
        await expect(lab).toContainText('表头第 2 行');
        await expect(lab).toContainText('已按 date 转为升序');
        await tapAfterScrolling(lab.getByRole('button',{name:'确认生成快照并分析',exact:true}));
        await expect(lab.getByText('数据实验室 · 全表体检与清洗')).toBeVisible();
        await expect(lab.getByLabel('数据文件')).toHaveValue(/^inputs\/sheet_[0-9a-f]{16}\.csv$/);
        await expectNoHorizontalOverflow(page,overflowScopes);
        await page.screenshot({path:testInfo.outputPath('excel-import-390px-125.png')});
    }
    await lab.getByLabel('数据文件').selectOption('inputs/strategies.csv');
    await lab.getByLabel('实验类型').selectOption('fixed-policy-grid');
    await lab.getByLabel('参数列').selectOption('level');
    await lab.getByLabel('方案列').selectOption('variant');
    await lab.getByLabel('命中列（0 或 1）').selectOption('outcome');
    await lab.getByLabel('场景列（英文逗号分隔）').fill('case');
    await lab.getByLabel('固定策略列（英文逗号分隔）').fill('policy');
    await lab.getByLabel('基准参数值').fill('1');
    await lab.getByLabel('基准选中策略筛选（可选）').fill('selected=1');
    await tapAfterScrolling(lab.getByText('预览实验计划'));
    await expect(lab).toContainText('新增 3 项');
    await tapAfterScrolling(lab.getByText('运行本地实验'));
    await expect(lab).toContainText('100 至 100 个百分点');
    await expectNoHorizontalOverflow(page,overflowScopes);
    await page.screenshot({path:testInfo.outputPath('research-fixed-policy-390px-125.png')});
    await lab.getByLabel('数据文件').selectOption('inputs/values.csv');
    await expect(lab.getByLabel('实验类型').locator('option[value="continuous"]')).toHaveCount(1);
    for (const mode of ['continuous','monte-carlo']) {
        await lab.getByLabel('实验类型').selectOption(mode);
        await lab.getByLabel('参数列').selectOption('level');
        await lab.getByLabel('方案列').selectOption('variant');
        await lab.getByLabel('连续指标列').selectOption('cost');
        await lab.getByLabel('场景列（英文逗号分隔）').fill('case');
        if(mode==='monte-carlo'){
            await lab.getByLabel('重采样次数').fill('500');
            await lab.getByLabel('随机种子').fill('19');
            await tapAfterScrolling(lab.getByText('图表名称与单位'));
            await lab.getByLabel('指标单位').fill('元');
            await lab.getByLabel('方案 A 名称').fill('基准');
            await lab.getByLabel('方案 B 名称').fill('调度');
        }
        await tapAfterScrolling(lab.getByText('预览实验计划'));
        await expect(lab.getByText('自主科研（最多 2 回合）')).toBeVisible();
        await lab.getByLabel('指标设计').selectOption('1');
        await expect(lab).toContainText('受限 Python');
        if(mode==='monte-carlo')await expect(lab.getByText('自主科研（最多 2 回合）')).toBeDisabled();
        else await expect(lab.getByText('自主科研（最多 2 回合）')).toBeEnabled();
        await lab.getByLabel('指标设计').selectOption('0');
        if(mode==='monte-carlo')await expect(lab).toContainText('基准 / 调度');
        await lab.getByLabel('自动补充复评上限').selectOption('2');
        await expect(lab.getByText('自主科研（最多 4 回合）')).toBeVisible();
        await expect(lab.getByLabel('自动补充实验总预算')).toBeVisible();
        await tapAfterScrolling(lab.getByText('运行本地实验'));
        await expect(lab).toContainText('方案排序随参数反转');
        await tapAfterScrolling(lab.getByText(/逐项结果/));
        await expect(lab).toContainText('均值差 6.5');
        if(mode==='monte-carlo')await expect(lab).toContainText('区间下界');
        await expect(lab).not.toContainText('undefined');
        await expectNoHorizontalOverflow(page,overflowScopes);
        if(mode==='monte-carlo' && process.env.MODELTEAM_TEST_RESEARCH==='1'){
            await tapAfterScrolling(lab.getByText('生成科研图并联动论文'));
            await expect(lab).toContainText('已生成图表及论文证据',{timeout:15000});
            await tapAfterScrolling(lab.getByRole('button',{name:'实验历史',exact:true}));
            await tapAfterScrolling(lab.getByText('锁定当前论文版本'));
            await expect(lab).toContainText('论文已锁定');
            await tapAfterScrolling(lab.getByText('解除论文锁定'));
            await expect(lab).toContainText('锁定当前论文版本');
            await expectNoHorizontalOverflow(page,'#pg, #pg-research, #pg-research > div');
        }
    }
    await tapAfterScrolling(lab.locator('summary').first());
    await expectInViewport(preflight);
    await expectNoHorizontalOverflow(page, overflowScopes);

    await tapAfterScrolling(multi);
    await expect(multi).toHaveAttribute('aria-pressed', 'true');
    const methods = programmer.getByLabel('方案标识 · 首项为基线');
    await methods.scrollIntoViewIfNeeded();
    await expectInViewport(methods);
    await expect(programmer.getByLabel('每方案重复次数')).toHaveValue('3');
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('programmer-experiment-390px-125.png') });

    await tapAfterScrolling(single);
    await expect(single).toHaveAttribute('aria-pressed', 'true');
    await expect(methods).toBeHidden();
    await preflight.tap();
    const formula = programmer.getByRole('checkbox', { name: /纯公式题/ });
    await expect(formula).toHaveAttribute('aria-invalid', 'true');
    await tapAfterScrolling(formula);
    await expect(formula).toBeChecked();
    await expect(formula).not.toHaveAttribute('aria-invalid', 'true');

    await tapAfterScrolling(programmer.getByRole('button', { name: '代码编辑', exact: true }));
    await expect(programmer.locator('#ide')).toBeVisible();
    await expect(preflight).toBeHidden();
});

test('paper: focus writing, section navigation, preview, and saved draft', async ({ page }, testInfo) => {
    const open = page.getByRole('button', { name: '论文手', exact: true });
    await tapAfterScrolling(open);
    const paper = page.getByRole('dialog', { name: '论文手工作台' });
    const input = paper.getByRole('textbox', { name: '章节正文' });
    const title = paper.locator('#pw-title');
    const save = paper.getByRole('button', { name: '保存稿件', exact: true });
    const next = paper.getByRole('button', { name: '下一节', exact: true });
    const previous = paper.getByRole('button', { name: '上一节', exact: true });
    const overflowScopes = '#pw, #pw > header, #pw > footer, #pw .pw-body, #pw .pw-center, #pw-page, #pw-preview, #pw-sidebar, #pw-input';
    const draftTitle = '城市共享单车需求预测与调度优化';
    const draftAbstract = '基于逐小时借还数据预测未来需求，并通过滚动时间窗口验证误差。\n\n'
        + '对照组采用上一周同期需求，评估指标采用平均绝对误差。结果按站点和时段核对。\n\n'
        + '复现说明：https://example.invalid/modelteam-studio/modeling-competition/bicycle-demand/validation';

    await expect(title).toHaveText('论文题目');
    await expectInViewport(paper);
    await expectInViewport(input);
    await expectInViewport(save);
    await expectInViewport(paper.getByRole('button', { name: '导出 Word 草稿', exact: true }));
    await expectNoHorizontalOverflow(page, overflowScopes);
    await input.tap();
    await expect(input).toBeFocused();
    await input.fill(draftTitle);

    await tapAfterScrolling(paper.getByRole('button', { name: '专注写作', exact: true }));
    await expect(paper.getByRole('button', { name: '退出专注', exact: true })).toHaveAttribute('aria-pressed', 'true');
    await expect(paper.locator('#pw-nav')).toBeHidden();
    await expectInViewport(input);
    await tapAfterScrolling(next);
    await expect(title).toHaveText('摘要');
    await input.fill(draftAbstract);
    await expectInViewport(input);
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('paper-writing-390px-125.png') });

    await tapAfterScrolling(previous);
    await expect(input).toHaveValue(draftTitle);
    await tapAfterScrolling(next);
    await expect(input).toHaveValue(draftAbstract);
    await tapAfterScrolling(paper.getByRole('button', { name: '全文预览', exact: true }));
    const preview = paper.locator('#pw-preview');
    await expect(preview).toBeVisible();
    await expect(preview.getByRole('heading', { name: draftTitle })).toBeInViewport({ ratio: 0.99 });
    await expect(preview.getByText(/基于逐小时借还数据/)).toBeVisible();
    await expectNoHorizontalOverflow(page, overflowScopes);
    await tapAfterScrolling(paper.getByRole('button', { name: '撰写', exact: true }));
    await expect(input).toHaveValue(draftAbstract);

    const tools = paper.getByRole('button', { name: '资料', exact: true });
    await tapAfterScrolling(tools);
    const sidebar = paper.locator('#pw-sidebar');
    await expectInViewport(sidebar);
    await expect(input).toBeHidden();
    await tapAfterScrolling(sidebar.getByRole('button', { name: '检查清单', exact: true }));
    await expect(paper.locator('#pw-report')).toBeVisible();
    await expectNoHorizontalOverflow(page, overflowScopes);
    await tapAfterScrolling(tools);
    for (const button of [tools, paper.getByRole('button', { name: '专注写作', exact: true })]) {
        await expectInViewport(button);
        expect(await button.evaluate(element => {
            const label = document.createRange();
            label.selectNodeContents(element);
            return label.getClientRects().length;
        }), 'header button label fits on one line').toBe(1);
    }
    await expectInViewport(input);
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('paper-return-to-editor-390px-125.png') });
    await tapAfterScrolling(save);
    await expect(paper.locator('#pw-state')).toContainText('已保存');

    await tapAfterScrolling(paper.getByRole('button', { name: '关闭', exact: true }));
    await expect(paper).toBeHidden();
    await page.reload();
    await tapAfterScrolling(open);
    await expect(input).toHaveValue(draftTitle);
    await expect(page.locator('html')).toHaveAttribute('data-zoom', '125');
    await tapAfterScrolling(next);
    await expect(input).toHaveValue(draftAbstract);
    if(process.env.MODELTEAM_TEST_RESEARCH==='1'){
        await tapAfterScrolling(paper.getByRole('button',{name:'资料',exact:true}));
        await tapAfterScrolling(paper.getByRole('button',{name:'项目证据',exact:true}));
        await tapAfterScrolling(paper.getByRole('button',{name:'将科研成果加入检验与灵敏度分析',exact:true}));
        await expect(title).toHaveText('检验与灵敏度分析');
        await expect(input).toHaveValue(/\[\[q1:科研实验结论:.*\]\]/);
        await expectNoHorizontalOverflow(page,overflowScopes);
        await tapAfterScrolling(save);
    }
});

test('dashboard: shared project budget saves zero and clears a limit', async ({page})=>{
    await tapAfterScrolling(page.getByRole('button',{name:'项目驾驶舱',exact:true}));
    const label=page.locator('#co-quota-label');
    await expect(label).toContainText('已用');
    await tapAfterScrolling(label);
    const cap=page.getByLabel('项目总上限');
    const save=page.getByRole('button',{name:'保存项目额度'});
    await cap.fill('0');
    await tapAfterScrolling(save);
    await expect(label).toContainText('剩余 0 回合');
    await tapAfterScrolling(label);
    await expect(cap).toHaveValue('0');
    await expectNoHorizontalOverflow(page,'#co-room,#co-project-budget,#co-quota-form');
    await cap.fill('');
    await tapAfterScrolling(save);
    await expect(label).not.toContainText('剩余');
});

test('dashboard: preview affected questions and confirm only the checked round', async ({ page }, testInfo) => {
    const recovery = {
        name: '三问独立复核', state: '待人工验收', revision: 'local-version', positions: ['待人工验收'],
        retained: [], steps: [], turns: 0, canPreview: true, warnings: [],
    };
    const requests = [];
    await page.route('**/api/cooperation', async route => {
        const response = await route.fetch();
        await route.fulfill({ response, json: { ...await response.json(), recovery } });
    });
    await page.route('**/api/series', async route => {
        if (route.request().method() !== 'POST') return route.continue();
        const body = route.request().postDataJSON();
        requests.push(body);
        if (body.action === 'impact') {
            return route.fulfill({ json: {
                revision: recovery.revision, rerun: ['q1','q2'], retained: ['q3'], pending: [],
                reasons: { q1: '输入附件已修改', q2: '依赖 q1' }, interrupted: ['judgeTask'],
                judge: true, review: false, turns: 7, token: 'checked', deadline: 1,
            } });
        }
        return route.fulfill({ status: 409, json: { detail: '文件已更新，请重新预览。' } });
    });
    await tapAfterScrolling(page.getByRole('button', { name: '项目驾驶舱', exact: true }));
    const preview = page.getByRole('button', { name: '预览变更', exact: true });
    await tapAfterScrolling(preview);
    const panel = page.getByRole('region', { name: '变更影响' });
    await expectInViewport(panel);
    await expect(panel).toContainText('第 2 问 · 依赖 q1');
    await expect(panel).toContainText('保留已核验成果 · 第 3 问');
    const deadline = panel.locator('input');
    await deadline.fill('2099-12-12T21:00');
    const start = panel.getByRole('button', { name: '按变更重跑' });
    await start.scrollIntoViewIfNeeded();
    await expectInViewport(panel);
    await expectNoHorizontalOverflow(page, '#co-room, .co-body, #co-recovery, .co-recovery-footer, .co-impact, .co-impact input');
    await page.screenshot({ path: testInfo.outputPath('dashboard-impact-390px-125.png') });
    await tapAfterScrolling(start);
    const confirm = await expectConfirmation(page, '预计 7 个模型回合');
    await confirm.locator('#mt-confirm-cancel').tap();
    await expect(confirm).toBeHidden();
    expect(requests).toEqual([{ action: 'impact', revision: recovery.revision }]);
    await tapAfterScrolling(start);
    await page.getByRole('button', { name: '确认重跑', exact: true }).tap();
    await expect(panel).toBeHidden();
    await expect(page.locator('#co-recovery')).toContainText('文件已更新，请重新预览。');
    expect(requests[1]).toEqual({ action: 'rerun', revision: recovery.revision, token: 'checked', deadline: expect.any(Number) });
    await expect(preview).toBeEnabled();
});

test('dashboard: progress cards, task actions, recovery, and stage matrix', async ({ page }, testInfo) => {
    const stages = [
        ['general', '审题', '已通过'], ['q1', '建模', '已通过'], ['q1', '求解', '文件变动'],
        ['q2', '建模', '待复核'], ['q3', '交付检查', '已通过'],
    ].map(([channel, stage, status]) => ({ channel, stage, status }));
    const recovery = {
        name: '城市共享单车需求预测与调度优化', state: '已暂停', revision: 'narrow-layout-sample',
        reason: '服务重启，请先核对已保留成果。', positions: ['第 2 问 · 独立评审与汇总'],
        retained: [{ title: '第 1 问', detail: '960 行结果 · 1 张图 · Word 草稿' },
            { title: '第 2 问', detail: '6720 行结果 · 2 张图 · Word 草稿' }],
        steps: [{ title: '独立评审与汇总', status: '可续跑', turns: 1 },
            { title: '自动合稿与打包', status: '本地处理', turns: 0 }],
        turns: 1, partial: false, canResume: true, warnings: [],
    };
    let showRecovery = false;
    await page.route('**/api/cooperation', async route => {
        const response = await route.fetch();
        const data = await response.json();
        const task = {
            uid: 'narrow-layout-task', channel: 'q1', stage: '求解', state: '已暂停',
            leader: data.team.leader, phase: '执行', used: 2, limits: { turns: 8 },
            request: '核对站点需求预测的数据窗口、随机种子和验收条件。',
            steps: [], reports: [], blocked: [],
        };
        await route.fulfill({ response, json: { ...data, stages, tasks: [task], recovery: showRecovery ? recovery : null } });
    });

    const open = page.getByRole('button', { name: '项目驾驶舱', exact: true });
    await tapAfterScrolling(open);
    const dashboard = page.getByRole('dialog', { name: '项目驾驶舱' });
    const refresh = dashboard.getByRole('button', { name: '刷新', exact: true });
    const close = dashboard.getByRole('button', { name: '返回聊天室', exact: true });
    const overflowScopes = '#co-room, #co-room > header, .co-body, .co-overview, #co-progress, #co-metrics, #co-metrics > div, '
        + '#co-next, .co-priority, #co-recovery, .co-recovery-grid, .co-recovery-footer, .co-recovery-lists, .co-grid, #co-tasks article';

    await expect(dashboard.locator('#co-total')).toHaveText('3 / 5 已通过');
    await expect(dashboard.getByRole('progressbar')).toHaveAttribute('value', '3');
    await expect(dashboard.getByRole('progressbar')).toHaveAttribute('max', '5');
    await expectInViewport(dashboard);
    await expectInViewport(refresh);
    await expectInViewport(close);
    const overview = dashboard.locator('.co-overview');
    await expectInViewport(overview);
    await expect(overview.getByText('当前瓶颈', { exact: true }).locator('..')).toContainText('2');
    await expect(overview.getByText('待人工复核', { exact: true }).locator('..')).toContainText('1');
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('dashboard-progress-390px-125.png') });

    const nextSteps = dashboard.getByRole('region', { name: '下一步' });
    await tapAfterScrolling(nextSteps.locator('summary'));
    await expect(nextSteps.getByRole('button', { name: '去复核', exact: true })).toBeVisible();
    await expectNoHorizontalOverflow(page, overflowScopes);
    await tapAfterScrolling(nextSteps.getByRole('button', { name: '定位任务', exact: true }));
    const card = dashboard.locator('#co-tasks article');
    await expect(card).toBeFocused();
    await expectInViewport(card);
    await expect(card).toContainText('核对站点需求预测');

    showRecovery = true;
    await refresh.tap();
    const resume = dashboard.getByRole('region', { name: '竞赛续跑' });
    await expect(resume).toContainText('第 2 问 · 独立评审与汇总');
    await expect(resume).toContainText('1 回合');
    await tapAfterScrolling(resume.locator('summary'));
    const retained = resume.getByText(/6720 行结果/);
    await retained.scrollIntoViewIfNeeded();
    await expectInViewport(retained);
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('dashboard-recovery-390px-125.png') });
    await tapAfterScrolling(resume.getByRole('button', { name: '继续推进', exact: true }));
    const confirm = page.locator('#mt-confirm');
    await expectInViewport(confirm);
    await expect(confirm).toContainText('预计 1 个模型回合');
    await tapAfterScrolling(confirm.locator('#mt-confirm-cancel'));
    await expect(confirm).toBeHidden();

    // The matrix has eight stage columns and scrolls within its own frame.
    const matrix = dashboard.locator('#co-matrix');
    await matrix.scrollIntoViewIfNeeded();
    await expectInViewport(matrix);
    const lastStage = matrix.getByTitle('查看第 3 问的交付检查记录');
    await lastStage.scrollIntoViewIfNeeded();
    await expectInViewport(lastStage);
    expect(await matrix.evaluate(element => element.scrollLeft)).toBeGreaterThan(0);
    expect(await dashboard.locator('.co-body').evaluate(element => element.scrollLeft)).toBe(0);
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('dashboard-stage-matrix-390px-125.png') });
    await lastStage.tap();
    const review = page.locator('#mm-board');
    await expect(review).toBeVisible();
    await expect(dashboard).toBeHidden();
    await tapAfterScrolling(review.getByRole('button', { name: '关闭', exact: true }));
    await tapAfterScrolling(open);
    await expect(dashboard.locator('#co-total')).toHaveText('3 / 5 已通过');
    await close.tap();
    await expect(dashboard).toBeHidden();
});

test('review board: stage navigation, evidence, and approval confirmation', async ({ page }, testInfo) => {
    const path = 'results/q1_rolling_window_forecast_validation_by_station_and_hour.csv';
    const fingerprint = 'a3'.repeat(32);
    const baseRow = { request: 1, summary: 2, responses: ['codex-2'], evidence: {}, changed: [], note: '', revision: 0 };
    const rows = [
        { ...baseRow, uid: 'review-q1', channel: 'q1', stage: '求解', status: '待复核',
            text: '已按固定随机种子复算站点需求，并逐行核对小时预测结果和留出窗口。',
            deliveries: [{ path, owner: 'codex-2', status: '一致', sha256: fingerprint }] },
        { ...baseRow, uid: 'review-q2', channel: 'q2', stage: '建模', status: '待返工',
            text: '待补充各站点库存上限的单位与来源。' },
        { ...baseRow, uid: 'review-q3', channel: 'q3', stage: '绘图', status: '已通过',
            text: '图表的单位、坐标轴与求解结果相符。' },
    ];
    const submissions = [];
    await page.route(/\/api\/model-board(?:\?.*)?$/, async route => {
        if (route.request().method() === 'POST') {
            const submission = route.request().postDataJSON();
            submissions.push(submission);
            Object.assign(rows[0], { status: '已通过', note: submission.note, revision: 1 });
            await route.fulfill({ json: { ok: true } });
            return;
        }
        const response = await route.fetch();
        await route.fulfill({ response, json: { ...await response.json(), rows, files: [path] } });
    });

    await tapAfterScrolling(page.getByRole('button', { name: /^进度与复核/ }));
    const board = page.locator('#mm-board');
    const nav = board.getByRole('navigation', { name: '分题进度' });
    const close = board.getByRole('button', { name: '关闭', exact: true });
    const report = board.locator('.mb-report');
    const overflowScopes = '#mm-board, .mb-head, .mb-body, #mm-board nav, #mm-board section, .mb-report, .mb-delivery, .mb-files, .mb-tools';
    await expect(report).toContainText('逐行核对');
    await expectInViewport(board);
    await expectInViewport(close);
    await expectInViewport(board.getByRole('button', { name: '重算文件指纹', exact: true }));
    await expectNoHorizontalOverflow(page, overflowScopes);

    await tapAfterScrolling(nav.getByRole('button', { name: /建模.*待返工/ }));
    await expect(report).toContainText('库存上限');
    await tapAfterScrolling(nav.getByRole('button', { name: /绘图.*已通过/ }));
    await expect(report).toContainText('坐标轴');
    await tapAfterScrolling(nav.getByRole('button', { name: /求解.*待复核/ }));
    await expect(report).toContainText('随机种子');
    await page.screenshot({ path: testInfo.outputPath('review-progress-390px-125.png') });

    const evidence = board.locator('.mb-delivery');
    await tapAfterScrolling(evidence.locator('summary'));
    const hash = evidence.locator('code');
    await hash.scrollIntoViewIfNeeded();
    await expectInViewport(hash);
    await expect(hash).toHaveText(fingerprint);
    await expectNoHorizontalOverflow(page, overflowScopes);
    const note = board.getByRole('textbox');
    await note.fill('已复算留出窗口，并核对验收文件指纹。');

    const approve = board.getByRole('button', { name: '确认通过', exact: true });
    await tapAfterScrolling(approve);
    const confirm = await expectConfirmation(page, '确认已人工核验该阶段及所选文件');
    await page.screenshot({ path: testInfo.outputPath('review-confirm-390px-125.png') });
    await confirm.getByRole('button', { name: '取消', exact: true }).tap();
    await expect(confirm).toBeHidden();
    await expect(note).toHaveValue('已复算留出窗口，并核对验收文件指纹。');
    expect(submissions).toHaveLength(0);

    await tapAfterScrolling(approve);
    await confirm.getByRole('button', { name: '确认', exact: true }).tap();
    await expect(nav.getByRole('button', { name: /求解.*已通过/ })).toBeVisible();
    expect(submissions).toMatchObject([{ uid: 'review-q1', revision: 0, decision: '通过', files: [path],
        note: '已复算留出窗口，并核对验收文件指纹。' }]);
    await close.tap();
    await expect(board).toBeHidden();
});

test('contest: setup, schedule and stage cards, and safe confirmation actions', async ({ page }, testInfo) => {
    const posted = [];
    page.on('request', request => {
        if (request.method() === 'POST' && /\/api\/(?:contest|series)$/.test(request.url())) {
            posted.push(request.postDataJSON().action);
        }
    });
    await tapAfterScrolling(page.getByRole('button', { name: '项目驾驶舱', exact: true }));
    const dashboard = page.getByRole('dialog', { name: '项目驾驶舱' });
    await tapAfterScrolling(dashboard.getByRole('button', { name: '竞赛模式', exact: true }));
    const contest = page.getByRole('dialog', { name: '全流程竞赛模式' });
    const back = contest.getByRole('button', { name: '返回驾驶舱', exact: true });
    const setup = contest.locator('.race-setup');
    const overflowScopes = '#race-room, .race-head, .race-content, .race-setup, .race-fields, .race-question, .race-options, '
        + '.race-hero, .race-schedule, .race-projection, .race-route, .race-line, .race-flow, .race-stage, .race-actions';
    const name = '城市共享单车需求预测与调度优化竞赛计划';
    await expectInViewport(back);
    await expectInViewport(contest);
    await setup.getByLabel('比赛名称').fill(name);
    await tapAfterScrolling(setup.locator('.race-question input[name="q3"]'));
    await tapAfterScrolling(setup.getByRole('checkbox', { name: '智能体深度审题', exact: true }));
    await expect(setup.getByRole('checkbox', { name: '审题后等我确认', exact: true })).toBeEnabled();
    await tapAfterScrolling(setup.getByRole('checkbox', { name: /独立评委/ }));
    await expectNoHorizontalOverflow(page, overflowScopes);

    await tapAfterScrolling(setup.getByRole('button', { name: '整题自动交付', exact: true }));
    const confirm = await expectConfirmation(page, '独立评委将阅读论文摘录与实测证据');
    await expect(confirm.getByRole('heading')).toHaveText('启动 2 问自动交付');
    await page.screenshot({ path: testInfo.outputPath('contest-start-confirm-390px-125.png') });
    await confirm.getByRole('button', { name: '取消', exact: true }).tap();
    await expect(confirm).toBeHidden();
    await expect(setup.getByLabel('比赛名称')).toHaveValue(name);
    expect(posted).toEqual([]);

    await tapAfterScrolling(setup.getByRole('button', { name: '创建计划', exact: true }));
    const hero = contest.locator('.race-hero');
    const heading = hero.getByRole('heading', { name });
    await heading.scrollIntoViewIfNeeded();
    await expectInViewport(heading);
    await expect(hero.getByRole('progressbar')).toHaveAttribute('value', '0');
    const schedule = contest.locator('.race-schedule');
    await schedule.scrollIntoViewIfNeeded();
    await expectInViewport(schedule);
    await expect(schedule).toContainText('并行约');
    await expectNoHorizontalOverflow(page, overflowScopes);
    await page.screenshot({ path: testInfo.outputPath('contest-schedule-390px-125.png') });

    const details = schedule.locator('details');
    await tapAfterScrolling(details.locator('summary'));
    await expect(details).toHaveAttribute('open', '');
    await expect(details).toContainText('估算');
    const analysis = contest.locator('.race-line').filter({ hasText: '赛题分析' });
    await tapAfterScrolling(analysis.getByRole('button', { name: '开始', exact: true }));
    await expectConfirmation(page, '启动总控台「审题」');
    await confirm.getByRole('button', { name: '取消', exact: true }).tap();
    await expect(confirm).toBeHidden();
    await expectNoHorizontalOverflow(page, overflowScopes);

    await tapAfterScrolling(contest.getByRole('button', { name: '暂停推进', exact: true }));
    await expect(hero).toContainText('已暂停');
    await tapAfterScrolling(contest.getByRole('button', { name: '恢复推进', exact: true }));
    await expect(hero).toContainText('进行中');
    await tapAfterScrolling(contest.getByRole('button', { name: '退出竞赛', exact: true }));
    await expectConfirmation(page, '此操作不可撤销');
    await expect(confirm.getByRole('button', { name: '退出竞赛', exact: true })).toBeEnabled();
    await confirm.getByRole('button', { name: '取消', exact: true }).tap();
    await expect(confirm).toBeHidden();
    await expect(heading).toBeVisible();
    expect(posted).toEqual(['save', 'pause', 'resume']);
    await back.tap();
    await expect(contest).toBeHidden();
    await expect(dashboard).toBeVisible();
});


test('forecast evidence: confirm replay, cancel and verify at 390px', async ({page}, testInfo)=>{
    test.skip(process.env.MODELTEAM_TEST_RESEARCH!=='1','Local solver environment required');
    await tapAfterScrolling(page.getByRole('button',{name:'编程手',exact:true}));
    const pg=page.getByRole('dialog',{name:'编程手',exact:true});
    if(await pg.locator('#ide').isVisible())await tapAfterScrolling(pg.locator('#ide-experiment'));
    const lab=pg.locator('#pg-research');
    await tapAfterScrolling(lab.locator('summary').first());
    await lab.getByLabel('数据文件').selectOption('inputs/z_forecast.csv');
    await tapAfterScrolling(lab.getByRole('button',{name:'登记独立预测证据',exact:true}));
    await tapAfterScrolling(lab.getByRole('button',{name:'确认登记并联动论文手',exact:true}));
    const replay=lab.getByRole('button',{name:'独立目录复跑并核验',exact:true});
    await tapAfterScrolling(replay);
    const confirm=page.locator('#mt-confirm[open]');
    await expect(confirm).toContainText('普通进程拥有本机用户权限');
    await expectInViewport(confirm);
    await tapAfterScrolling(confirm.locator('#mt-confirm-cancel'));
    await expect(replay).toBeVisible();
    await tapAfterScrolling(replay);
    await tapAfterScrolling(confirm.locator('#mt-confirm-ok'));
    await expect(lab).toContainText('复跑输出逐字节一致',{timeout:15000});
    await expectNoHorizontalOverflow(page,'#pg, #pg-research');
    await page.screenshot({path:testInfo.outputPath('forecast-replay-390px-125.png')});
});
