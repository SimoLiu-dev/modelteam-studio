(() => {
    'use strict';
    // 「设置 → 高级功能」：控制上游面板（任务看板 / 协作规则 / 置顶消息 / 结构化会话）的显示。
    // 默认隐藏，偏好保存在本机 localStorage，不影响服务端设置。
    const KEY = 'mt-advanced';
    const apply = on => document.body.classList.toggle('show-advanced', !!on);
    let saved = false;
    try { saved = localStorage.getItem(KEY) === 'on'; } catch {}
    apply(saved);
    const select = document.getElementById('setting-advanced');
    if (select) {
        select.value = saved ? 'on' : 'off';
        select.addEventListener('change', () => {
            const on = select.value === 'on';
            try { localStorage.setItem(KEY, on ? 'on' : 'off'); } catch {}
            apply(on);
        });
    }
})();

(() => {
    'use strict';
    let toastEl = null;
    let toastTimer = 0;
    window.mtToast = function(message, kind = 'info') {
        if (!toastEl) {
            toastEl = document.createElement('div');
            toastEl.className = 'mt-toast';
            toastEl.setAttribute('role', 'status');
            toastEl.setAttribute('aria-live', 'polite');
            toastEl.setAttribute('aria-atomic', 'true');
            document.body.append(toastEl);
        }
        const host = [...document.querySelectorAll('dialog[open]')].at(-1) || document.body;
        if (toastEl.parentNode !== host) host.append(toastEl);
        const type = kind === 'ok' || kind === 'success' ? 'ok' : kind === 'error' || kind === 'danger' ? 'error' : 'info';
        toastEl.className = 'mt-toast mt-toast-' + type;
        toastEl.textContent = message;
        toastEl.hidden = false;
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => { if (toastEl) toastEl.hidden = true; }, 3000);
    };

    window.mtBusy = (button, text='正在加载…') => {
        if (!button) return () => {};
        const label = [...button.childNodes], disabled = button.disabled;
        button.disabled = true;
        button.setAttribute('aria-busy','true');
        button.textContent = text;
        return () => {
            button.removeAttribute('aria-busy');
            button.disabled = disabled;
            button.replaceChildren(...label);
        };
    };
    window.mtSend = payload => {
        try {
            if (window.ws?.readyState !== 1) throw Error();
            window.ws.send(JSON.stringify(payload));
            return true;
        } catch {
            window.mtToast('连接已断开，请重新连接后再试。','error');
            return false;
        }
    };
    let activeResolve = null;
    document.addEventListener('keydown', event => {
        if (!activeResolve) return;
        event.stopImmediatePropagation();
        if (event.key==='Escape') {
            event.preventDefault();
            activeResolve(false);
        }
    },true);
    window.mtConfirm = function(message, options = {}) {
        return new Promise(resolve => {
            if (activeResolve) activeResolve(false);
            const title = options.title || '请确认';
            const cancelLabel = options.cancelLabel || '取消';
            const confirmLabel = options.confirmLabel || '确认';
            let dialog = document.getElementById('mt-confirm');
            if (!dialog) {
                dialog = document.createElement('dialog');
                dialog.id = 'mt-confirm';
                dialog.className = 'mt-confirm';
                dialog.setAttribute('role', 'alertdialog');
                dialog.setAttribute('aria-labelledby', 'mt-confirm-title');
                dialog.setAttribute('aria-describedby', 'mt-confirm-message');
                dialog.innerHTML =
                    '<h2 id="mt-confirm-title"></h2><p id="mt-confirm-message"></p>' +
                    '<div class="mt-confirm-actions"><button type="button" id="mt-confirm-cancel"></button>' +
                    '<button type="button" id="mt-confirm-ok" class="mt-confirm-ok"></button></div>';
                document.body.append(dialog);
            }
            dialog.querySelector('#mt-confirm-title').textContent = title;
            dialog.querySelector('#mt-confirm-message').textContent = message;
            const cancel = dialog.querySelector('#mt-confirm-cancel');
            const ok = dialog.querySelector('#mt-confirm-ok');
            cancel.textContent = cancelLabel;
            ok.textContent = confirmLabel;
            ok.classList.toggle('mt-confirm-ok-danger', options.danger !== false);
            let done = false;
            const finish = value => {
                if (done) return;
                done = true;
                activeResolve = null;
                dialog.removeEventListener('cancel', onCancel);
                dialog.removeEventListener('close', onClose);
                if (dialog.open) {
                    if (typeof dialog.close === 'function') dialog.close();
                    else dialog.removeAttribute('open');
                }
                resolve(value);
            };
            const onCancel = event => { event.preventDefault(); finish(false); };
            const onClose = () => { if (!dialog.open) finish(false); };
            dialog.addEventListener('cancel', onCancel);
            dialog.addEventListener('close', onClose);
            cancel.onclick = () => finish(false);
            ok.onclick = () => finish(true);
            activeResolve = finish;
            if (typeof dialog.showModal === 'function') dialog.showModal();
            else dialog.setAttribute('open', '');
            cancel.focus();
        });
    };
})();

(() => {
    'use strict';
    const root = document.documentElement;
    const media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
    const normalizeTheme = value => ['light', 'dark', 'system'].includes(value) ? value : 'system';
    const normalizeZoom = value => ['100', '110', '125'].includes(String(value)) ? String(value) : '100';
    const resolved = theme => theme === 'dark' || (theme === 'system' && media && media.matches) ? 'dark' : 'light';
    const applyTheme = theme => {
        const dark = resolved(theme) === 'dark';
        root.dataset.theme = dark ? 'dark' : 'light';
        if (typeof window.mtApplyEditorTheme === 'function') window.mtApplyEditorTheme(dark);
    };
    const applyZoom = zoom => { root.dataset.zoom = normalizeZoom(zoom); };
    let theme = normalizeTheme(localStorage.getItem('mt-theme') || 'system');
    let zoom = normalizeZoom(localStorage.getItem('mt-zoom') || '100');
    applyTheme(theme);
    applyZoom(zoom);

    const themeSelect = document.getElementById('setting-theme');
    const zoomSelect = document.getElementById('setting-zoom');
    if (themeSelect) {
        themeSelect.value = theme;
        themeSelect.addEventListener('change', () => {
            theme = normalizeTheme(themeSelect.value);
            try { localStorage.setItem('mt-theme', theme); } catch {}
            applyTheme(theme);
        });
    }
    if (zoomSelect) {
        zoomSelect.value = zoom;
        zoomSelect.addEventListener('change', () => {
            zoom = normalizeZoom(zoomSelect.value);
            try { localStorage.setItem('mt-zoom', zoom); } catch {}
            applyZoom(zoom);
        });
    }
    if (media) {
        const onChange = () => { if (theme === 'system') applyTheme(theme); };
        if (media.addEventListener) media.addEventListener('change', onChange);
        else if (media.addListener) media.addListener(onChange);
    }
    window.mtSetTheme = value => {
        theme = normalizeTheme(value);
        try { localStorage.setItem('mt-theme', theme); } catch {}
        if (themeSelect) themeSelect.value = theme;
        applyTheme(theme);
        return root.dataset.theme;
    };
    window.mtToggleTheme = () => window.mtSetTheme(root.dataset.theme === 'dark' ? 'light' : 'dark');
})();

(() => {
    'use strict';
    let dialog = null;
    let input = null;
    let list = null;
    let filtered = [];
    let active = 0;
    const click = selector => { const el = document.querySelector(selector); if (el) el.click(); };
    const enableAdvanced = () => {
        const select = document.getElementById('setting-advanced');
        if (select && select.value !== 'on') {
            select.value = 'on';
            select.dispatchEvent(new Event('change', { bubbles: true }));
        }
    };
    const commands = [
        { label: '打开建模手', hint: '工作台', run: () => click('#md-open') },
        { label: '打开编程手', hint: '工作台', run: () => click('#pg-open') },
        { label: '打开论文手', hint: '工作台', run: () => click('#pw-open') },
        { label: '本地知识库', hint: '导入文档 · 检索原文', run: () => click('#kb-open') },
        { label: '进度与复核', hint: '查看阶段状态', run: () => click('#mm-open') },
        { label: '项目驾驶舱', hint: '协作看板', run: () => click('#co-open') },
        { label: '竞赛模式', hint: '查看或启动竞赛计划', run: () => { if (typeof window.openContest === 'function') window.openContest(); } },
        { label: '新建任务', hint: '任务看板', run: () => {
            enableAdvanced();
            const panel = document.getElementById('jobs-panel');
            if (panel && panel.classList.contains('hidden') && typeof window.toggleJobsPanel === 'function') window.toggleJobsPanel();
            if (typeof window.showCreateJob === 'function') window.showCreateJob();
        } },
        { label: '新建规则', hint: '协作规则', run: () => {
            enableAdvanced();
            const panel = document.getElementById('rules-panel');
            if (panel && panel.classList.contains('hidden') && typeof window.toggleRulesPanel === 'function') window.toggleRulesPanel();
            if (typeof window.showCreateRule === 'function') window.showCreateRule();
        } },
        { label: '打开帮助', hint: '快捷键与使用说明', run: () => {
            if (typeof window.toggleHelp === 'function') window.toggleHelp();
            else click('#help-btn');
        } },
        { label: '切换高级功能', hint: '任务看板、协作规则、置顶与会话面板', run: () => {
            const select = document.getElementById('setting-advanced');
            if (select) {
                select.value = select.value === 'on' ? 'off' : 'on';
                select.dispatchEvent(new Event('change', { bubbles: true }));
            }
        } },
        { label: '切换深色模式', hint: '浅色 / 深色', run: () => { if (typeof window.mtToggleTheme === 'function') window.mtToggleTheme(); } }
    ];
    const close = () => {
        if (!dialog) return;
        if (dialog.open && typeof dialog.close === 'function') dialog.close();
        else dialog.removeAttribute('open');
    };
    const execute = index => {
        const command = filtered[index];
        if (!command) return;
        close();
        setTimeout(() => { try { command.run(); } catch (error) { console.error(error); } }, 0);
    };
    const render = () => {
        if (!list) return;
        list.replaceChildren();
        filtered.forEach((command, index) => {
            const item = document.createElement('button');
            item.type = 'button';
            item.className = 'mt-palette-item' + (index === active ? ' active' : '');
            item.id = 'mt-palette-item-' + index;
            item.setAttribute('role', 'option');
            item.setAttribute('aria-selected', String(index === active));
            const label = document.createElement('span');
            label.textContent = command.label;
            const hint = document.createElement('small');
            hint.textContent = command.hint;
            item.append(label, hint);
            item.onclick = () => execute(index);
            list.append(item);
        });
        if (!filtered.length) {
            const empty = document.createElement('p');
            empty.className = 'mt-palette-empty';
            empty.textContent = '没有匹配的命令';
            list.append(empty);
        }
        if (input) input.setAttribute('aria-activedescendant', filtered.length ? 'mt-palette-item-' + active : '');
    };
    const filter = () => {
        const query = (input?.value || '').trim().toLowerCase();
        filtered = commands.filter(command => !query || (command.label + ' ' + command.hint).toLowerCase().includes(query));
        active = 0;
        render();
    };
    const ensure = () => {
        if (dialog) return;
        dialog = document.createElement('dialog');
        dialog.id = 'mt-palette';
        dialog.className = 'mt-palette';
        dialog.setAttribute('aria-label', '命令面板');
        dialog.innerHTML =
            '<input id="mt-palette-input" type="text" role="combobox" aria-autocomplete="list" aria-expanded="true" ' +
            'aria-controls="mt-palette-list" placeholder="输入命令…" autocomplete="off">' +
            '<div id="mt-palette-list" role="listbox" aria-label="命令"></div>' +
            '<div class="mt-palette-hint">↑↓ 选择　Enter 执行　Esc 关闭　Ctrl/⌘ K 打开</div>';
        document.body.append(dialog);
        input = dialog.querySelector('#mt-palette-input');
        list = dialog.querySelector('#mt-palette-list');
        input.addEventListener('input', filter);
        input.addEventListener('keydown', event => {
            if (event.key === 'ArrowDown') {
                event.preventDefault();
                if (filtered.length) active = (active + 1) % filtered.length;
                render();
            } else if (event.key === 'ArrowUp') {
                event.preventDefault();
                if (filtered.length) active = (active - 1 + filtered.length) % filtered.length;
                render();
            } else if (event.key === 'Enter') {
                event.preventDefault();
                execute(active);
            } else if (event.key === 'Escape') {
                event.preventDefault();
                close();
            }
        });
        dialog.addEventListener('click', event => { if (event.target === dialog) close(); });
    };
    const open = () => {
        ensure();
        input.value = '';
        filter();
        if (typeof dialog.showModal === 'function' && !dialog.open) dialog.showModal();
        else dialog.setAttribute('open', '');
        input.focus();
        input.select();
    };
    window.mtOpenPalette = open;
    document.addEventListener('keydown', event => {
        if (event.key.toLowerCase() === 'k' && (event.ctrlKey || event.metaKey) && !event.altKey) {
            event.preventDefault();
            open();
        }
    });
})();

(() => {
    'use strict';
    if (!document.body.hasAttribute('data-model-room')) return;
    const KEY = 'mt-onboarded';
    const steps = [
        { target: '#mm-start-problem', title: '粘贴题目', text: '把题目或你想解决的问题贴到这里，点“让团队开始审题”。', side: 'left' },
        { target: '#md-open', title: '打开工作台', text: '需要细看时，打开建模手、编程手或论文手。', side: 'right' },
        { target: '#mm-open', title: '看进度与复核', text: '从“进度与复核”查看阶段状态、确认或返工。', side: 'right' }
    ];
    let tip = null;
    let index = 0;
    const eligible = () => {
        try { if (localStorage.getItem(KEY)) return false; } catch { return false; }
        if (document.body.classList.contains('show-advanced')) return false;
        const advanced = document.getElementById('setting-advanced');
        return !advanced || advanced.value !== 'on';
    };
    if (!eligible()) return;
    const finish = () => {
        try { localStorage.setItem(KEY, '1'); } catch {}
        window.removeEventListener('resize', position);
        document.removeEventListener('keydown', onKey);
        if (tip) tip.remove();
        tip = null;
    };
    const visibleTarget = step => {
        const el = document.querySelector(step.target);
        if (!el) return null;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 ? el : null;
    };
    const nextVisible = start => {
        for (let i = start; i < steps.length; i++) {
            const el = visibleTarget(steps[i]);
            if (el) return { index: i, el };
        }
        return null;
    };
    const position = () => {
        if (!tip) return;
        const item = nextVisible(index);
        if (!item) { finish(); return; }
        const rect = item.el.getBoundingClientRect();
        const width = tip.offsetWidth;
        const height = tip.offsetHeight;
        const margin = 8;
        const roomLeft = rect.left - width - 12;
        const roomRight = rect.right + 12;
        const below = rect.bottom + 12;
        const above = rect.top - height - 12;
        const options = steps[index].side === 'left'
            ? [['left', roomLeft, rect.top], ['above', (rect.left + rect.right - width) / 2, above], ['below', (rect.left + rect.right - width) / 2, below], ['right', roomRight, rect.top]]
            : [['right', roomRight, rect.top], ['left', roomLeft, rect.top], ['below', (rect.left + rect.right - width) / 2, below], ['above', (rect.left + rect.right - width) / 2, above]];
        let chosen = null;
        for (const [side, left, top] of options) {
            if (left >= margin && left + width <= window.innerWidth - margin && top >= margin && top + height <= window.innerHeight - margin) {
                chosen = { left, top };
                break;
            }
        }
        if (!chosen) {
            chosen = {
                left: Math.min(Math.max(margin, rect.left), Math.max(margin, window.innerWidth - width - margin)),
                top: Math.max(margin, Math.min(above, window.innerHeight - height - margin))
            };
        }
        tip.style.left = chosen.left + 'px';
        tip.style.top = chosen.top + 'px';
    };
    const show = start => {
        const item = nextVisible(start);
        if (!item) { finish(); return; }
        index = item.index;
        if (tip) tip.remove();
        tip = document.createElement('div');
        tip.className = 'mt-onboarding-tip';
        tip.setAttribute('role', 'dialog');
        tip.setAttribute('aria-label', '上手引导');
        tip.innerHTML = '<strong></strong><p></p><div class="mt-onboarding-actions"><button type="button" data-next></button><button type="button" data-skip>跳过</button></div>';
        tip.querySelector('strong').textContent = '第 ' + (index + 1) + ' 步，共 ' + steps.length + ' 步 · ' + steps[index].title;
        tip.querySelector('p').textContent = steps[index].text;
        const next = tip.querySelector('[data-next]');
        next.textContent = index === steps.length - 1 ? '完成' : '下一步';
        next.onclick = () => { if (index === steps.length - 1) finish(); else show(index + 1); };
        tip.querySelector('[data-skip]').onclick = finish;
        document.body.append(tip);
        position();
    };
    function onKey(event) { if (event.key === 'Escape' && tip) finish(); }
    window.addEventListener('resize', position);
    document.addEventListener('keydown', onKey);
    setTimeout(() => { if (eligible()) show(0); }, 900);
})();
