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
