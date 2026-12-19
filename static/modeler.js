(() => {
    'use strict';
    const open=document.createElement('button');
    open.id='md-open';
    open.textContent='建模手';
    document.getElementById('pg-open').before(open);
    const box=document.createElement('dialog');
    box.id='md-room';
    box.setAttribute('aria-labelledby','md-title');
    box.innerHTML=
        '<header class="mt-dialog-head"><div class="mt-dialog-head-left"><strong id="md-title">建模手</strong><select id="md-question" aria-label="小问"></select></div>'+
        '<div class="mt-dialog-head-right"><span id="md-version" class="mt-chip mt-chip-idle" role="status"></span>'+
        '<button id="md-close" class="mt-dialog-close" aria-label="关闭">✕</button></div></header>'+
        '<nav><button data-page="0">01　审题与数据</button><button data-page="1">02　选型与推导</button>'+
        '<button data-page="2">03　审查与交接</button><button data-page="3">04　多模型论证</button></nav>'+
        '<div id="md-body" hidden>'+
        '<section><div><label>题面摘录<textarea id="md-problem" maxlength="24000" rows="5" placeholder="粘贴题目，每个小问另起一行，如“问题一”或“Q1”。"></textarea></label>'+
        '<div class="md-line"><button id="md-read">导入 TXT / MD</button><input id="md-file" type="file" accept=".txt,.md" hidden>'+
        '<button id="md-kb">查相似赛题</button><button id="md-analyze" class="md-accent">拆分题目并检查数据</button>'+
        '<small>本地按题号和关键词提取，最多显示 30 问。原文不会自动发送。PDF、Word 请粘贴摘录或交由智能体审题。</small></div>'+
        '<div id="md-parts"></div><h3>本问输入</h3><div id="md-files"></div>'+
        '<label><input id="md-formula" type="checkbox"> 纯公式题，无外部输入</label></div>'+
        '<aside><h3>任务定义</h3><label>本问目标<textarea id="md-goal" rows="2" maxlength="400" placeholder="要估计、预测或决定什么？"></textarea></label>'+
        '<label>约束与边界<textarea id="md-constraints" rows="2" maxlength="400" placeholder="变量取值范围、预算、时间边界"></textarea></label>'+
        '<label>交付要求<textarea id="md-output" rows="2" maxlength="200" placeholder="结论类型、表格或图形"></textarea></label>'+
        '<div id="md-sample" hidden><h3>输入抽查</h3><div id="md-data"></div></div></aside></section>'+
        '<section hidden><div><h3>候选方案</h3><div id="md-rec"></div>'+
        '<label>问题类型<select id="md-family"></select></label><div id="md-options"></div>'+
        '<div class="md-pair"><label>基线标识<input id="md-baseline" maxlength="20" placeholder="例 last"></label>'+
        '<label>候选标识 · 可留空<input id="md-candidate" maxlength="20" placeholder="例 trend"></label>'+
        '<label>主指标<input id="md-metric" maxlength="20" placeholder="例 mae"></label><label>评价方向<select id="md-direction">'+
        '<option value="min">越小越好</option><option value="max">越大越好</option></select></label></div>'+
        '<small>标识用小写字母开头。留空候选时转为单方案求解。建议不代表已验证的优劣。</small>'+
        '<button id="md-theory">查理论依据</button><label>选型依据<textarea id="md-reason" rows="3" maxlength="300" placeholder="例 趋势与季节项互补"></textarea></label>'+
        '<label>验证方法与失效条件<textarea id="md-validation" rows="3" maxlength="300" placeholder="例 固定 14 天滚动窗口"></textarea></label></div>'+
        '<aside><label>假设与依据<textarea id="md-assumptions" rows="3" maxlength="300" placeholder="例 日需求近似周期稳定"></textarea></label>'+
        '<label>数学定义 · LaTeX<textarea id="md-equation" rows="3" maxlength="600" placeholder="例 y_t=y_{t-7}"></textarea></label>'+
        '<div id="md-preview"></div><div class="md-line"><button id="md-copy">复制 LaTeX</button><button id="md-add">＋ 添加符号</button></div>'+
        '<h3>符号表</h3><div id="md-symbols"></div><small>每问最多 40 项。无量纲填 1。渲染仅检查语法，量纲和推导需另行核对。</small></aside></section>'+
        '<section hidden><div><h3>深度审查</h3>'+
        '<small>审查席位独立核查，由配置的总控汇总。最多自动修订两次，原稿保留至你采纳。</small>'+
        '<div id="md-progress" aria-live="polite"></div>'+
        '<div class="md-line"><button id="md-begin" class="md-accent">启动深审</button>'+
        '<button id="md-pause" hidden>暂停深审</button><button id="md-resume" class="md-accent" hidden>继续深审</button>'+
        '<button id="md-retry" hidden>重派全部待回复席位</button><button id="md-stop" hidden>停止深审</button>'+
        '<button id="md-adopt" class="md-accent" hidden>采纳修订稿</button></div>'+
        '<div id="md-history"></div>'+
        '<h3>交接预览</h3><div id="md-summary"></div><h3>导出本问记录</h3>'+
        '<div class="md-line"><button id="md-report">题目分析报告</button><button id="md-glossary">术语表格</button></div></div>'+
        '<aside><div id="md-ledger"></div><h3>审查清单</h3><div id="md-issues"></div><div id="md-review"></div>'+
        '<small>请非原作者复核约束、符号单位、参数可得性、验证划分、极端情况和引用。此处记录人工结论，不验证审查者身份。</small>'+
        '<label>审查依据<textarea maxlength="800" id="md-note" rows="3" placeholder="核对了什么？还存在哪些风险？"></textarea></label>'+
        '<div class="md-line"><button data-decision="阻塞">阻塞</button><button data-decision="返工">返工</button>'+
        '<button data-decision="通过">确认通过</button></div>'+
        '<button class="md-accent" id="md-transfer">填入编程手 →</button><small>继承本问种子和超时。多方案默认 3 轮并出图，保存前不覆盖现有编程配置。</small></aside></section>'+
        '<section hidden id="md-debate"><div><h3>独立提案与交叉评分</h3>'+
        '<div id="md-debate-status" aria-live="polite"></div><div class="md-pair">'+
        '<label>入选候选数<select id="md-top"><option value="1">前 1 案</option><option value="2">前 2 案</option></select></label>'+
        '<label>每方案重复轮数<input id="md-repeats" type="number" min="2" max="10" step="1" value="3" placeholder="例 3" required></label></div>'+
        '<label><input type="checkbox" id="md-parallel" aria-describedby="md-parallel-help"> 同题并行求解'+
        '<small id="md-parallel-help"></small></label>'+
        '<div class="md-line"><button id="md-debate-start" class="md-accent">启动论证与实验</button>'+
        '<button id="md-debate-stop" hidden>停止</button></div><div id="md-debate-plans"></div></div>'+
        '<aside><h3>编程实验</h3><div id="md-debate-run"></div><div class="md-line">'+
        '<button id="md-debate-verify" hidden>核验回执</button><button id="md-debate-retry" hidden>重派实验</button></div></aside></section></div>'+
        '<footer class="mt-dialog-foot"><div class="mt-dialog-foot-left"><button id="md-back">返回聊天室</button>'+
        '<button id="md-next-workspace">打开编程手</button></div>'+
        '<div class="mt-dialog-foot-right"><span id="md-status" role="status"></span><button id="md-draft">生成审题草稿</button>'+
        '<button id="md-save">保存本问</button><button id="md-next" class="md-accent">下一步 →</button></div></footer>';
    document.body.append(box);
    function iconifyHints(root) {
        let index = 0;
        for (const small of Array.from(root.querySelectorAll('small'))) {
            const text = small.textContent.trim();
            if (!text) continue;
            const wrap = document.createElement('span');
            wrap.className = 'mt-info-wrap';
            const info = document.createElement('button');
            info.type = 'button';
            info.className = 'mt-info';
            info.textContent = '?';
            info.title = text;
            info.setAttribute('aria-label', '关于：' + text.split(/[，。；\n]/)[0].slice(0, 24));
            const tip = document.createElement('span');
            tip.className = 'mt-tip';
            tip.id = 'mt-tip-md-' + (++index);
            tip.hidden = true;
            tip.textContent = text;
            info.setAttribute('aria-describedby', tip.id);
            wrap.append(info, tip);
            small.replaceWith(wrap);
        }
    }
    iconifyHints(box);
    const $=key=>document.getElementById('md-'+key);
    const all=selector=>Array.from(box.querySelectorAll(selector));
    const qs=()=> (window.channelList||[]).filter(q=>/^q[1-9]\d{0,2}$/.test(q));
    const names=['problem','goal','constraints','output','assumptions','reason','validation','equation',
                 'baseline','candidate','metric','family','direction'];
    const keys=['name','meaning','unit','kind'];
    const pages=all('section');
    const status=(msg,tone)=>{
        $('status').textContent=msg;
        if(tone) window.mtStatus($('version'),tone);
    };
    let state,busy=false,dirty=false,page=0,valid=true,failed=false;
    function add(parent,tag,text,cls='') {
        const node=document.createElement(tag);
        node.className=cls;
        node.textContent=text;
        parent.append(node);
        return node;
    }
    function read() {
        const c=Object.fromEntries(names.map(k=>[k,$(k).value]));
        c.inputs=all('#md-files input:checked').map(i=>i.value);
        c.formula=$('formula').checked;
        c.symbols=all('.md-symbol').map(row=>Object.fromEntries(keys.map(k=>[k,row.querySelector('[data-key='+k+']').value])));
        return c;
    }
    // Missing draft content is expected during setup. Keep data and syntax failures visible.
    const draftGap=issue=>issue.startsWith('待填 · ') || issue.startsWith('选择输入文件') || issue.startsWith('请补齐符号');
    const canCode=name=>/^(codex|claude)(-|$)/.test(name);
    const parallelAvailable=canCode(window.modelTeam.programmer)&&window.modelTeam.members.filter(canCode).length>=2;
    $('parallel-help').textContent=parallelAvailable
        ?'两席分别实现前两案。先验证基线，再用同一评分器复评三种方法。会增加模型调用和本地运行次数。'
        :'需两个可编程席位，编程手须为 Codex 或 Claude。';
    $('parallel').onchange=()=>{
        if($('parallel').checked)$('top').value='2';
        drawDebate();controls();
    };
    function controls(){
        box.setAttribute('aria-busy',String(busy));
        $('body').inert=busy;
        $('question').disabled=busy;
        $('close').disabled=busy;
        for(const b of all('nav button,footer button')) b.disabled=busy||!state;
        const locked=dirty||!state?.revision||state?.stale;
        const c=state?.config, issues=state?.issues||[];
        const defined=c && !dirty && !state.stale && ['goal','constraints','output'].every(k=>c[k]?.trim())
            && !issues.some(msg=>/选择输入|附件|数据表/.test(msg));
        const complete=[defined,defined&&valid&&!issues.length,!locked&&state?.approved,
            !locked && state?.debate?.phase==='已验证'];
        all('nav button').forEach((b,j)=>window.mtStep(b,j===page,complete[j]));
        const d=state?.deep,waiting=Object.keys(d?.pending||{}),paused=!!d?.paused,running=paused||waiting.length>0;
        window.mtStatus($('version'),busy?'info':failed||!valid||state?.stale?'risk':dirty||paused?'wait':
            running?'info':state?.approved?'ok':issues.some(issue=>!draftGap(issue))?'risk':state?.revision?'wait':'idle');
        if(state && !dirty) $('version').title+=' · 数据指纹 '+state.fingerprint.slice(0,8);
        const offline=Object.values(state?.seats||{}).some(s=>!s.online);
        const passed=!d||(d.phase==='通过'&&d.rounds.at(-1).fingerprint===state.fingerprint);
        const adopt=d?.phase==='通过'&&!passed&&!d.adopted&&Object.keys(d.changes).length;
        $('begin').hidden=running;
        $('begin').classList.toggle('md-accent',!adopt);
        $('begin').textContent=d?'重新深审':'启动深审';
        $('begin').disabled=locked||!valid||state.issues.length>0||window.modelTeam.members.length<2;
        $('stop').hidden=!running;
        $('pause').hidden=!waiting.length;
        $('resume').hidden=!paused;
        $('retry').hidden=waiting.length<2;
        $('adopt').hidden=!adopt;
        $('retry').disabled=$('resume').disabled=locked||offline;
        $('pause').disabled=dirty;
        for(const btn of all('[data-retry]'))btn.disabled=locked||!state?.seats?.[btn.dataset.retry]?.online;
        $('adopt').disabled=locked||$('history').dataset.invalid==='true';
        $('stop').disabled=dirty;
        for(const b of all('[data-decision]')) b.disabled=locked||running||(b.dataset.decision==='通过'&&(!passed||!valid||state.issues.length>0));
        $('transfer').disabled=locked||!state?.approved||!valid;
        $('next').hidden=page>=2;
        $('draft').hidden=page===3;
        $('draft').textContent=['生成审题草稿','生成建模草稿','生成审查草稿'][Math.min(page,2)];
        const debate=state?.debate;
        const pending=Object.keys(debate?.pending||{}).length>0;
        const canRun=debate&&['实验验证','实验受阻','交接受阻'].includes(debate.phase);
        $('parallel').disabled=pending||!parallelAvailable;
        $('top').disabled=pending||$('parallel').checked;
        $('repeats').disabled=pending;
        for(const b of all('[data-route-retry]'))b.disabled=locked;
        $('debate-start').hidden=pending;
        $('debate-start').disabled=locked||!!state?.debate_issues?.length||window.modelTeam.members.length<2;
        $('debate-stop').hidden=!pending;
        $('debate-stop').disabled=dirty;
        $('debate-verify').hidden=!canRun||!debate.job||(debate.parallel&&debate.job.stage!=='paired');
        $('debate-retry').textContent=debate?.parallel?'重派整轮实验':'重派实验';
        $('debate-retry').hidden=!canRun;
        $('debate-verify').disabled=$('debate-retry').disabled=locked;
        for(const b of all('[data-debate-seat]'))b.disabled=locked||!debate.seats[b.dataset.debateSeat]?.online;
    }
    function math(target,tex,display){
        target.replaceChildren();
        if(!tex.trim()){target.textContent=display?'在上方输入公式以预览':'—';return true;}
        try {
            window.katex.render(tex,target,{displayMode:display,trust:false,throwOnError:true,maxSize:12,maxExpand:500});
            return true;
        } catch {target.textContent='请检查 LaTeX 语法';return false;}
    }
    function preview(){
        valid=math($('preview'),$('equation').value,true);
        for(const row of all('.md-symbol')){
            if(!math(row.querySelector('span'),row.querySelector('input').value,false)) valid=false;
        }
    }
    function symbol(r={name:'',meaning:'',unit:'',kind:'观测量'}){
        const row=add($('symbols'),'div','','md-symbol');
        keys.forEach((key,i)=>{
            const label=['LaTeX 符号','含义','单位','类别'][i];
            const example=['如 y_t','如 第 t 天需求','件 / 元 / 1'][i];
            const node=add(row,i===3?'select':'input','');
            node.dataset.key=key;
            node.setAttribute('aria-label',label);
            if(i===3) for(const opt of ['观测量','决策变量','参数','派生量','索引']) add(node,'option',opt);
            else {node.placeholder=example||label;node.maxLength=100;}
            node.value=r[key];
        });
        const remove=add(row,'button','×');
        remove.setAttribute('aria-label','移除符号');
        remove.onclick=()=>{row.remove();changed();};
        add(row,'span','');
    }
    function changed(){
        dirty=true;
        preview();
        if(fieldErrorEls.symbols && !fieldErrorEls.symbols.hidden || all('.md-symbol input').some(el=>el.value.trim()))validateSymbols();
        controls();
        $('review').textContent='方案修改后需保存并重新审查';
        $('issues').textContent='待重新检查';
        $('version').textContent='未保存';
        status(valid?'有未保存的修改':'请检查公式或符号语法');
    }
    function options(){
        const k=$('family').value;
        const o=state.recommendation.options[k];
        const area=$('options');
        area.replaceChildren();
        add(area,'strong',o.first+' → '+o.second);
        add(area,'p',o.why);
        add(area,'small',o.caution);
        add(area,'button','填入当前类型的建议').onclick=async ()=>{
            if(($('baseline').value||$('metric').value||$('candidate').value)&&!await window.mtConfirm('替换方案标识、指标和方向？'))return;
            for(const key of ['baseline','candidate','metric','direction']) $(key).value=o[key];
            changed();
        };
    }
    function show(s,focusErrors){
        state=s;
        const c=s.config;
        $('family').replaceChildren();
        for(const [k,o] of Object.entries(s.recommendation.options))add($('family'),'option',o.label).value=k;
        for(const key of names) $(key).value=c[key];
        $('formula').checked=c.formula;
        $('symbols').replaceChildren();
        c.symbols.forEach(symbol);
        $('files').replaceChildren();
        for(const path of new Set([...s.candidates,...c.inputs])){
            const l=add($('files'),'label','');
            const cb=add(l,'input','');
            cb.type='checkbox';cb.value=path;cb.checked=c.inputs.includes(path);
            l.append(' '+path.slice(7)+(s.candidates.includes(path)?'':' · 缺失'));
        }
        if(!$('files').childElementCount)add($('files'),'small','将数据放入 inputs/ 后点「拆分题目并检查数据」。');
        $('parts').replaceChildren();
        for(const p of s.questions){
            const block=add($('parts'),'div','','md-card');
            add(block,'strong',p.name);
            add(block,'p',p.goal);
            if(p.constraints)add(block,'small','约束线索 · '+p.constraints);
            if(p.output)add(block,'small','交付线索 · '+p.output);
            if(p.dependency)add(block,'small','前问依赖 · '+p.dependency);
            const dest='q'+p.number;
            const other=p.number && dest!==s.question && qs().includes(dest);
            add(block,'button',other?'转到 '+dest+' 并填入':'填入 '+s.question).onclick=async()=>{
                if(other){
                    if($('note').value.trim()&&!await window.mtConfirm('离开本问将放弃未记录的审查意见，继续？'))return;
                    if(dirty&&(!await window.mtConfirm('先保存本问，再切换到 '+dest+'？')||!await request('save')))return;
                    $('question').value=dest;
                    if(!await request('load'))return;
                }
                if(['goal','constraints','output'].some(k=>$(k).value)&&!await window.mtConfirm('替换本问目标、约束和交付要求？'))return;
                if(other&&!$('problem').value)$('problem').value=c.problem;
                for(const k of ['goal','constraints','output'])$(k).value=p[k];
                changed();request('analyze');
            };
        }
        $('sample').hidden=!Object.keys(s.notes).length;
        $('data').replaceChildren();
        for(const [path,note] of Object.entries(s.notes)){
            add($('data'),'strong',path.slice(7));
            add($('data'),'small',note);
            const p=s.profiles[path];
            if(!p)continue;
            const table=add($('data'),'table','');
            for(const row of [['字段','数值','空白','非有限'],...p.columns.map(v=>[v.name,v.numeric,v.missing,v.nonfinite])]){
                const tr=add(table,'tr','');
                for(const v of row)add(tr,'td',v);
            }
        }
        add($('data'),'small','仅抽查 UTF-8 CSV / TSV 前 50 行、40 列。其他格式仅检查文件是否可读。');
        const rec=s.recommendation,area=$('rec');
        area.replaceChildren();
        add(area,'strong','建议 · '+rec.options[rec.family].label);
        add(area,'p',s.focus?'根据本问目标与表头推断 · '+s.focus.slice(0,84):'请先确定本问目标。');
        for(const hint of rec.hints)add(area,'small',hint);
        add(area,'button','切换到建议类型').onclick=()=>{
            $('family').value=rec.family;options();changed();
        };
        options();preview();
        $('version').textContent=dirty?'未保存':s.revision?'版本 '+s.revision:'新建方案';
        $('issues').replaceChildren();
        const issues=s.issues.concat(valid?[]:['公式或符号未能渲染']);
        const missing=issues.filter(issue=>issue.startsWith('待填 · ')).map(issue=>issue.slice('待填 · '.length));
        if(missing.length)add($('issues'),'p','待补充　'+missing.join('、'));
        for(const issue of issues)if(!issue.startsWith('待填 · '))add($('issues'),'p',issue,draftGap(issue)?'':'md-warning');
        if(!issues.length)add($('issues'),'p','字段检查通过，尚需核实模型与数据。');
        $('review').textContent=s.stale?'配置或输入与保存版本不一致，请保存后重审。':
            s.review?'人工审查 · '+s.review.decision+' · '+s.review.note:'待人工审查';
        drawReview();
        drawDebate();
        $('body').hidden=false;
        controls();
        const visible=focusErrors?issues:issues.filter(issue=>!draftGap(issue));
        applyFieldErrors(visible,focusErrors || (visible.length>0 && dirty));
    }
    const fields={assumptions:'假设与依据',reason:'选型依据',validation:'验证方法',equation:'数学定义',symbols:'符号表'};
    const fieldLabels={'题面':'problem','目标':'goal','约束与边界':'constraints','交付要求':'output','假设与依据':'assumptions','选型依据':'reason','验证方法':'validation','数学定义':'equation','基线':'baseline','候选':'candidate','指标':'metric'};
    const fieldErrorEls={};
    function fieldErrorTarget(key){
        return key==='symbols'?$('symbols'):key==='files'?$('files'):$(key);
    }
    function clearFieldError(key){
        const err=fieldErrorEls[key];if(!err)return;
        err.hidden=true;err.textContent='';
        if(key==='symbols')$('symbols').querySelectorAll('input').forEach(el=>{
            el.removeAttribute('aria-invalid');el.removeAttribute('aria-errormessage');
        });
        else if(key==='files')$('formula')?.removeAttribute('aria-invalid');
        else fieldErrorTarget(key)?.removeAttribute('aria-invalid');
    }
    function clearAllFieldErrors(){
        for(const key of Object.keys(fieldErrorEls))clearFieldError(key);
    }
    function setFieldError(key,message){
        const target=fieldErrorTarget(key);if(!target)return false;
        let err=fieldErrorEls[key];
        if(!err){
            err=document.createElement('p');
            err.className='mt-field-error';
            err.setAttribute('role','alert');
            err.dataset.field=key;
            fieldErrorEls[key]=err;
            target.insertAdjacentElement('afterend',err);
        }
        err.id='md-error-'+key;
        const messages=new Set((err.textContent||'').split('；').filter(Boolean));
        messages.add(message);
        err.textContent=[...messages].join('；');err.hidden=false;
        if(key==='symbols'){
            const names=all('#md-symbols [data-key=name]').map(el=>el.value.replace(/\s+/g,''));
            for(const el of all('#md-symbols input')){
                const name=el.value.replace(/\s+/g,'');
                if(!name || (el.dataset.key==='name' && names.indexOf(name)!==names.lastIndexOf(name))){
                    el.setAttribute('aria-invalid','true');
                    el.setAttribute('aria-errormessage',err.id);
                }
            }
        }else if(key==='files')$('formula')?.setAttribute('aria-invalid','true');
        else target.setAttribute('aria-invalid','true');
        return true;
    }
    function validateSymbols(){
        const list=all('#md-symbols input');
        const names=all('#md-symbols [data-key=name]').map(el=>el.value.replace(/\s+/g,''));
        clearFieldError('symbols');
        if(!names.length||list.some(el=>!el.value.trim()))setFieldError('symbols','请补齐符号、含义和单位，无量纲填 1');
        if(names.some((name,i)=>name && names.indexOf(name)!==i))setFieldError('symbols','存在重复符号');
        if(!valid)setFieldError('symbols','公式或符号未能渲染');
    }
    function clearFieldErrorFor(target){
        if(!target)return;
        if(target===$('formula')){clearFieldError('files');return;}
        for(const key of Object.keys(fieldErrorEls)){
            const field=fieldErrorTarget(key);if(!field)continue;
            if(key==='symbols')continue;
            if(field.contains(target)||field===target){clearFieldError(key);return;}
        }
    }
    function applyFieldErrors(issues,focusErrors){
        clearAllFieldErrors();
        const targets=[];
        for(const text of issues){
            let keys=[];
            const todo=text.match(/^待填 · (.+)$/);
            if(todo)keys=[fieldLabels[todo[1]]];
            else if(text.includes('补齐符号')||text.includes('重复符号')||text.includes('公式或符号未能渲染'))keys=text.includes('公式或符号未能渲染')?['symbols','equation']:['symbols'];
            else if(text.startsWith('选择输入文件')||text.startsWith('附件')||text.startsWith('数据表'))keys=['files'];
            else if(text.includes('方案和指标标识'))keys=['baseline','candidate','metric'];
            else if(text.includes('候选与基线不能同名'))keys=['candidate'];
            for(const key of keys)if(key&&setFieldError(key,text)&&!targets.includes(key))targets.push(key);
        }
        if(!targets.length||!focusErrors)return;
        const first=targets[0];
        const targetPage=['problem','files','goal','constraints','output'].includes(first)?0:1;
        if(page!==targetPage)go(targetPage);
        setTimeout(()=>{
            const target=fieldErrorTarget(first);
            if(target&&typeof target.scrollIntoView==='function')target.scrollIntoView({block:'center',behavior:'smooth'});
        },60);
    }
    const describe=v=>Array.isArray(v)?v.map(x=>[x.name,x.meaning,x.unit,x.kind].join(' · ')).join('\n'):v;
    function reviewLines(d){
        const lines=[];
        const opinion=(name,v)=>{if(v)lines.push(name+' · '+v.decision,'依据　'+v.evidence,'建议　'+v.action);};
        d.rounds.forEach((r,i)=>{
            lines.push('第 '+(i+1)+' 轮 · '+r.fingerprint.slice(0,12));
            for(const key of r.added||[]){
                const item=d.findings[key];
                lines.push(key+' · '+item.by+' · '+fields[item.field]+' · '+item.problem,'验收标准　'+item.accept);
            }
            for(const key of r.verify||[]){
                const {label,rows}=verification(r,key);
                lines.push(key+' · '+label,...rows);
            }
            for(const [n,v] of Object.entries(r.votes))opinion(n,v);
            opinion(leadLabel(d)+' 初审',r.repair_summary);
            if(r.blocked)lines.push('修订受阻 · '+r.blocked);
            opinion(leadLabel(d)+' 汇总',r.summary);
            for(const [k,v] of Object.entries(r.patch||{})){
                if(r.before)lines.push('修订前 · '+fields[k]+'　'+describe(r.before[k]));
                lines.push('修订后 · '+fields[k]+'　'+describe(v));
            }
        });
        return lines;
    }
    function leadLabel(d) {
        const name = d?.roster?.leader||'claude';
        return name==='claude'?'Claude':name;
    }
    function verification(r,key){
        const names=state.deep?.roster?.verifiers||['codex-2','deepseek'];
        const checks=names.map(name=>r.votes[name]?.checks?.[key]);
        const label=checks.every(c=>c?.ok===true)?'已解决':checks.some(c=>c?.ok===false)?'未解决':
            r.verify?.includes(key)?'待复核':'待修订';
        const rows=checks.map((c,i)=>names[i]+' · '+(c?(c.ok?'通过':'未通过')+'　'+c.evidence:'待复核'));
        return {label,rows};
    }
    function drawLedger(d){
        const ledger=$('ledger');
        const expanded=new Map(Array.from(ledger.querySelectorAll('details'),el=>[el.dataset.issue,el.open]));
        ledger.replaceChildren();
        const items=Object.entries(d?.findings||{});
        if(!items.length)return;
        const r=d.rounds.at(-1);
        const list=items.map(([key,item])=>({key,item,...verification(r,key)}));
        const solved=list.filter(x=>x.label==='已解决').length;
        add(ledger,'h3','返工清单 · 已解决 '+solved+' / '+list.length);
        add(ledger,'small',state.stale||dirty?'以下仅对应原审查版本。':'每项由 Codex-2 和 DeepSeek 分别复核。点击展开验收依据。');
        for(const {key,item,label,rows} of list.sort((a,b)=>Number(a.label==='已解决')-Number(b.label==='已解决'))){
            const entry=add(ledger,'details','','md-finding');
            entry.dataset.issue=key;
            entry.open=expanded.get(key)??(list.length===1||label==='未解决');
            const header=add(entry,'summary','');
            add(header,'span',key+' · '+fields[item.field]);
            add(header,'strong',label,label==='已解决'?'md-pass':'md-warning');
            add(entry,'p',item.by+' 提出　'+item.problem);
            add(entry,'p','验收标准　'+item.accept);
            if(r.verify?.includes(key))for(const row of rows)add(entry,'small',row);
            if(!d.paused&&!Object.keys(d.pending).length&&label!=='已解决'){
                const button=add(entry,'button','定位到'+fields[item.field]);
                button.onclick=()=>{
                    go(1);
                    const node=item.field==='symbols'?$('symbols').querySelector('input')||$('add'):$(item.field);
                    node.scrollIntoView?.({block:'center'});node.focus();
                };
            }
        }
    }
    function drawReview(){
        const d=state.deep,progress=$('progress'),history=$('history');
        const wasOpen=history.querySelector('details')?.open;
        drawLedger(d);
        progress.replaceChildren();history.replaceChildren();
        history.dataset.invalid='false';
        if(!d){
            add(progress,'small',window.modelTeam.members.length<2
                ?'当前只有一个席位。可人工审查，或用同一模型启动多个席位后深审。'
                :'保存并补齐本问后可启动。也可直接在审查清单中人工复核。');
            return;
        }
        const r=d.rounds.at(-1),waiting=Object.keys(d.pending);
        const label=state.stale?'附件已变化，原审查失效':d.adopted?'通过 · 已采纳':
            d.phase==='通过'&&Object.keys(d.changes).length?'通过 · 待采纳修订稿':d.phase;
        add(progress,'strong','第 '+d.rounds.length+' 轮 · '+label);
        const list=add(progress,'div','','md-seats');
        const lead = d.roster?.leader||'claude';
        const reviewers = d.roster?.reviewers||['codex-1','codex-2','deepseek'];
        const checks = ['推导','实现','反例'];
        for(const [name,job] of [...reviewers.map((name,i)=>[name,checks[i]]),[lead,'汇总']]){
            const result=name===lead?r.summary:r.votes[name];
            const seat=state.seats?.[name];
            const tag=seat?.status||(waiting.includes(name)?'待回复':result?.decision||'—');
            const cell=add(list,'div','');
            add(cell,'small',name+' · '+job);
            add(cell,'strong',tag,tag==='通过'?'md-pass':tag==='—'?'':'md-warning');
            if(waiting.includes(name)){
                if(d.sent_at?.[name])add(cell,'small',new Date(d.sent_at[name]*1000).toLocaleTimeString()+' 派发');
                const retry=add(cell,'button','重派');
                retry.dataset.retry=name;
                retry.setAttribute('aria-label','只重派给 '+name);
                retry.onclick=async ()=>{
                    if(await window.mtConfirm('只重派给 '+name+'，保留其他席位进度。该席位的旧回执将失效，已发出的请求可能仍会计费。继续？'))request('deep_retry',name);
                };
            }
        }
        if(waiting.length)add(progress,'small','最近更新 '+new Date(d.updated*1000).toLocaleTimeString()+'。已领取的任务可能仍在运行。关闭面板后审查继续。');
        if(d.paused)add(progress,'small','已保留第 '+d.rounds.length+' 轮'+d.paused.phase+'进度。继续时只重新派发给 '+d.paused.names.join('、')+'。');
        for(const [name,s] of Object.entries(state.seats||{}))if(s.reason)add(progress,'small',name+' · '+s.reason,'md-warning');
        for(const [name,error] of Object.entries(d.errors))add(progress,'small',name+' · '+error,'md-warning');
        if(r.summary){
            const card=add(history,'div','','md-card');
            add(card,'strong',leadLabel(d)+' 汇总 · '+r.summary.decision);
            add(card,'p',r.summary.evidence);
            add(card,'p',r.summary.action);
        }
        if(!d.adopted)for(const [k,v] of Object.entries(d.changes)){
            const card=add(history,'div','','md-card');
            add(card,'strong',fields[k]+' · 修订对照');
            add(card,'small','原稿　'+describe(state.config[k]));
            add(card,'p','修订　'+describe(v));
            if(k==='equation'&&!math(add(card,'div',''),v,true))history.dataset.invalid='true';
            if(k==='symbols'&&v.some(row=>!math(document.createElement('span'),row.name,false)))history.dataset.invalid='true';
        }
        if(history.dataset.invalid==='true')add(history,'small','修订稿的公式或符号无法渲染，不能采纳。请参考修改对照手动修正。','md-warning');
        const details=add(history,'details','');
        details.open=!!wasOpen;
        add(details,'summary','逐轮意见与修改记录');
        for(const line of reviewLines(d))add(details,'p',line);
        if(!d.paused&&!waiting.length&&d.phase!=='通过')add(history,'small','本版不可交接。请处理问题后修改并保存，或重新深审。','md-warning');
    }
    function debateTable(parent, headers, rows){
        const table=add(parent,'table','');
        const heading=add(table,'tr','');
        for(const label of headers)add(heading,'th',label).scope='col';
        for(const row of rows){
            const line=add(table,'tr','');
            for(const value of row)add(line,'td',String(value));
        }
    }
    function drawDebate(){
        const d=state.debate;
        const progress=$('debate-status'),plans=$('debate-plans'),run=$('debate-run');
        const expanded=new Set([...plans.querySelectorAll('details[open]')].map(x=>x.dataset.plan));
        for(const area of [progress,plans,run])area.replaceChildren();
        if(!d){
            add(progress,'p',window.modelTeam.members.length<2
                ?'交叉论证至少需要两个席位，可由同一个模型启动。'
                :'每个席位独立提案并评价其他方案。入选方案与基线使用同一指标做配对实验。');
            if(!state.revision)add(progress,'small','先填写并保存本问，即可查看论证条件。');
            else for(const issue of state.debate_issues||[])add(progress,'small',issue,'md-warning');
            if($('parallel').checked){
                add(run,'p','① 编程手验证基线与评分器　② 两席独立求解　③ 统一复评与排名');
                return;
            }
            add(run,'p',window.modelTeam.programmer.startsWith('deepseek')
                ?'完成评分后生成独立目录和本地实验命令。'
                :'完成评分后由 '+window.modelTeam.programmer+' 在独立目录执行。');
            return;
        }
        const planCount=Object.keys(d.plans).length,voteCount=Object.keys(d.ballots).length;
        const count=d.members?.length||4;
        add(progress,'strong',d.phase+' · '+planCount+'/'+count+' 案 · '+voteCount+'/'+count+' 份评分');
        for(const [name,seat] of Object.entries(d.seats)){
            const line=add(progress,'div','','md-line');
            add(line,'small',name+' · '+seat.status+(seat.reason?' · '+seat.reason:''));
            if(['独立提案','交叉评估'].includes(d.phase)){
                const retry=add(line,'button','重派');
                retry.dataset.debateSeat=name;
                retry.onclick=async ()=>{if(await window.mtConfirm('重派给 '+name+' 会发起新的模型请求。继续？'))request('debate_retry',name);};
            }
        }
        for(const [name,error] of Object.entries(d.errors))add(progress,'small',name+' · '+error,'md-warning');
        if(d.ranking?.length){
            const selected=d.job?.selected||[];
            debateTable(plans,['方案','总分 / '+(count-1)*d.axes.length*5,'结论'],d.ranking.map(r=>[
                r.label+' · '+d.plans[r.author].title,r.total,r.veto.length?'否决':selected.includes(r.label)?'入选':'候补'
            ]));
        }
        for(const [label,author] of Object.entries(d.authors||{})){
            const plan=d.plans[author];
            const detail=add(plans,'details','','md-finding');
            detail.dataset.plan=label;
            detail.open=expanded.has(label);
            add(detail,'summary',label+' · '+plan.title+' · '+author);
            math(add(detail,'div','','md-debate-math'),plan.equation,true);
            for(const [key,title] of Object.entries({approach:'建模方法',assumption:'假设',validation:'验证',risk:'失效条件'}))
                add(detail,'p',title+'　'+plan[key]);
            if(d.ranking?.length){
                const evaluations=Object.entries(d.ballots).filter(([,ballot])=>ballot[label]);
                debateTable(detail,['评分者',...d.axes],evaluations.map(([name,ballot])=>[name,...ballot[label].scores]));
                for(const [name,ballot] of evaluations){
                    const vote=ballot[label];
                    add(detail,'small',name+(vote.veto?' · 否决':'')+'　'+vote.reason,vote.veto?'md-warning':'');
                }
            }
        }
        if(d.result?.leaders?.length){
            const winners=d.result.leaders;
            const baseline=d.result.plan.methods[0];
            const label=winners.length>1?'主指标并列，暂不择优':winners[0]===baseline?'基线领先，保留基线':'主指标领先';
            add(run,'strong',label+' · '+winners.join(' / '));
            add(run,'small',d.result.plan.metric+' 按各轮均值'+(d.result.plan.direction==='min'?'从低到高':'从高到低')+'排序，耗时为中位数。');
        }
        if(d.reason)add(run,'p',d.reason,'md-warning');
        if(d.job?.runs){
            const stages={baseline:'1 / 3　验证基线',routes:'2 / 3　独立求解',paired:'3 / 3　统一复评'};
            const card=add(run,'div','','md-card');
            add(card,'strong',stages[d.job.stage]);
            for(const r of d.job.runs){
                const line=add(card,'div','','md-line');
                line.dataset.route=r.method;
                add(line,'span',r.method+' · '+r.seat);
                const chip=add(line,'span',r.state);
                window.mtStatus(chip,r.state==='已核验'?'ok':r.state==='受阻'?'risk':'wait');
                if(['实验受阻','实验验证'].includes(d.phase)&&r.state!=='已核验'){
                    const retry=add(line,'button','单独重派');
                    retry.dataset.routeRetry=r.seat;
                    retry.onclick=async()=>{
                        if(await window.mtConfirm('仅为 '+r.method+' 新建目录并重新求解，保留其他路线。继续？'))request('debate_retry',r.seat);
                    };
                }
                if(r.reason)add(card,'small',r.reason,'md-warning');
            }
            const details=add(card,'details','');
            add(details,'summary','独立运行记录');
            for(const r of d.job.runs){
                add(details,'small',r.method+' · '+(r.value!=null?'首轮 '+Number(r.value.toPrecision(6))+' '+r.unit+' · ':'')+(r.note||r.state));
                add(details,'code',r.folder);
            }
        }
        if(d.job){
            const plan=d.job.config.experiment;
            add(run,'p',plan.methods.join(' / ')+' · '+plan.metric+' · '+plan.repeats+' 轮');
            add(run,'code',d.job.folder);
            if(d.manual){
                add(run,'p','从项目根目录进入上述独立目录。按入选方案和统一验证规则准备以下脚本。');
                for(const file of d.manual.scripts)add(run,'code',file);
                add(run,'code',d.manual.command);
                add(run,'p','在该目录运行命令，再点击「核验回执」。');
            }
            if(d.job.note&&d.job.note!==d.reason)add(run,'p',d.job.note);
        }
        if(d.result?.ok){
            add(run,'p',d.result.reason);
            debateTable(run,['排名','方案','均值','标准差'],d.result.scores.map(r=>[
                r.rank,r.method,Number(r.mean.toPrecision(6))+' '+d.result.unit,Number(r.sd.toPrecision(5))
            ]));
            if(d.result.leaders)debateTable(run,['方案','胜基线','最差值','耗时 / 秒'],d.result.scores.map(r=>[
                r.method,r.method===d.result.plan.methods[0]?'—':r.wins+'/'+d.result.plan.repeats,
                Number(r.worst.toPrecision(5)),Number(r.seconds.toPrecision(4))
            ]));
            const files=add(run,'details','');
            add(files,'summary','实验文件');
            for(const file of d.result.files)add(files,'small',file);
        }
    }
    let polling=false;
    async function poll(){
        const s=state;
        if(polling||busy||!box.open||!s)return;
        const debate=page===3&&!!s.debate;
        if(!debate&&(!s.deep||(!s.deep.paused&&!Object.keys(s.deep.pending).length)))return;
        polling=true;
        try{
            const res=await fetch('/api/modeler/'+s.question,{method:'POST',cache:'no-store',headers:{
                'X-Session-Token':window.__SESSION_TOKEN__,'Content-Type':'application/json'},
                body:JSON.stringify({action:debate?'debate_poll':'deep_poll'})});
            const data=await res.json();
            if(s!==state||busy||!box.open)return;
            if(!res.ok||data.revision!==s.revision){status('房间或版本已变化，请重新打开本问');return;}
            if(debate){
                if(JSON.stringify(s.debate)!==JSON.stringify(data.debate)){
                    s.debate=data.debate;
                    drawDebate();controls();
                }
                return;
            }
            if(data.deep.updated!==s.deep.updated||JSON.stringify(data.seats)!==JSON.stringify(s.seats)){
                s.deep=data.deep;
                s.seats=data.seats;
                if(data.deep.phase==='已失效')s.stale=true;
                drawReview();controls();
                if(!dirty)status('深度审查 · '+data.deep.phase);
            }
        }catch{status('暂时无法同步深审进度，将自动重试');}
        finally{polling=false;}
    }
    setInterval(poll,2500);
    function summary(){
        const c=read();
        return [['目标',c.goal],['输入',c.formula?'纯公式题':c.inputs.join('、')],['约束',c.constraints],['交付',c.output],
                ['模型',[$('family').selectedOptions[0].textContent,c.baseline,c.candidate].filter(Boolean).join(' · ')],
                ['指标',c.metric+' '+(c.direction==='min'?'越小越好':'越大越好')],['依据',c.reason],
                ['假设',c.assumptions],['验证',c.validation],['数学定义',c.equation],
                ['符号',c.symbols.map(r=>r.name+' = '+r.meaning+'（'+r.unit+'，'+r.kind+'）').join('；')]];
    }
    function go(i){
        page=i;
        pages.forEach((p,j)=>p.hidden=i!==j);
        $('body').scrollTop=0;
        if(i===2&&state){
            $('summary').replaceChildren();
            for(const [key,val] of summary()){
                add($('summary'),'strong',key);
                const p=add($('summary'),'p',val.trim()||'待填');
                if(key==='数学定义')math(p,val,true);
            }
        }
        controls();
    }
    async function request(action,decision){
        if(busy)return false;
        const q=$('question').value;
        const body={action,revision:state?.revision||0};
        if(action.startsWith('deep_'))Object.assign(body,{fingerprint:state.fingerprint,pending:state.deep?.pending});
        if(action==='deep_retry'&&decision)body.target=decision;
        if(action.startsWith('debate_')){
            Object.assign(body,{fingerprint:state.fingerprint,pending:state.debate?.pending,target:decision});
            if(action==='debate_start'){
                if(!$('repeats').reportValidity())return false;
                Object.assign(body,{parallel:$('parallel').checked,top:Number($('top').value),repeats:Number($('repeats').value)});
            }
        }
        if(action==='review') Object.assign(body,{decision,note:$('note').value,fingerprint:state.fingerprint});
        if(action==='analyze'||action==='save')body.config=read();
        if(action==='save'&&state.deep&&(dirty||state.stale)&&!await window.mtConfirm('方案或输入变化会终止当前深审并清除本问审查记录，继续保存？'))return false;
        if(action==='save'&&state.debate&&(dirty||state.stale)&&!await window.mtConfirm('保存新版本会解除本问与旧论证的关联。继续保存？'))return false;
        busy=true;failed=false;controls();status('正在核对本问…');
        try{
            const res=await fetch('/api/modeler/'+q,{method:'POST',cache:'no-store',headers:{
                'X-Session-Token':window.__SESSION_TOKEN__,'Content-Type':'application/json'},body:JSON.stringify(body)});
            const data=await res.json();
            if(!res.ok||data.question!==q)throw Error(data.detail||'分题不一致');
            if(action!=='analyze')dirty=false;
            if(action==='load'||action==='review'||action==='deep_adopt'||action==='deep_start')$('note').value='';
            if(action==='load'){
                $('parallel').checked=!!data.debate?.parallel&&(parallelAvailable||!!Object.keys(data.debate.pending).length);
                $('top').value=String(data.debate?.top||1);
                $('repeats').value=String(data.debate?.repeats||3);
            }
            show(data,action==='save');
            if(action==='load')go(0);
            else if(page===2)go(2);
            if(action.startsWith('deep_')){
                status(action==='deep_adopt'?'已采纳，请核对修订后填写人工依据':'深度审查 · '+data.deep.phase);
                return true;
            }
            if(action.startsWith('debate_')){status('多模型论证 · '+data.debate.phase);return true;}
            if(action==='load' && !data.revision && data.issues.every(draftGap)){
                status('粘贴题面或导入文件即可开始');
                return true;
            }
            status((action==='save'?'已保存':action==='review'?'已记录审查':dirty?'分析完成 · 尚未保存':'已加载')+
                ' · '+(data.approved?'可交接':data.issues.length+' 个待补项'));
            return true;
        }catch(e){failed=true;status(e.message);if(state)$('question').value=state.question;return false;}
        finally{busy=false;controls();}
    }
    const discard=async()=>!busy&&(!(dirty||$('note').value.trim())||await window.mtConfirm('放弃本问未保存的修改或审查意见？'));
    async function start(question, initialPage=0){
        const list=qs();
        state=null;dirty=false;$('body').hidden=true;
        $('question').replaceChildren();
        for(const q of list)add($('question'),'option',q+' · 第 '+q.slice(1)+' 问').value=q;
        if(list.includes(question||window.activeChannel))$('question').value=question||window.activeChannel;
        box.showModal();go(0);
        if(!list.length){status('请先加入 q1 至 q999 分题频道。');return;}
        if(await request('load'))go(initialPage);
    }
    function lookup(problem){
        if(busy || !state)return;
        const q=$('question').value;
        const topic=[$('goal').value,$('constraints').value,$('problem').value].join(' ').trim();
        window.mtKnowledge({q,role:'md',problem,topic,label:'写入选型依据',insert(row,ref){
            const target=$('reason');
            if(target.value.includes(ref))throw Error('该片段已写入选型依据。');
            const value=[target.value,ref].filter(Boolean).join('\n');
            if(value.length>target.maxLength)throw Error('选型依据空间不足，请精简或只关联本问。');
            target.value=value;
            target.dispatchEvent(new Event('input',{bubbles:true}));
            go(1);
            target.focus();
        }});
    }
    $('kb').onclick=()=>lookup(true);
    $('theory').onclick=()=>lookup(false);
    open.onclick=()=>start();
    window.openModelDebate=q=>start(q,3);
    $('question').onchange=async ()=>{if(await discard())request('load');else $('question').value=state.question;};
    $('close').onclick=async ()=>{if(await discard())box.close();};
    $('back').onclick=$('close').onclick;
    $('next-workspace').onclick=async ()=>{if(!await discard())return;box.close();document.getElementById('pg-open')?.click();};
    box.oncancel=e=>{e.preventDefault();$('close').click();};
    $('body').oninput=e=>{
        const t=e.target;
        clearFieldErrorFor(t);
        if(t===$('note')||t===$('file')||$('debate').contains(t))return;
        if(t===$('family'))options();
        if(t===$('problem'))$('parts').replaceChildren();
        if(t===$('formula')&&t.checked)all('#md-files input').forEach(i=>i.checked=false);
        if($('files').contains(t))$('formula').checked=false;
        if(t===$('formula')||$('files').contains(t)){
            $('sample').hidden=!$('files').querySelector('input:checked');
            $('data').textContent='重新检查后显示抽样结果。';
        }
        changed();
    };
    $('read').onclick=()=>$('file').click();
    $('file').onchange=async()=>{
        const f=$('file').files[0];if(!f)return;
        $('file').value='';
        if(f.size>128000||!/\.(txt|md)$/i.test(f.name)){status('请选择 UTF-8 TXT 或 MD 小文件。');return;}
        if($('problem').value&&!await window.mtConfirm('替换现有题面摘录？'))return;
        busy=true;controls();
        try {
            const text=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer());
            if(text.length>24000)throw Error();
            $('problem').value=text;$('parts').replaceChildren();changed();
        }catch{status('请检查 UTF-8 编码或粘贴 24000 字以内的摘录。');}
        finally{busy=false;controls();}
    };
    $('add').onclick=()=>{
        if(all('.md-symbol').length>=40){status('已达 40 项上限');return;}
        symbol();changed();$('symbols').lastChild.querySelector('input').focus();
    };
    $('copy').onclick=async()=>{
        try{await navigator.clipboard.writeText($('equation').value);status('已复制 LaTeX');}
        catch{$('equation').select();status('按 Ctrl+C 复制');}
    };
    $('analyze').onclick=()=>request('analyze');
    $('save').onclick=()=>request('save');
    $('debate-start').onclick=async ()=>{
        const mode=$('parallel').checked?'两席将在各自目录读取输入副本并执行候选算法，编程手负责基线与统一复评。':'具备运行工具的编程手会在独立目录执行实验。';
        if(await window.mtConfirm('各席位会收到本问任务定义和抽样统计，并进行交叉评分。'+mode+'确认材料已脱敏、允许本机运行生成的代码并启动？'))request('debate_start');
    };
    $('debate-stop').onclick=async ()=>{
        if(await window.mtConfirm('停止后续派工并忽略迟到回执。正在执行的任务可能继续。确认停止？'))request('debate_stop');
    };
    $('debate-retry').onclick=async ()=>{
        if(await window.mtConfirm('为实验创建新目录。已开始的旧任务可能继续。是否继续？'))request('debate_retry');
    };
    $('debate-verify').onclick=()=>request('debate_verify');
    $('begin').onclick=async ()=>{
        if(await window.mtConfirm('将向所配置的模型服务发送任务定义、选型、公式、符号、匿名抽样计数及必要审查意见。不会自动附带完整题面或原始文件。回复会写入本问频道。会消耗模型额度并替换旧审查记录，确认已脱敏并启动？'))request('deep_start');
    };
    $('retry').onclick=async ()=>{
        if(await window.mtConfirm('仅重新派发本轮待回复任务，旧回执失效。仍在运行的请求可能额外计费，继续？'))request('deep_retry');
    };
    $('pause').onclick=async ()=>{
        if(await window.mtConfirm('保留已收意见和修订稿，忽略暂停前未完成的回执。已发出的请求可能仍会计费，确认暂停？'))request('deep_pause');
    };
    $('resume').onclick=async ()=>{
        if(await window.mtConfirm('按保存的进度重新派发未完成任务，会消耗模型额度。继续深审？'))request('deep_resume');
    };
    $('stop').onclick=async ()=>{
        if(await window.mtConfirm('停止后续派发并忽略晚到的回执。已发出的请求可能仍会完成。本版需重新审查，继续？'))request('deep_stop');
    };
    $('adopt').onclick=async ()=>{
        if(await window.mtConfirm('用通过深审的修订稿更新本问并清空人工意见？请在采纳后复核公式与修改项。'))request('deep_adopt');
    };
    async function navigate(i){
        if(i>0&&dirty&&!await request('analyze'))return;
        go(i);
    }
    for(const b of all('nav button'))b.onclick=()=>navigate(+b.dataset.page);
    $('next').onclick=()=>navigate(page+1);
    for(const b of all('[data-decision]'))b.onclick=()=>request('review',b.dataset.decision);
    $('transfer').onclick=async()=>{
        if(!await discard())return;
        busy=true;controls();
        try{
            if(await window.prefillProgrammer(state.question,state.fingerprint))box.close();
            else status('无法打开编程手，请检查频道和面板状态。');
        }catch(e){status(e.message);}
        finally{busy=false;controls();}
    };
    $('draft').onclick=async()=>{
        const q=state.question,stage=['审题','建模','复核'][page],input=document.getElementById('input');
        if(!qs().includes(q))return;
        if(dirty&&(!await window.mtConfirm('先保存本问，再生成聊天草稿？')||!await request('save')))return;
        if(!await discard())return;
        if(input.value.trim()&&!await window.mtConfirm('替换现有聊天草稿？'))return;
        const text=summary().map(([k,v])=>k+' · '+v).join('\n').replaceAll('@','＠');
        const prompt=['阅读题面和附件，逐问核对目标、约束、缺失信息和交付物。','请建模手推导并比较基线与候选，注明依据、单位、参数来源和失效条件。未试算不得给出精度。','请非原作者独立审查公式、反例、量纲、数据泄漏及可实现性。列出证据和返工项，勿执行求解。'][page];
        if(window.activeChannel!==q)window.switchChannel(q);
        if(window.activeChannel!==q){status('切换频道失败');return;}
        input.value='@'+window.modelTeam.leader+' 【'+q+' · '+stage+'】'+prompt+'\n'+text+'\n仅处理本问，未提供题面时先索取信息。以【阶段汇总】列出证据和待核项。';
        input.dispatchEvent(new Event('input',{bubbles:true}));box.close();input.focus();
    };
    function download(glossary){
        const q=state.question,title=glossary?'术语表格':'题目分析报告';
        const safe=s=>s.replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('|','\\|').replace(/\r?\n/g,' ');
        const lines=['# '+q+' · '+title,'',dirty?'未保存草稿':state.stale?'原审查已失效':state.review?'人工审查 · '+state.review.decision:'待审查',''];
        if(glossary){
            lines.push('| 符号 | 含义 | 单位 | 类别 |','|---|---|---|---|');
            for(const r of read().symbols)lines.push('| $'+safe(r.name)+'$ | '+[r.meaning,r.unit,r.kind].map(safe).join(' | ')+' |');
        }else{
            for(const [k,v] of summary())lines.push('## '+k,'',k==='数学定义'?'$$\n'+v+'\n$$':safe(v),'');
            if(!dirty&&!state.stale&&state.review)lines.push('## 审查依据','',safe(state.review.note));
            if(!dirty&&state.deep)lines.push('## 深度审查 · '+(state.stale?'已失效':state.deep.phase),'',
                ...reviewLines(state.deep).flatMap(line=>[safe(line),'']));
        }
        const a=document.createElement('a');
        a.href=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/markdown;charset=utf-8'}));
        a.download=q+'_'+title+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
    }
    $('report').onclick=()=>download(false);$('glossary').onclick=()=>download(true);
    if(location.hash==='#modeler'){
        const observer=new MutationObserver(begin);
        function begin(){
            if(!qs().length)return;
            observer.disconnect();history.replaceState(null,'',location.pathname+location.search);start();
        }
        observer.observe(document.getElementById('channel-tabs'),{childList:true});begin();
    }
})();
