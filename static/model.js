// Shared workbench feedback. Keep the selected step independent of completion.
window.mtStep = (button, selected, complete) => {
    button.setAttribute('aria-pressed',String(selected));
    if (selected) button.setAttribute('aria-current','step');
    else button.removeAttribute('aria-current');
    button.dataset.complete=String(!!complete);
};
window.mtStatus = (el, tone, message) => {
    if (message!==undefined) el.textContent=message;
    el.className='mt-chip mt-chip-'+tone;
    el.title=el.textContent;
};
window.mtField = (field, error) => {
    const id=field.id+'-error';
    let hint=document.getElementById(id);
    if (!error) {
        field.removeAttribute('aria-invalid');
        field.removeAttribute('aria-errormessage');
        hint?.remove();
        return;
    }
    if (!hint) {
        hint=document.createElement('span');
        hint.id=id;
        hint.className='mt-field-error';
        hint.setAttribute('role','alert');
        const anchor=field.type==='checkbox'?field.closest('label')||field:field;
        anchor.after(hint);
    }
    hint.textContent=error;
    field.setAttribute('aria-invalid','true');
    field.setAttribute('aria-errormessage',id);
};

(() => {
    'use strict';
    window.modelTeam = window.__MODEL_TEAM__ || {
        leader:'claude',modeler:'codex-1',programmer:'codex-2',reviewer:'deepseek',
        members:['codex-1','codex-2','deepseek','claude']
    };
    const leader = window.modelTeam.leader;
    const localTools = !window.modelTeam.programmer.startsWith('deepseek');
    window.modelChannels = Object.assign(Object.create(null), {
        general: '总控台', q1: '第 1 问', q2: '第 2 问', q3: '第 3 问'
    });

    // Protect TeX before the chat renderer interprets escapes and Markdown.
    window.modelMath = text => {
        if (!window.katex) return null;
        const slots = [];
        const prefix = 'MM' + crypto.randomUUID().replaceAll('-', '') + 'X';
        const source = text.replace(/\x60\x60\x60[\s\S]*?\x60\x60\x60|\x60[^\x60\n]*\x60|\\\[[\s\S]+?\\\]|\\\(.+?\\\)|(?<!\\)\$\$[\s\S]+?\$\$|(?<!\\)\$(?![\s$])(?:\\.|[^$\n\\])+?\$/g, part => {
            if (part.charCodeAt(0) === 96 || part.length > 6000 || slots.length >= 80) return part;
            slots.push(part);
            return prefix + slots.length + 'Z';
        });
        if (!slots.length) return null;
        return { source, restore(html) {
            const template = document.createElement('template');
            template.innerHTML = html;
            const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_TEXT);
            const nodes = [];
            while (walker.nextNode()) if (walker.currentNode.data.includes(prefix)) nodes.push(walker.currentNode);
            for (const node of nodes) {
                const fragment = document.createDocumentFragment();
                const parts = node.data.split(new RegExp(prefix + '(\\d+)Z', 'g'));
                parts.forEach((value, i) => {
                    if (!(i % 2)) return fragment.append(value);
                    const raw = slots[Number(value) - 1];
                    const displayMode = raw.startsWith('$$') || raw.startsWith('\\[');
                    const k = raw.startsWith('$') && !displayMode ? 1 : 2;
                    const span = document.createElement('span');
                    try {
                        katex.render(raw.slice(k, -k), span, {displayMode, trust:false, maxSize:12, maxExpand:500, throwOnError:true});
                    } catch {
                        span.textContent = raw;
                    }
                    fragment.append(span);
                });
                node.replaceWith(fragment);
            }
            return template.innerHTML;
        }};
    };

    // Start from escaped plain text, including when a report contains HTML.
    window.typesetModelText = element => {
        const math = window.modelMath(element.textContent);
        if (!math) return;
        element.textContent = math.source;
        element.innerHTML = math.restore(element.innerHTML);
    };

    const stages = [
        ['审题', '请先读建模任务.md 和 inputs/。分解目标、已知数据、约束、单位和评分口径，列出缺失信息与每问交付清单。只审题，不假定缺失数据。'],
        ['建模', '请按题目和数据设计基线与候选模型，统一训练和验证划分，按相同指标小样本试算，输出对比表，列明假设、计算代价、精度、边界失效条件和选型理由。无数据时仅比较理论并注明未试算。形成题目分析报告与术语表，安排独立反例检查。'],
        ['求解', '请核对模型和数据是否齐全。按已确定方案编写可复现代码，先验证最小算例再全量求解，保存结果表、图和复现清单，报告实际运行命令、关键数值、单位和异常。'],
        ['绘图', '请编程手根据本问真实数据与已核验结果，先明确图要说明的结论，再选择互补图型。先检查样本、异常、单位和基线。调用 model_plot.publish 导出彩色、灰度预览、矢量图、绘图数据与来源清单。请建模手独立核对图中数据与口径，不补造缺失值或误差带。'],
        ['复核', '请安排交叉复核：检查推导、样本划分、基线、残差、极端条件及敏感性。让非原作者按原命令独立复现，核对输入版本与输出偏差，逐项复算关键指标，注明可复现证据、未通过项与修复建议，存入 review/。'],
        ['论文', '请按核实过的规则整理 paper/ 下的论文证据大纲，让每一问的结论对应到真实数据、公式、图表和可查来源。证据不足时只列缺口，齐全后起草供人工修订的文本。'],
        ['交付检查', '请盘点现有成果，逐问核对公式与实现、复现命令、数值与单位、图表和引用、匿名要求与当届规则。列出文件位置、验证依据和未完成项，不自动提交。']
    ];
    const bar = document.createElement('section');
    bar.id = 'model-panel';
    bar.innerHTML = '<strong>工作台</strong><div class="mm-actions"><strong>任务阶段</strong><div class="mm-steps"></div></div>'+
        '<div class="mm-files" aria-label="项目文件统计"><div class="mm-counts"></div>'+
        '<div class="mm-file-actions"><button type="button" id="mm-open-folder">打开项目文件夹</button>'+
        '<button type="button" id="mm-refresh-files" class="mm-icon-btn" aria-label="刷新项目文件统计" title="刷新项目文件统计">↻</button>'+
        '<button type="button" id="mm-files-info" class="mm-icon-btn" aria-label="关于项目文件统计" aria-describedby="mm-files-note" title="只统计目录第一层文件，不代表通过验收。请将原始附件放入项目 inputs/，网页上传不会自动复制。提及 DeepSeek 前请脱敏。">ⓘ</button></div>'+
        '<p id="mm-files-state" class="mm-files-state" role="status" hidden></p>'+
        '<span id="mm-files-note" hidden>只统计目录第一层文件，不代表通过验收。请将原始附件放入项目 inputs/，网页上传不会自动复制。提及 DeepSeek 前请脱敏。</span></div>';
    const input = document.getElementById('input');
    input.placeholder = '输入 @'+leader+' 和任务…';
    bar.querySelector('strong').title = '当前总控 @'+leader+' · 编程手 @'+window.modelTeam.programmer;
    const actions = bar.querySelector('.mm-actions');
    const steps = bar.querySelector('.mm-steps');
    const mode = document.createElement('label');
    mode.className = 'mm-mode';
    mode.title = '在 q1 等分题频道点击求解时，要求 Python 脚本、CSV 和独立校验脚本。MATLAB 或自定义流程请取消勾选。';
    mode.innerHTML = '<input type="checkbox" checked> Python 复现';
    actions.after(mode);
    const useRunner = mode.querySelector('input');
    if (!localTools) {
        useRunner.checked = false;
        useRunner.disabled = true;
        mode.title = '没有可执行本地代码的席位。请在编程手面板查看复跑命令。';
    }
    const stageHints = {
        '审题': ['通读题面与 inputs/ 下的附件，拆出每问目标', '目标拆解、缺失信息、交付清单', '总控汇总，建模手接手'],
        '建模': ['设计基线与候选模型，统一验证口径', '模型对比表、假设与符号表', '总控确认，编程手实现'],
        '求解': ['按已定方案写可复现代码并运行', '结果表、运行记录、复现清单', '建模手核算，复核手复现'],
        '绘图': ['依据已核验结果选图并导出', '彩色与灰度预览、矢量图、绘图数据', '建模手核对口径'],
        '复核': ['交叉检查推导、数据划分与极端情况', '复核意见、未通过项与修复建议', '总控决定返工或通过'],
        '论文': ['按已核实的证据整理论文章节', '证据大纲与章节草稿', '论文手工作台与人工确认'],
        '交付检查': ['盘点成果并逐问核对交付要求', '文件位置、验证依据、未完成项', '你确认后提交']
    };
    // 任务卡：点任务阶段先看要点，再决定填入输入框还是直接发送。
    const card = document.createElement('dialog');
    card.id = 'mm-task-card';
    card.setAttribute('aria-labelledby', 'mm-tc-title');
    card.innerHTML =
        '<div class="tc-head"><strong id="mm-tc-title"></strong><span class="mt-chip mt-chip-info" id="mm-tc-scope"></span></div>' +
        '<div class="tc-body"><p class="tc-lead">完整指令已按当前频道写好。可以先填入输入框修改，也可以直接发送。</p>' +
        '<ul class="tc-points"><li><b>做什么</b><span id="mm-tc-do"></span></li><li><b>产出什么</b><span id="mm-tc-out"></span></li>' +
        '<li><b>交给谁</b><span id="mm-tc-to"></span></li></ul><p class="tc-note" id="mm-tc-note" hidden>发送会替换输入框里尚未发出的草稿。</p>' +
        '<details class="tc-full"><summary>查看完整指令</summary><pre class="tc-command" id="mm-tc-command"></pre></details></div>' +
        '<div class="tc-foot"><button type="button" data-act="cancel">取消</button><button type="button" data-act="fill">填入输入框</button>' +
        '<button type="button" data-act="send" class="tc-primary">直接发送</button></div>';
    document.body.append(card);
    const tc = id => card.querySelector('#mm-tc-' + id);
    let pendingText = '';
    const closeCard = () => { if (typeof card.close === 'function') card.close(); else card.removeAttribute('open'); };
    const putDraft = text => {
        input.value = text;
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.focus();
    };
    card.addEventListener('click', event => {
        const act = event.target.closest('button[data-act]');
        if (!act) return;
        if (act.dataset.act === 'cancel') { closeCard(); return; }
        putDraft(pendingText);
        closeCard();
        if (act.dataset.act === 'send' && typeof window.sendMessage === 'function') window.sendMessage();
    });
    async function openTaskCard(label, task) {
        const ch = window.activeChannel || 'general';
        const scope = window.modelChannels[ch] || ch;
        if (window.modelReviewWarning && !await window.modelReviewWarning(ch, label)) return;
        const run = label==='求解' && useRunner.checked && /^q[1-9][0-9]{0,2}$/.test(ch);
        pendingText = '@'+leader+' 【' + scope + ' · ' + label + '】' +
            (run ? '【Python复现】请编程手使用已安装的外部工具 solver.py 执行本问（勿在项目里创建它），保留 src/'+ch+'_solve.py 与 src/'+ch+'_check.py，提交实际运行记录、CSV、复现清单。建模手独立核算，核对单位和极端情况。' : '') +
            (ch === 'general' ? '' : '只处理本频道问题，产物前缀用 ' + ch + '_。') + task + " 最终汇总请以【阶段汇总】开头，列出证据相对路径及未验证项。";
        const [todo, output, handoff] = stageHints[label] || ['', '', ''];
        tc('title').textContent = label;
        tc('scope').textContent = scope;
        tc('do').textContent = todo;
        tc('out').textContent = output;
        tc('to').textContent = handoff;
        tc('command').textContent = pendingText;
        tc('note').hidden = !input.value.trim();
        card.querySelector('details').open = false;
        if (card.open) closeCard();
        if (typeof card.showModal === 'function') card.showModal(); else card.setAttribute('open', '');
    }
    for (const [label, task] of stages) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.textContent = label;
        btn.dataset.stage = label;
        btn.title = '查看本阶段要点与指令';
        btn.onclick = () => openTaskCard(label, task);
        steps.append(btn);
    }
    function showMode() {
        mode.hidden = !/^q[1-9][0-9]{0,2}$/.test(window.activeChannel || '');
    }
    showMode();
    new MutationObserver(() => { showMode(); refresh(); refreshStageState(); }).observe(document.getElementById('channel-tabs'),{childList:true});
    const names = {inputs:'题目', src:'代码', results:'结果', figures:'图表', review:'复核', paper:'论文'};
    const counts = bar.querySelector('.mm-counts');
    const countCells = {};
    for (const [key, label] of Object.entries(names)) {
        const cell = document.createElement('div');
        cell.className = 'mm-count';
        cell.title = label + '目录第一层文件数';
        const value = document.createElement('b');
        value.textContent = '—';
        const name = document.createElement('span');
        name.textContent = label;
        cell.append(value, name);
        counts.append(cell);
        countCells[key] = cell;
    }
    const filesState = bar.querySelector('#mm-files-state');
    const filesRefresh = bar.querySelector('#mm-refresh-files');
    const openFolder = bar.querySelector('#mm-open-folder');
    const showFilesState = text => {
        filesState.textContent = text || '';
        filesState.hidden = !text;
    };
    async function refresh() {
        showFilesState('');
        try {
            const response = await fetch('/api/model-inventory', {headers:{'X-Session-Token':window.__SESSION_TOKEN__}, cache:'no-store'});
            if (!response.ok) throw Error();
            const data = await response.json();
            for (const [key, cell] of Object.entries(countCells)) {
                const value = data[key] ?? '—';
                cell.querySelector('b').textContent = value;
                cell.classList.toggle('has-files', typeof value === 'number' && value > 0);
            }
        } catch {
            for (const cell of Object.values(countCells)) cell.querySelector('b').textContent = '—';
            showFilesState('无法读取文件统计，请检查本地服务。');
        }
    }
    filesRefresh.onclick = async () => {
        filesRefresh.disabled = true;
        try { await refresh(); } finally { filesRefresh.disabled = false; }
    };
    openFolder.onclick = async () => {
        showFilesState('');
        try {
            const response = await fetch('/api/open-path', {
                method: 'POST',
                headers: {'X-Session-Token': window.__SESSION_TOKEN__, 'Content-Type': 'application/json'},
                cache: 'no-store',
                body: JSON.stringify({path: '.'})
            });
            if (!response.ok) {
                let message = '无法打开项目文件夹';
                try {
                    const data = await response.json();
                    if (data && data.error) message = data.error;
                } catch {}
                throw Error(message);
            }
        } catch (error) {
            showFilesState(error.message || '无法打开项目文件夹');
        }
    };
    async function refreshStageState() {
        const channel = window.activeChannel || '';
        const isQuestion = /^q[1-9][0-9]{0,2}$/.test(channel);
        const rows = new Map();
        if (isQuestion) {
            try {
                const response = await fetch('/api/model-board', {headers:{'X-Session-Token':window.__SESSION_TOKEN__}, cache:'no-store'});
                if (!response.ok) throw Error();
                const data = await response.json();
                for (const row of Array.isArray(data.rows) ? data.rows : []) {
                    if (row.channel === channel && stages.some(([label]) => label === row.stage)) rows.set(row.stage, row);
                }
            } catch {}
        }
        let current = '';
        if (isQuestion) {
            current = stages.map(([label]) => label).find(label => {
                const row = rows.get(label);
                return row && row.status !== '已通过';
            }) || '';
        }
        for (const button of steps.querySelectorAll('button')) {
            const label = button.dataset.stage;
            const row = rows.get(label);
            const done = !!row && row.status === '已通过';
            button.dataset.stageState = done ? 'done' : (label === current ? 'current' : 'upcoming');
            if (isQuestion && label === current) button.setAttribute('aria-current', 'step');
            else button.removeAttribute('aria-current');
        }
    }
    document.getElementById('channel-bar').after(bar);
    // Keep onboarding outside #messages so it never enters chat history or exports.
    const welcome = document.createElement('div');
    welcome.className = 'mm-welcome';
    const curves = Array.from({length:19}, (_, i) =>
        '<path d="M0 88 C75 88 85 '+(115-i*4)+' 145 '+(60+i*2)+
        ' S222 '+(5+i*6)+' 274 '+(55+i*2)+' S355 '+(108-i*3)+' 420 80"/>').join('');
    welcome.innerHTML =
        '<svg class="mm-start-art" viewBox="0 0 420 132" fill="none" aria-hidden="true">'+
        '<defs><linearGradient id="mm-ink"><stop stop-color="#809aff" stop-opacity="0"/>'+
        '<stop offset=".38" stop-color="#5164de"/><stop offset=".63" stop-color="#7164dc"/>'+
        '<stop offset="1" stop-color="#57b0c7" stop-opacity="0"/></linearGradient></defs>'+
        '<g stroke="url(#mm-ink)" stroke-width="1.15">'+curves+'</g></svg>'+
        '<div class="mm-start">'+
        '<h2>从一个问题开始</h2>'+
        '<p class="mm-start-lead">粘贴题目，或先写一句你想解决的问题，让团队一起推导与验证。</p>'+
        '<label class="mm-start-label" for="mm-start-problem">题目或你想解决的问题</label>'+
        '<textarea id="mm-start-problem" rows="3" placeholder="把题目粘贴到这里，或先写一句你想解决的问题…" aria-describedby="mm-start-hint mm-start-error"></textarea>'+
        '<p id="mm-start-error" class="mm-start-error" role="alert" hidden></p>'+
        '<div class="mm-start-actions">'+
        '<button type="button" id="mm-start-send" class="mm-start-primary">让团队开始审题</button>'+
        '<button type="button" id="mm-start-open">打开建模手</button>'+
        '<button type="button" id="mm-start-example">看示例</button>'+
        '</div>'+
        '<p id="mm-start-hint" class="mt-hint">发送后会 @ 总控，由它分派给团队。</p>'+
        '<p class="mm-start-draft-row"><button type="button" id="mm-start-draft" class="mm-start-link">或者先生成审题草稿</button></p>'+
        '</div>';
    const startProblem = welcome.querySelector('#mm-start-problem');
    const startSend = welcome.querySelector('#mm-start-send');
    const startError = welcome.querySelector('#mm-start-error');
    const startExample = welcome.querySelector('#mm-start-example');
    const startDraft = welcome.querySelector('#mm-start-draft');
    const startOpen = welcome.querySelector('#mm-start-open');
    const exampleProblem = '某地区提供了近三年的逐日用电量、节假日标记和气温记录。\n请建立短期电力负荷预测模型，比较至少两种基线，并预测未来 14 天的负荷及不确定性。\n说明数据清洗、特征构造与验证方式，输出预测表并绘制预测与误差图。';
    const clearStartError = () => {
        startError.hidden = true;
        startError.textContent = '';
        startProblem.removeAttribute('aria-invalid');
    };
    const autoGrowStart = () => {
        startProblem.style.height = 'auto';
        startProblem.style.height = Math.min(Math.max(startProblem.scrollHeight || 92, 92), 220) + 'px';
    };
    startProblem.addEventListener('input', () => {
        clearStartError();
        autoGrowStart();
    });
    startExample.onclick = () => {
        startProblem.value = exampleProblem;
        clearStartError();
        autoGrowStart();
        startProblem.focus();
    };
    startSend.onclick = () => {
        const text = startProblem.value.trim();
        if (!text) {
            startError.textContent = '请先粘贴题目或写下你想解决的问题。';
            startError.hidden = false;
            startProblem.setAttribute('aria-invalid', 'true');
            startProblem.focus();
            return;
        }
        input.value = text;
        input.dispatchEvent(new Event('input', {bubbles: true}));
        if (typeof window.sendMessage === 'function') window.sendMessage();
        startProblem.value = '';
        startProblem.style.height = '';
        clearStartError();
        input.focus();
    };
    startOpen.onclick = () => {
        const button = document.getElementById('md-open');
        if (button) button.click();
    };
    startDraft.onclick = () => actions.querySelector('button').click();
    document.getElementById('messages').after(welcome);
    const logo = document.querySelector('.header-logo');
    logo.src = '/static/studio.svg';
    logo.alt = 'ModelTeam Studio';
    document.documentElement.lang = 'zh-CN';
    document.getElementById('send').textContent = '发送';
    document.getElementById('clear-chat-btn').textContent = '清空对话';
    document.querySelector('.input-hint').textContent = 'Enter 发送　·　Shift + Enter 换行　·　@ 提及队员　·　拖放或粘贴文件';

    refresh();
    setTimeout(refreshStageState, 0);
    setInterval(() => { if (!document.hidden) { refresh(); refreshStageState(); } }, 30000);
})();
