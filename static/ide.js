// Code workspace inside the programmer dialog. Buffers stay local until Save.
window.codeWorkspace = function (box, question) {
    'use strict';
    if (!window.ace) return;
    const $ = id => box.querySelector('#ide-' + id);
    const paths = {
        files:'M6 6v15h14V6z M3 17V3h13 M10 11h6 M10 15h5',
        search:'M18 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
        lab:'M9 3h6 M10 3v7L4 20q0 1 1 1h14q1 0 1-1l-6-10V3 M8 14h8',
        chat:'M21 4H3v13h4v4l5-4h9z M8 9h8 M8 12h5',
        save:'M4 3h13l4 4v14H3V3z M8 3v6h8V3 M8 21v-8h8v8',
        spark:'M10 4Q10 13 2 13Q10 13 10 22Q10 13 18 13Q10 13 10 4 M18 2v6 M15 5h6',
        code:'M7 6l-5 6 5 6 M17 6l5 6-5 6 M14 3l-4 18',
        refresh:'M20 10a8 8 0 1 0-1 7 M20 4v6h-6',
        new:'M5 3h9l5 5v13H5z M12 10v7 M8.5 13.5h7'
    };
    const icon = key => '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round"><path d="'+paths[key]+'"/></svg>';
    const tool = (key, label) => '<button id="ide-'+key+'" aria-label="'+label+'" title="'+label+'">'+icon(key)+'</button>';
    const el = (parent, tag, text, cls='') => {
        const node=document.createElement(tag);
        node.className=cls;
        node.textContent=text;
        parent.append(node);
        return node;
    };
    box.classList.add('ide-host');
    question.insertAdjacentHTML('afterend',
        '<div id="ide-modes"><button id="ide-code">'+icon('code')+'代码编辑</button><button id="ide-experiment">'+icon('lab')+'实验与绘图</button></div>');
    box.insertAdjacentHTML('beforeend',`
    <div id="ide" hidden>
      <div class="ide-body">
        <div class="ide-rail">
          ${tool('files','资源管理器 · Ctrl+B')}${tool('search','在文件中查找 · Ctrl+F')}
          ${tool('lab','实验与绘图')}${tool('chat','GPT 助手')}
        </div>
        <div id="ide-explorer">
          <div class="ide-heading">资源管理器 <span></span>${tool('new','新建脚本')}${tool('refresh','刷新文件树')}</div>
          <div class="ide-project">⌄　当前项目</div>
          <form id="ide-create" hidden><input aria-label="src 下的新脚本名" maxlength="99"><button>新建</button></form>
          <div id="ide-tree"></div>
        </div>
        <div class="ide-center">
          <div class="ide-row"><div id="ide-tabs"></div><button id="ide-reload" title="重新读取当前文件的磁盘版本">重新载入</button>${tool('save','保存 · Ctrl+S')}</div>
          <div class="ide-row ide-crumb"><span id="ide-path"></span>
            <button id="ide-complete" title="在光标处请求 GPT 补全 · Alt+Enter">${icon('spark')}GPT 补全</button>
          </div>
          <div id="ide-paper">
            <div id="ide-editor"></div>
            <div id="ide-hints" role="listbox" hidden></div>
            <div id="ide-empty"><div>${icon('code')}<p>打开项目脚本，或新建文件开始编程</p><button id="ide-first">新建脚本</button></div></div>
          </div>
          <div id="ide-notice" role="status" hidden></div>
          <div class="ide-help"><span>Ctrl + Space　智能提示</span><span>Tab　采纳</span><span>Alt + Enter　GPT 补全</span></div>
        </div>
        <div id="ide-assistant">
          <div class="ide-heading">${icon('spark')}GPT 助手<span></span><button id="ide-clear">清空</button><button id="ide-hide" aria-label="收起 GPT">×</button></div>
          <div id="ide-feed" role="log">
            <div class="ide-intro">
              <div class="ide-title">一起检查这段代码</div>
              选中代码可以针对细节提问，或让 GPT 推荐改法。修改会先展示预览。
              <button id="ide-explain">解释这段代码 <span>↗</span></button>
              <button id="ide-review">检查数据泄漏和复现性 <span>↗</span></button>
              <button id="ide-speed">推荐提速方案 <span>↗</span></button>
            </div>
          </div>
          <div id="ide-pending" role="status" hidden>GPT 正在分析…</div>
          <div class="ide-compose">
            <label><input type="checkbox" id="ide-context"> <span id="ide-scope"></span></label>
            <textarea id="ide-question" maxlength="2000" rows="3" placeholder="向 GPT 提问，Enter 发送" aria-label="向 GPT 提问"></textarea>
            <div class="ide-row"><button id="ide-recommend">代码推荐</button><button id="ide-send">发送 ↑</button></div>
          </div>
          <div id="ide-disclaimer">通过本机 Codex 发送问题、近期问答及勾选的代码。请勿发送密钥或敏感数据。</div>
        </div>
      </div>
      <div class="ide-status"><span id="ide-state"></span><span id="ide-pos"></span><span>UTF-8</span><span id="ide-lang"></span><span id="ide-cli"></span></div>
    </div>`);
    const root=box.querySelector('#ide');
    const tabs=new Map(), kinds={py:'python',m:'matlab',r:'r',jl:'julia',json:'json'};
    const mode=name=>kinds[name.split('.').pop().toLowerCase()] || 'text';
    const base=name=>name.split('/').pop();
    const fileKey=name=>name.toLowerCase();
    const narrow=matchMedia('(max-width: 860px)');
    let current, listed=[], editor, pending=false, generation=0, history=[], timer;
    const dirty=t=>t.session.getValue()!==t.saved;
    let attachScripts=true;
    $('context').onchange=()=>{ if(current?.editable) attachScripts=$('context').checked; };
    const hasChanges=()=>Array.from(tabs.values()).some(t=>dirty(t)||t.saving);
    window.addEventListener('beforeunload',e=>{
        if (hasChanges()) { e.preventDefault(); e.returnValue=''; }
    });
    function notice(msg='',bad=false) {
        clearTimeout(timer);
        $('notice').hidden=!msg;
        $('notice').classList.toggle('warning',bad);
        $('notice').textContent=msg;
        if (!bad && msg) timer=setTimeout(()=>notice(),3600);
    }
    async function api(service,body) {
        const response=await fetch('/api/code/'+service,{method:'POST',cache:'no-store',
            headers:{'X-Session-Token':window.__SESSION_TOKEN__,'Content-Type':'application/json'},
            body:JSON.stringify(body)});
        const data=await response.json();
        if (!response.ok) throw Error(data.detail || data.error || '请求失败');
        return data;
    }
    function pane(key,visible) {
        $(key).hidden=!visible;
        $(key==='explorer'?'files':'chat').setAttribute('aria-pressed',String(visible));
        if (visible && narrow.matches) pane(key==='explorer'?'assistant':'explorer',false);
    }
    $('files').onclick=()=>pane('explorer',$('explorer').hidden);
    $('chat').onclick=()=>pane('assistant',$('assistant').hidden);
    $('hide').onclick=()=>pane('assistant',false);
    $('search').onclick=()=>{ if(current) {editor.focus(); editor.execCommand('find');} };
    function scope() {
        const selected=current && !editor.selection.isEmpty();
        $('scope').textContent=!current?'仅发送问题':(selected?'附带选区 · ':'附带光标附近代码 · ')+base(current.name);
        $('context').disabled=!current;
        $('complete').disabled=pending || !current?.editable || selected;
        for(const key of ['recommend','explain','review','speed']) $(key).disabled=pending || !current;
        $('pos').textContent=current?'行 '+(editor.getCursorPosition().row+1)+'，列 '+(editor.getCursorPosition().column+1):'';
    }
    function status() {
        for (const t of tabs.values()) {
            t.close.textContent=t.saving?'…':dirty(t)?'●':'×';
            t.close.disabled=!!t.saving;
        }
        $('save').disabled=!current?.editable || current.saving;
        $('reload').disabled=!current || !!current.saving;
        $('state').textContent=!current?'就绪':!current.editable?'只读':current.saving?'保存中':dirty(current)?'● 未保存':!current.revision?'新文件':'已保存';
        $('lang').textContent=current?mode(current.name).toUpperCase():'';
        scope();
    }
    function activate(t) {
        generation++;
        current=t;
        hideHints();
        notice();
        $('empty').hidden=!!t;
        $('editor').hidden=!t;
        $('path').textContent=t?t.name.replace('/','  ›  ')+(t.editable?'':'　只读'):'';
        $('context').checked=!!t?.editable && attachScripts;
        if (t) {
            editor.setSession(t.session);
            editor.setReadOnly(!t.editable);
            editor.resize();
            editor.focus();
            t.tab.scrollIntoView({block:'nearest',inline:'nearest'});
            if (narrow.matches) pane('explorer',false);
        }
        for (const item of tabs.values()) item.tab.classList.toggle('selected',item===t);
        for (const item of $('tree').querySelectorAll('button')) item.classList.toggle('selected',item.dataset.file===t?.name);
        status();
    }
    function addTab(name,{text='',editable=true,revision=null}={}) {
        const key=fileKey(name);
        if (tabs.has(key)) return activate(tabs.get(key));
        const session=ace.createEditSession(text);
        session.setUseWorker(false);
        session.setMode('ace/mode/'+mode(name));
        session.setTabSize(4);
        session.setUseSoftTabs(true);
        const tab=el($('tabs'),'div','','ide-tab');
        const button=el(tab,'button',base(name),'ide-file '+mode(name));
        button.title=name;
        const close=el(tab,'button','×','ide-x');
        close.setAttribute('aria-label','关闭 '+name);
        const t={name,session,saved:session.getValue(),editable,revision,tab,close,version:0};
        tabs.set(key,t);
        session.on('change',()=>{t.version++;status();});
        button.onclick=()=>activate(t);
        close.onclick=async ()=>{
            if (t.saving || (dirty(t) && !await window.mtConfirm('放弃 '+name+' 未保存的更改？'))) return;
            tabs.delete(key);
            tab.remove();
            if (t===current) {
                if (!tabs.size) editor.setSession(ace.createEditSession(''));
                activate(Array.from(tabs.values()).pop());
            }
            session.destroy();
        };
        activate(t);
    }
    async function openFile(name) {
        const existing=tabs.get(fileKey(name));
        if (existing) return activate(existing);
        const ticket=++generation;
        try {
            const data=await api('files',{action:'read',path:name});
            if (ticket===generation) addTab(name,data);
        } catch(err) {if(ticket===generation) notice(err.message,true);}
    }
    function renderTree() {
        const tree=$('tree');
        const expanded=new Set(Array.from(tree.querySelectorAll('details[open]'),d=>d.dataset.dir));
        tree.replaceChildren();
        const folders=['src','inputs','results','figures','review','paper'];
        for(const name of listed) {
            const dir=name.includes('/')?name.split('/')[0]:'';
            if (!folders.includes(dir)) folders.push(dir);
        }
        for(const dir of folders) {
            const names=listed.filter(name=>dir?name.startsWith(dir+'/'):!name.includes('/'));
            let parent=tree;
            if (dir) {
                parent=el(tree,'details','');
                parent.dataset.dir=dir;
                parent.open=dir==='src'||expanded.has(dir);
                el(parent,'summary',dir);
                if (!names.length) el(parent,'div','暂无文本文件','ide-muted');
            }
            for(const name of names) {
                const btn=el(parent,'button',base(name),'ide-file '+mode(name));
                btn.dataset.file=name;
                btn.title=name;
                btn.classList.toggle('selected',current?.name===name);
                btn.onclick=()=>openFile(name);
            }
        }
    }
    function openQuestion() {
        const q=question.value||'q1';
        const file=listed.find(n=>n==='src/'+q+'_solve.py') ||
            listed.find(n=>n.startsWith('src/'+q+'_') && /\.(py|m|r|jl)$/i.test(n));
        if (file) return openFile(file);
        addTab('src/'+q+'_solve.py');
    }
    async function refresh(initial=false) {
        try {
            const data=await api('files',{action:'list'});
            listed=data.files;
            $('cli').textContent=data.codex?'Codex CLI':'未找到 Codex CLI';
            renderTree();
            if (initial && !current && $('create').hidden) {
                await openQuestion();
            }
        } catch(err) {notice(err.message,true);}
    }
    $('refresh').onclick=()=>refresh();
    $('reload').onclick=async()=>{
        const t=current;
        if(!t || t.saving || (dirty(t) && !await window.mtConfirm('重新载入会丢弃 '+t.name+' 未保存的更改，是否继续？'))) return;
        const version=t.version, revision=t.revision;
        try {
            const data=await api('files',{action:'read',path:t.name});
            if(current!==t || t.saving || t.version!==version || t.revision!==revision) return;
            const cursor=editor.getCursorPosition();
            t.session.setValue(data.text);
            editor.moveCursorToPosition(cursor);
            editor.clearSelection();
            t.saved=t.session.getValue();
            t.revision=data.revision;
            status();
            notice('已载入磁盘版本 · '+t.name);
        } catch(err) {notice(err.message,true);}
    };
    const filename=$('create').querySelector('input');
    $('new').onclick=$('first').onclick=()=>{
        pane('explorer',true);
        $('create').hidden=false;
        filename.value=(question.value||'q1')+'_solve.py';
        filename.select();
    };
    filename.onkeydown=e=>{if(e.key==='Escape'){e.preventDefault();$('create').hidden=true;}};
    $('create').onsubmit=e=>{
        e.preventDefault();
        const name='src/'+filename.value.trim();
        if(!/^src\/[\p{L}\p{N}_-][\p{L}\p{N}_.-]{0,95}\.(py|m|r|jl)$/iu.test(name)) return notice('请输入 .py、.m、.r 或 .jl 脚本名。',true);
        $('create').hidden=true;
        const existing=listed.find(n=>fileKey(n)===fileKey(name));
        if (existing) openFile(existing);
        else addTab(name);
    };
    async function save() {
        const t=current;
        if (!t?.editable || t.saving) return;
        const text=t.session.getValue();
        t.saving=true;
        status();
        try {
            const data=await api('files',{action:'save',path:t.name,text,revision:t.revision});
            t.revision=data.revision;
            t.saved=text;
            notice('已保存 '+t.name);
            await refresh();
        } catch(err) {notice(t.name+' · '+err.message,true);}
        finally { t.saving=false;status(); }
    }
    $('save').onclick=save;

    // The native dialog is in the browser's top layer. Keep the popup inside it.
    const snippets={
        'np.array':'np.array(', 'np.mean':'np.mean(', 'np.std':'np.std(', 'np.sqrt':'np.sqrt(',
        'np.random.default_rng':'np.random.default_rng(42)', 'pd.read_csv':"pd.read_csv('inputs/data.csv')",
        'pd.DataFrame':'pd.DataFrame(', 'plt.subplots':'plt.subplots(figsize=(8, 5))',
        'plt.savefig':"plt.savefig('figures/result.png', dpi=400, bbox_inches='tight')",
        'import numpy':'import numpy as np', 'import pandas':'import pandas as pd',
        'import matplotlib':'import matplotlib.pyplot as plt',
        'train_test_split':'train_test_split(X, y, test_size=0.2, random_state=42)',
        'TimeSeriesSplit':'TimeSeriesSplit(n_splits=5)', 'mean_absolute_error':'mean_absolute_error(y_true, y_pred)',
        'mae':'np.mean(np.abs(y_true - y_pred))', 'rmse':'np.sqrt(np.mean((y_true - y_pred) ** 2))'
    };
    const keywords='import from as def class return for in if elif else while break continue with try except finally raise yield lambda True False None and or not print range len zip enumerate sorted sum max min list dict set float int str abs round open'.split(' ');
    const hints=$('hints');
    let hintIndex=0,choices=[],hintRange;
    function hideHints(){hints.hidden=true;choices=[];}
    function highlight(index) {
        hintIndex=(index+choices.length)%choices.length;
        Array.from(hints.children).forEach((node,i)=>node.classList.toggle('selected',i===hintIndex));
        hints.children[hintIndex].scrollIntoView({block:'nearest'});
    }
    function accept(index) {
        if (!choices[index]) return;
        const value=choices[index][1];
        hideHints();
        editor.session.replace(hintRange,value);
        editor.focus();
    }
    function showHints(manual) {
        hideHints();
        if (!current?.editable || !editor.selection.isEmpty() || root.hidden) return;
        const pos=editor.getCursorPosition();
        const line=editor.session.getLine(pos.row).slice(0,pos.column);
        const word=line.match(/(?:import [\w]*|[a-zA-Z_][\w.]*)$/)?.[0]||'';
        if (!manual && word.length<2) return;
        const py=mode(current.name)==='python';
        const local=editor.session.getLines(Math.max(0,pos.row-200),pos.row+200).join('\n').match(/[A-Za-z_]\w{2,}/g)||[];
        const items=new Map();
        if(py) for (const [name,value] of Object.entries(snippets)) items.set(name,[name,value,'数模片段']);
        for(const name of local) if (!items.has(name)) items.set(name,[name,name,'标识符']);
        if(py) for (const name of keywords) items.set(name,[name,name,'Python']);
        choices=Array.from(items.values()).filter(([key,v])=>key.toLowerCase().startsWith(word.toLowerCase()) && v!==word).slice(0,12);
        if (!choices.length) return;
        hintRange=editor.getSelectionRange();
        hintRange.start.column-=word.length;
        hints.replaceChildren();
        choices.forEach(([key,value,type],i)=>{
            const btn=el(hints,'button',key);
            el(btn,'span',type);
            btn.title=value;
            btn.onmousedown=e=>{e.preventDefault();accept(i);};
        });
        const point=editor.renderer.textToScreenCoordinates(pos.row,pos.column);
        const rect=$('paper').getBoundingClientRect();
        hints.hidden=false;
        hints.style.left=Math.max(0,Math.min(rect.width-hints.offsetWidth,point.pageX-rect.left))+'px';
        const y=point.pageY-rect.top;
        hints.style.top=Math.max(0,y+hints.offsetHeight+25>rect.height?y-hints.offsetHeight:y+23)+'px';
        highlight(0);
    }
    function setupEditor(){
        ace.config.set('basePath','/static/vendor/ace-1.43.3');
        editor=ace.edit($('editor'),{theme:'ace/theme/textmate',fontSize:15,
            fontFamily:'Consolas, "Cascadia Mono", monospace',highlightActiveLine:true,
            showPrintMargin:false,scrollPastEnd:0.3,useWorker:false,displayIndentGuides:true});
        editor.renderer.setPadding(14);
        editor.on('changeSelection',()=>{hideHints();scope();});
        editor.on('blur',hideHints);
        editor.commands.on('afterExec',e=>{
            if (e.command.name==='insertstring' && /[\w.]$/.test(e.args)) showHints(false);
        });
        $('editor').addEventListener('wheel',hideHints);
        new ResizeObserver(()=>{hideHints();editor.resize();}).observe($('paper'));
        activate(null);
    }
    box.addEventListener('keydown',e=>{
        if(root.hidden || e.isComposing) return;
        const ctrl=e.ctrlKey||e.metaKey;
        const key=e.key.toLowerCase();
        const writing=$('editor').contains(e.target) && !e.target.closest('.ace_search');
        if (ctrl && key==='s') save();
        else if (ctrl && key==='b') $('files').click();
        else if (writing && ctrl && e.code==='Space') showHints(true);
        else if (writing && e.altKey && key==='enter') $('complete').click();
        else if (writing && !hints.hidden) {
            if(key==='arrowdown' || key==='arrowup') highlight(hintIndex+(key==='arrowdown'?1:-1));
            else if(key==='tab'||key==='enter') accept(hintIndex);
            else if(key==='escape') hideHints();
            else return;
        } else return;
        e.preventDefault();
        e.stopPropagation();
    },true);

    function bubble(who,text) {
        const block=el($('feed'),'div','','ide-message');
        el(block,'div',who,'ide-by');
        // Render fenced snippets as plain text. Never embed model HTML or remote images.
        for(const [index,part] of text.split('```').entries()) {
            if(index%2===0) el(block,'div',part,'ide-text');
            else {
                const source=part.replace(/^[\w+-]*\r?\n/,'');
                el(block,'pre',source);
                const copy=el(block,'button','复制代码');
                copy.onclick=async()=>{
                    try {await navigator.clipboard.writeText(source);copy.textContent='已复制';}
                    catch {copy.textContent='请手动复制';}
                };
            }
        }
        $('feed').scrollTop=$('feed').scrollHeight;
        return block;
    }
    function preview(block,t,version,range,old,code) {
        const card=el(block,'div','','ide-preview');
        el(card,'div',base(t.name)+' · 第 '+(range.start.row+1)+' 行');
        if (old) el(card,'pre',old,'ide-old');
        el(card,'pre',code,'ide-proposed');
        const accept=el(card,'button',old?'替换选区':'插入代码');
        const reject=el(card,'button','忽略');
        const note=el(card,'div','');
        accept.onclick=()=>{
            if(current!==t || t.version!==version || tabs.get(fileKey(t.name))!==t){
                note.textContent='文件已切换或内容已变化。请回到原文件，修改后需重新请求。';
                return;
            }
            t.session.markUndoGroup();
            const end=t.session.replace(range,code);
            t.session.markUndoGroup();
            editor.moveCursorToPosition(end);
            editor.clearSelection();
            editor.focus();
            accept.remove();reject.remove();
            note.textContent='已采纳 · Ctrl+Z 撤销，Ctrl+S 保存';
            if(narrow.matches) pane('assistant',false);
        };
        reject.onclick=()=>card.remove();
    }
    async function ask(action,preset) {
        if(pending) return;
        const t=current, input=$('question');
        const question=preset || input.value.trim();
        if(action==='ask' && !question) {input.focus();return;}
        const use=$('context').checked && t;
        pane('assistant',true);
        if(action!=='ask' && !use) {bubble('提示','请勾选要发送的代码上下文。');return;}
        const range=t && editor.getSelectionRange();
        const version=t?.version;
        const payload={action,question};
        if (action==='ask') payload.history=history.join('\n').slice(-4000);
        if(use) {
            payload.filename=base(t.name);
            if(!range.isEmpty()) {
                payload.selection=t.session.getTextRange(range);
                if(payload.selection.length>9000) {bubble('提示','选区超过 9000 字符，请缩小范围。');return;}
            } else {
                const i=t.session.doc.positionToIndex(range.start);
                const text=t.session.getValue();
                payload.before=text.slice(Math.max(0,i-6000),i);
                payload.after=text.slice(i,i+3000);
            }
        }
        const label={ask:'提问',complete:'光标补全',recommend:'代码推荐'}[action];
        bubble('你 · '+label+(use?' · '+payload.filename:''),question||label);
        if(!preset) input.value='';
        pending=true;
        $('pending').hidden=false;
        $('clear').disabled=$('send').disabled=true;
        scope();
        try {
            const res=await api('gpt',payload);
            const block=bubble('GPT · Codex',res.answer);
            if(action==='ask') {
                history.push('问：'+question+'\n答：'+res.answer);
                history=history.slice(-3);
            }
            if(res.code && t?.editable && use && (action==='complete'||(action==='recommend'&&payload.selection))) {
                preview(block,t,version,range,payload.selection,res.code);
            } else if(res.code && action!=='ask') el(block,'pre',res.code);
            $('feed').scrollTop=$('feed').scrollHeight;
        } catch(err) {
            bubble('请求未完成',err.message);
            if(!preset && !input.value) input.value=question;
        } finally {
            pending=false;
            $('pending').hidden=true;
            $('clear').disabled=$('send').disabled=false;
            scope();
        }
    }
    $('question').onkeydown=e=>{
        if(e.key==='Enter' && !e.shiftKey && !e.isComposing){e.preventDefault();ask('ask');}
    };
    $('send').onclick=()=>ask('ask');
    $('complete').onclick=()=>ask('complete');
    $('recommend').onclick=()=>ask('recommend');
    $('explain').onclick=()=>ask('ask','解释代码的输入、核心逻辑和输出。');
    $('review').onclick=()=>ask('recommend','重点排查数据泄漏、随机种子和复现性。');
    $('speed').onclick=()=>ask('recommend','找出性能瓶颈，推荐不改变计算口径的优化方法。');
    $('clear').onclick=()=>{
        history=[];
        $('feed').querySelectorAll('.ide-message').forEach(item=>item.remove());
    };
    function view(code) {
        box.classList.toggle('ide-active',code);
        root.hidden=!code;
        $('code').setAttribute('aria-pressed',String(code));
        $('experiment').setAttribute('aria-pressed',String(!code));
        if(code) {
            if(!editor) {
                setupEditor();
                pane('explorer',!narrow.matches);
                pane('assistant',!narrow.matches);
                refresh(true);
            } else {
                editor.resize();
                if(current) editor.focus();
                refresh();
            }
        } else hideHints();
    }
    $('code').onclick=()=>view(true);
    $('experiment').onclick=$('lab').onclick=()=>view(false);
    return {
        open: transfer => view(!transfer),
        switchQuestion: () => { if (!root.hidden) openQuestion(); },
        setTheme: dark => { if (editor) editor.setTheme(dark ? 'ace/theme/tomorrow_night' : 'ace/theme/textmate'); }
    };
};
