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
        const type = kind === 'ok' || kind === 'success' ? 'ok' : kind === 'error' || kind === 'danger' ? 'error' : 'info';
        toastEl.className = 'mt-toast mt-toast-' + type;
        toastEl.textContent = message;
        toastEl.hidden = false;
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => { if (toastEl) toastEl.hidden = true; }, 3000);
    };

    let activeResolve = null;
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
            const onClose = () => finish(false);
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
