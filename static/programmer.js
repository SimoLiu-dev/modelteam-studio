(() => {
    'use strict';
    const open = document.createElement('button');
    open.id = 'pg-open';
    open.textContent = '编程手';
    document.getElementById('mm-open').before(open);
    const box = document.createElement('dialog');
    box.id = 'pg';
    box.setAttribute('aria-labelledby','pg-title');
    box.innerHTML = '<header class="mt-dialog-head"><div class="mt-dialog-head-left"><strong id="pg-title">编程手</strong><select aria-label="选择小问"></select></div>'+
        '<div class="mt-dialog-head-right"><span id="pg-status" class="mt-chip mt-chip-idle" role="status"></span>'+
        '<button id="pg-exit" class="mt-dialog-close" aria-label="关闭">✕</button></div></header>'+
        '<div class="pg-toolbar"><div id="pg-modes"><button id="pg-single" aria-pressed="true">01　单方案求解</button><button id="pg-multi" aria-pressed="false">02　多方案对比</button></div>'+
        '<button id="pg-detach" hidden>解除建模关联</button>'+
        '<div id="pg-debate" hidden></div></div>'+
        '<div class="pg-grid"><section><h3>01　任务配置　<button id="pg-kb">查算法资料</button></h3>'+
        '<label>模型、约束与验收标准<textarea id="pg-goal" maxlength="1600" rows="4" placeholder="例　按已确认模型计算各组预测值，留出最后 20% 样本验证，报告 MAE 和单位。"></textarea></label>'+
        '<div class="pg-pair"><label>随机种子<input type="number" id="pg-seed" min="0" max="4294967295" required placeholder="例 42"></label>'+
        '<label>每步超时（秒）<input type="number" id="pg-timeout" min="1" max="7200" required placeholder="例 300"></label></div>'+
        '<h4>输入文件 <span class="pg-path">inputs/ · 只读</span></h4><div id="pg-files"></div>'+
        '<label><input type="checkbox" id="pg-formula">纯公式题，无输入文件</label>'+
        '<div id="pg-profiles"></div>'+
        '<div id="pg-advice"></div>'+
        '<div id="pg-preflight"><h3>02　运行前检查</h3><div id="pg-checks"></div>'+
        '<label title="仅本次任务生效"><input type="checkbox" id="pg-fix">自动调试与修复</label>'+
        '<small>允许备份后修复脚本中的全角标点，失败回滚。派工后由编程手最多再修复两轮，保留原验收条件。</small>'+
        '<details><summary>本机 PowerShell 命令</summary><code id="pg-command"></code><button id="pg-copy">复制复跑命令</button>'+
        '<small>仅在项目根目录运行已审阅的脚本。网页不会执行代码。</small></details></div></section>'+
        '<section><details id="pg-research"><summary>科研实验 · 本地分析</summary></details>'+
        '<div id="pg-experiment" hidden><h3>03　配对实验</h3>'+
        '<div class="pg-pair"><label>问题类型<select id="pg-family"></select></label>'+
        '<label>每方案重复次数<input id="pg-repeats" type="number" min="2" max="10" value="3" required placeholder="例 3"></label></div>'+
        '<label>方案标识 · 首项为基线<input id="pg-methods" type="text" maxlength="130" placeholder="last moving trend"></label>'+
        '<small>2–6 个方案，以空格或逗号分隔。使用小写英文、数字与下划线。</small>'+
        '<div class="pg-pair"><label>主指标<input id="pg-metric" type="text" maxlength="20" placeholder="例 mae"></label>'+
        '<label>评价方向<select id="pg-direction"><option value="min">越小越好</option><option value="max">越大越好</option></select></label></div>'+
        '<label><input type="checkbox" id="pg-chart" checked>导出对比图 · PDF / SVG / 400 DPI PNG</label>'+
        '<p id="pg-budget"></p><div id="pg-starter"></div><h3>04　对比结果</h3><div id="pg-ranking"></div></div>'+
        '<div id="pg-regular"><div id="pg-delivery"><button id="pg-auto">自动交付</button> <span id="pg-progress" role="status"></span><div id="pg-package"></div></div><h3>03　求解与独立复跑</h3><div id="pg-run"></div>'+
        '<h3>04　绘图数据核验</h3><div id="pg-figures"></div>'+
        '<small>仅核对已声明的键与数据列。图面、单位与变换口径请到「进度与复核」检查。</small></div></section></div>'+
        '<footer class="mt-dialog-foot"><div class="mt-dialog-foot-left"><button id="pg-board">进度与复核</button>'+
        '<button id="pg-back">返回聊天室</button><button id="pg-next-workspace">打开论文手</button></div>'+
        '<div class="mt-dialog-foot-right"><button id="pg-save">保存配置</button><button id="pg-check">重新预检</button>'+
        '<button data-task="对比实验" class="primary" hidden>生成对比草稿</button>'+
        '<button data-task="求解" class="primary">生成求解草稿</button><button data-task="绘图">绘图草稿</button>'+
        '<button data-task="复核">复核草稿</button><small>确认发送后由当前总控分工。请勿填写密钥或敏感原文。</small></div></footer>';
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
            tip.id = 'mt-tip-pg-' + (++index);
            tip.hidden = true;
            tip.textContent = text;
            info.setAttribute('aria-describedby', tip.id);
            wrap.append(info, tip);
            small.replaceWith(wrap);
        }
    }
    iconifyHints(box);
    // Keep the chart help beside its heading instead of a separate row.
    const regular=box.querySelector('#pg-regular');
    regular.querySelector('h3:last-of-type').append(regular.querySelector('.mt-info-wrap'));
    const find = selector => box.querySelector(selector);
    const get = id => find('#pg-'+id);
    const select = find('select');
    const workspace = window.codeWorkspace?.(box, select);
    window.mtApplyEditorTheme = dark => { try { workspace?.setTheme?.(dark); } catch {} };
    box.append(box.querySelector('.mt-dialog-foot'));
    const grid = find('.pg-grid');
    const status = get('status');
    const input = document.getElementById('input');
    const questions = () => (window.channelList || []).filter(ch=>/^q[1-9][0-9]{0,2}$/.test(ch));
    let state, busy=false, dirty=false, multi=false, imageURL, lastPlan, ticket;
    function add(parent, tag, text, cls='') {
        const el = document.createElement(tag);
        const chip=['ok','risk','wait'].includes(cls);
        el.className=chip ? '' : cls;
        if(chip && ['td','tr','summary'].includes(tag)){
            if(tag==='tr') el.dataset.rank='best';
            else {
                const badge=document.createElement('span');
                window.mtStatus(badge,cls,text);
                el.append(badge);
            }
            parent.append(el);
            return el;
        }
        if(chip) window.mtStatus(el,cls,text);
        el.textContent = text;
        parent.append(el);
        return el;
    }
    function controls() {
        grid.inert = busy || !state;
        select.disabled = busy;
        for (const id of ['single','multi']) get(id).disabled=busy || !state;
        get('copy').disabled = busy || !command() || get('command').textContent!==command();
        box.querySelectorAll('footer button').forEach(b=>b.disabled=busy || !state);
        get('exit').disabled = get('board').disabled = busy;
    }
    function command() {
        if(state?.model_stale) return '';
        const base=multi?state?.comparison?.command:state?.command;
        return base ? base+(get('fix').checked?' --fix':'') : '';
    }
    function updateSteps(){
        window.mtStep(get('single'),!multi,!dirty && state?.receipt?.current);
        window.mtStep(get('multi'),multi,!dirty && state?.comparison?.summary?.ok);
    }
    function showMode(value) {
        multi=value;
        // Keep the preflight beside the form in single mode. Comparison needs its own column.
        if(multi)get('advice').after(get('preflight'));
        else get('regular').prepend(get('preflight'));
        get('regular').hidden=multi;
        get('experiment').hidden=!multi;
        updateSteps();
        find('[data-task="对比实验"]').hidden=!multi;
        find('[data-task="求解"]').hidden=multi;
        find('[data-task="绘图"]').hidden=multi;
    }
    function setPlan(p) {
        get('family').value=p.family;
        get('methods').value=p.methods.join(' ');
        get('metric').value=p.metric;
        get('direction').value=p.direction;
        get('repeats').value=p.repeats;
        get('chart').checked=p.chart;
    }
    function plan() {
        return {family:get('family').value,methods:get('methods').value.trim().split(/[\s,，]+/).filter(Boolean),
            metric:get('metric').value.trim(),direction:get('direction').value,
            repeats:get('repeats').valueAsNumber,chart:get('chart').checked};
    }
    function suggest(family) {
        const [,methods,metric,direction]=state.recommendation.options[family];
        setPlan({family,methods:methods.split(' '),metric,direction,repeats:3,chart:true});
    }
    function budget() {
        const p=plan();
        const total=p.methods.length*p.repeats;
        get('budget').textContent=total?p.methods.length+' 个方案 × '+p.repeats+' 组 = '+total+' 次求解，每次另做小样本、核验与独立复跑。':'请填写实验方案';
    }
    function advice() {
        const rec=state.recommendation;
        const area=get('advice');
        area.replaceChildren();
        area.hidden=!multi && !get('goal').value.trim();
        const family=multi?get('family').value:rec.family;
        const [label,names,,,why]=rec.options[family];
        add(area,'h4',(multi?'方案说明 · ':'按任务关键词推荐 · ')+label);
        add(area,'p',why);
        for(const note of rec.hints) add(area,'small',note,'wait');
        const apply=add(area,'button','采用建议 · '+names);
        apply.onclick=async ()=>{
            if (multi && !await window.mtConfirm('用建议替换当前实验方案和评分设置？')) return;
            showMode(true);suggest(family);advice();markDirty();request('check');
        };
    }
    function clearImage() {
        if (imageURL) URL.revokeObjectURL(imageURL);
        imageURL=null;
    }
    function renderStarter(s) {
        const area=get('starter');
        area.replaceChildren();
        renderLocalTool(area,s,false);
        renderLocalTool(area,s,true);
    }
    function renderLocalTool(area,s,study) {
        const prefix=study?s.comparison?.study:s.comparison?.starter;
        if (!prefix) return;
        const forecast=s.config.experiment.family==='forecast';
        const details=add(area,'details','');
        add(details,'summary',study?'岭回归 · 自动调参、灵敏度与消融实验':'本地生成基线脚本 · 无需调用模型');
        if(study) add(details,'small','独立诊断，使用当前主指标与三折验证。仅分析内置岭回归，不会修改已有脚本或方案排名。');
        add(details,'small',forecast?'时间索引须严格递增且等间隔。每次用过去数据预测下一行，验证窗口会重叠。':
            '仅适用于独立数值样本，约 80% 训练。切勿选 ID、事后变量或目标的衍生列。');
        const fields=Object.values(s.profiles)[0].columns.map(c=>c.name);
        const target=add(add(details,'label','目标列'),'select','');
        add(target,'option','请选择').value='';
        const features=add(add(details,'label',forecast?'时间列':'数值特征 · Ctrl 多选'),'select','');
        if (!forecast) features.multiple=true;
        else add(features,'option','请选择').value='';
        for(const name of fields) {
            add(target,'option',name).value=name;
            add(features,'option',name).value=name;
        }
        const unit=add(add(details,'label','指标单位'),'input','');
        unit.type='text';unit.placeholder='件、元或 1';unit.maxLength=30;
        let period,horizon;
        if(forecast) {
            const pair=add(details,'div','','pg-pair');
            period=add(add(pair,'label','周期行数'),'input','');
            horizon=add(add(pair,'label',study?'最终留出行数':'验证行数'),'input','');
            period.type=horizon.type='number';period.value=7;horizon.value=14;
        }
        let penalties;
        if(study) {
            penalties=add(add(details,'label','正则强度 α · 2–20 个不同正数'),'input','');
            penalties.type='text';
            penalties.value='0.001 0.01 0.1 1 10 100';
            if(forecast) add(details,'small','按时间先后验证。使用上期值、上个周期对应值及过去一个周期的均值，逐期预测。');
        }
        const command=add(details,'code','请先选择字段并填写单位。');
        const btn=add(details,'button',study?'复制诊断命令':'复制脚本生成命令');
        btn.disabled=true;
        const quote=x=>"'"+x.replaceAll("'","''")+"'";
        details.oninput=e=>{
            e.stopPropagation();
            const xs=Array.from(features.selectedOptions,o=>o.value).filter(Boolean);
            const args=['--target='+target.value,...xs.map(name=>'--feature='+name),'--unit='+unit.value.trim()];
            if(forecast) args.push('--period='+period.value,'--horizon='+horizon.value);
            btn.disabled=!target.value||!xs.length||xs.includes(target.value)||!unit.value.trim()||
                args.some(x=>/[\x00-\x1f\u2018\u2019\u201a\u201b]/.test(x))||
                (forecast&&(!Number.isInteger(+period.value)||+period.value<2||!Number.isInteger(+horizon.value)||+horizon.value<1));
            if(study) {
                const values=penalties.value.trim().split(/[\s,，]+/).map(Number);
                if(values.length<2 || values.length>20 || new Set(values).size!==values.length ||
                   values.some(x=>!(x>=1e-10 && x<=1e10)) || xs.length>24) {
                    btn.disabled=true;
                    command.textContent='请检查特征数（最多 24）和 α 范围（1e-10 至 1e10），排除重复值。';
                    return;
                }
                args.push('--grid',...values.map(String));
            }
            command.textContent=btn.disabled?'请检查字段、单位或时间窗口。':prefix+' '+args.map(quote).join(' ');
        };
        btn.onclick=async()=>{
            try {await navigator.clipboard.writeText(command.textContent);status.textContent=study?'已复制诊断命令。在项目根目录执行后打开输出目录中的 report.md。':'已复制脚本生成命令。请在项目根目录执行后重新预检。';}
            catch {status.textContent='请选中脚本生成命令手动复制。';}
        };
        add(details,'small',study?'在项目根目录的 PowerShell 运行，每次写入独立的 results/ 子目录。打开 report.md 查看结果。':'仅创建新脚本，不覆盖已有文件。执行后重新预检，审阅代码再复制复跑命令。字段选择只用于本次生成。');
    }
    function renderRanking(s) {
        clearImage();
        const area=get('ranking');
        area.replaceChildren();
        const r=s.comparison?.summary;
        if (!r) return;
        add(area,'p',r.reason,r.ok?'ok':'wait');
        if (r.running) {
            const progress=add(area,'progress','');
            progress.max=r.total;progress.value=r.completed;
            progress.setAttribute('aria-label','已完成的实验次数');
            add(area,'small','每轮另做独立复跑和复评。等待所有方案完成后统一排名。');
        }
        if (!r.ok) return;
        const p=r.plan;
        const fmt=x=>Number(x.toPrecision(5)).toString();
        add(area,'h4',p.metric+' · '+r.unit+' · '+(p.direction==='min'?'越小越好':'越大越好')+' · 基线 '+p.methods[0]);
        const scroll=add(area,'div','','pg-scroll');
        const table=add(scroll,'table','');
        const head=add(table,'tr','');
        for(const col of ['名次','方案','均值','标准差','提升量','耗时 / s']) add(head,'th',col);
        for(const row of r.scores) {
            const tr=add(table,'tr','',row.rank===1?'ok':'');
            for(const val of [row.rank,row.method,fmt(row.mean),fmt(row.sd),fmt(row.gain),fmt(row.seconds)]) add(tr,'td',val);
        }
        add(area,'small','提升量使用原指标单位，正值表示更好。耗时取中位数，含进程启动。名次只按均值，不代表显著差异。');
        add(area,'p','兼顾均值与耗时，可关注 '+r.scores.filter(row=>row.pareto).map(row=>row.method).join('、')+'。');
        const extra=add(area,'details','');
        add(extra,'summary','配对胜负与最差表现');
        for (const row of r.scores) {
            add(extra,'p',row.method+' · 最差 '+fmt(row.worst)+(row.method===p.methods[0]?' · 基线':
                ' · '+row.wins+' 胜 '+row.ties+' 平 '+(p.repeats-row.wins-row.ties)+' 负'));
        }
        add(area,'code','results/'+s.question+'_comparison.md\nresults/'+s.question+'_comparison.csv\nresults/'+s.question+'_trials.csv');
        if(p.chart) {
            const img=add(area,'img','');
            img.alt='方案得分分布和求解时间';
            fetch('/api/model-preview/compare_'+s.question+'_preview.png',{headers:{'X-Session-Token':window.__SESSION_TOKEN__},cache:'no-store'})
                .then(res=>{if(!res.ok)throw Error();return res.blob();})
                .then(blob=>{if(box.open && img.isConnected) img.src=imageURL=URL.createObjectURL(blob);})
                .catch(()=>{img.alt='请到 figures/ 查看对比图';});
        }
    }
    function settings() {
        return {
            goal:get('goal').value, seed:get('seed').valueAsNumber, timeout:get('timeout').valueAsNumber,
            formula:get('formula').checked,...(multi?{experiment:plan()}:{}),
            inputs:Array.from(get('files').querySelectorAll('input:checked'),el=>el.value)
        };
    }
    function renderProfiles(profiles) {
        const container = get('profiles');
        container.replaceChildren();
        for (const [path, profile] of Object.entries(profiles)) {
            const group = add(container,'details','');
            const hits = profile.columns.filter(c=>c.missing || c.nonfinite).length;
            add(group,'summary',path.slice(7)+' · 列检查'+(hits?' · '+hits+' 列需关注':''),hits?'wait':'');
            add(group,'small','仅抽查前 '+profile.rows+' 条记录'+(profile.truncated?'，展示前 40 列':'')+'。空白单独统计，NaN 和 Inf 计入非有限值。');
            const table = add(group,'table','');
            const header = add(table,'tr','');
            for (const h of ['字段','有限数值','空白','非有限']) add(header,'th',h);
            for (const c of profile.columns) {
                const tr = add(table,'tr','');
                add(tr,'td',c.name);
                add(tr,'td',c.numeric);
                add(tr,'td',c.missing,c.missing?'wait':'');
                add(tr,'td',c.nonfinite,c.nonfinite?'risk':'');
            }
        }
    }
    const needsInput=issue=>issue.startsWith('请选择本问输入');
    function setupResearch(q) {
        const panel=get('research');
        panel.open=false;
        panel.replaceChildren(panel.querySelector('summary'));
        const form=add(panel,'div',''), output=add(panel,'div','');
        output.setAttribute('aria-live','polite');
        function field(parent,title,choices,value) {
            const label=add(parent,'label',title);
            const el=add(label,choices?'select':'input','');
            if(choices) for(const item of choices) {
                const [key,name]=Array.isArray(item)?item:[item,item];
                add(el,'option',name).value=key;
            }
            el.value=value??'';
            return el;
        }
        function results(data) {
            const names={window:'窗口',mae:'MAE',naive:'基线 MAE',seed:'种子',A:'A 命中',B:'B 命中',
                count:'场景',delta_pp:'差值（百分点）',low_pp:'剔除后最低',high_pp:'剔除后最高'};
            for(const note of data.notes) add(output,'p',note);
            const list=add(output,'details','');
            add(list,'summary','逐项结果 · '+data.jobs.length+' 项');
            for(const job of data.jobs) {
                add(list,'b',job);
                add(list,'p',Object.entries(data.results[job]).map(([key,n])=>
                    names[key]+' '+Number(n.toPrecision(6))).join(' · '));
            }
            add(output,'button','下载实验报告 JSON').onclick=()=>{
                const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
                const link=document.createElement('a');
                link.download=q+'-research.json'; link.href=url; link.click();
                setTimeout(()=>URL.revokeObjectURL(url),30000);
            };
            add(output,'button','生成科研图并联动论文').onclick=()=>requestLab(
                {action:'publish',source:data.source,options:data.options,sha256:data.sha256},
                publication=>add(output,'p','已生成图表及论文证据 · '+publication.files.figure));
        }
        function teamStatus(data){
            if(!data.phase){add(output,'p','尚无自主科研任务。');return;}
            add(output,'p','自主科研 · '+data.phase+' · 上限 '+data.modelBudget+' 回合');
            add(output,'small','建模席 '+data.planner+' · 复核席 '+data.reviewer);
            if(data.proposal)add(output,'p',data.proposal.hypothesis);
            if(data.review)add(output,'p',data.review.note);
            if(data.reason)add(output,'p',data.reason);
            if(data.publication)add(output,'p','论文手可引用 · '+data.publication.files.figure);
            if(data.phase==='待补充' && data.review?.note.includes('固定'))
                add(output,'button','补算固定策略（最多 3 个本地实验）').onclick=()=>
                    requestLab({action:'team-supplement',budget:3},teamStatus);
            if(data.phase==='补充已核验，待复评')
                add(output,'button','补充复评（新增 1 回合）').onclick=()=>
                    requestLab({action:'team-recheck',modelBudget:1},teamStatus);
            if(data.finalReview)add(output,'p',data.finalReview.note);
            if(data.phase==='需处理' || ['规划','执行','复核','绘图','复评'].includes(data.phase))
                add(output,'button','继续科研任务').onclick=()=>requestLab({action:'team-resume'},teamStatus);
        }
        async function requestLab(body, callback) {
            if(form.inert)return;
            form.inert=true;
            output.textContent='正在读取本地数据…';
            try {
                const response=await fetch('/api/research/'+q,{method:'POST',
                    headers:{'X-Session-Token':window.__SESSION_TOKEN__,'Content-Type':'application/json'},
                    body:JSON.stringify(body)});
                const data=await response.json();
                if(!response.ok)throw new Error(data.detail||'分析失败');
                output.replaceChildren();
                callback(data);
            } catch(error) {
                output.textContent=error.message;
                if(['sources','inspect'].includes(body.action))add(output,'button','刷新文件列表').onclick=()=>inspect();
            } finally {form.inert=false;}
        }
        function inspect(source) {
            requestLab({action:'sources'},data=>{
                form.replaceChildren();
                if(!data.sources.length){
                    add(form,'p','请将 CSV 放到 inputs，或生成 results/'+q+'_results.csv。');
                    add(form,'button','刷新数据').onclick=()=>inspect();
                    return;
                }
                const file=field(form,'数据文件',data.sources,source||data.sources[0]);
                file.onchange=()=>loadColumns(file);
                queueMicrotask(()=>loadColumns(file));
            });
        }
        function loadColumns(file) {
            form.replaceChildren(file.parentElement);
            requestLab({action:'inspect',source:file.value},data=>{
                add(form,'small',data.rows+' 行 · 仅运行内置算法 · 不调用模型');
                const mode=field(form,'实验类型',[['forecast','滚动预测与抗噪性'],['paired','双方案参数敏感性']],data.options.mode);
                const settings=add(form,'div','');
                function configure(){
                    settings.replaceChildren();
                    const opts=data.options, cols=data.columns, controls={};
                    const fields=mode.value==='forecast'?
                        {time:'时间列',target:'预测目标列',repeats:'噪声扰动次数（1–20）'}:
                        {parameter:'参数列',variant:'方案列',outcome:'命中列（0 或 1）',scenario:'场景列（英文逗号分隔）',filters:'筛选（可选）'};
                    for(const [key,name] of Object.entries(fields)){
                        const free=['repeats','scenario','filters'].includes(key);
                        const el=field(settings,name,free?null:cols,opts[key]??(free?'':cols[key==='target'?1:0]));
                        if(key==='repeats'){el.type='number'; el.value=opts.repeats??3;}
                        if(key==='filters')el.placeholder='例 step=1,selected=1';
                        controls[key]=el;
                    }
                    const budget=field(settings,'最多新增实验数（0–32）',null,10);
                    budget.type='number';
                    add(settings,'button','预览实验计划').onclick=()=>{
                        const options={mode:mode.value};
                        for(const [k,el] of Object.entries(controls))options[k]=k==='repeats'?el.valueAsNumber:el.value;
                        const params={source:file.value,options,budget:budget.valueAsNumber};
                        requestLab({...params,action:'plan'},plan=>{
                            add(output,'p',plan.detail);
                            add(output,'small',plan.jobs.join(' · '));
                            add(output,'p','新增 '+plan.new+' 项 · 复用 '+plan.reused+' 项 · 模型 0 回合');
                            if(plan.new>plan.budget){add(output,'p','超出预算，请调整后重新预览。');return;}
                            add(output,'button',plan.new?'运行本地实验':'查看已缓存结果','primary').onclick=()=>
                                requestLab({...params,action:'run',token:plan.token},results);
                            add(output,'button','自主科研（最多 2 回合）').onclick=()=>
                                requestLab({...params,action:'team-start',token:plan.token,modelBudget:2},teamStatus);
                        });
                    };
                    add(settings,'button','查看自主科研进度').onclick=()=>requestLab({action:'team-status'},teamStatus);
                }
                mode.onchange=configure;
                configure();
            });
        }
        form.oninput=()=>output.replaceChildren();
        panel.ontoggle=()=>{if(panel.open&&!form.childElementCount)inspect();};
    }
    function render(s,initial) {
        if(initial || get('research').dataset.q!==s.question) {
            get('research').dataset.q=s.question;
            setupResearch(s.question);
        }
        const debate=s.debate, panel=get('debate');
        panel.replaceChildren();
        panel.hidden=!debate?.job;
        if(debate?.job){
            add(panel,'p','建模手论证实验 · '+debate.phase+' · '+debate.job.config.experiment.methods.join(' / '));
            if(debate.result?.leaders?.length){
                const names=debate.result.leaders;
                add(panel,'strong',(names.length>1?'主指标并列':'主指标领先')+' · '+names.join(' / '));
            }
            add(panel,'code',debate.job.folder);
            add(panel,'button','查看论证与实验').onclick=async ()=>{
                if(!await discard())return;
                box.close();window.openModelDebate(s.question);
            };
        }
        const c = s.config;
        get('goal').value = c.goal;
        get('seed').value = c.seed;
        get('timeout').value = c.timeout;
        get('formula').checked = c.formula;
        const list = get('files');
        list.replaceChildren();
        for (const name of new Set([...s.candidates,...c.inputs])) {
            const label = add(list,'label','');
            const item = add(label,'input','');
            item.type = 'checkbox';
            item.value = name;
            item.checked = c.inputs.includes(name);
            label.append(name.slice(7));
            if (s.notes[name]) add(label,'small',s.notes[name]);
        }
        if (!list.childElementCount) add(list,'small','将文件放入 inputs/ 后点「重新预检」。');
        renderProfiles(s.profiles||{});
        showMode(!!c.experiment);
        get('family').replaceChildren();
        for(const [k,o] of Object.entries(s.recommendation.options)) add(get('family'),'option',o[0]).value=k;
        if(multi) setPlan(c.experiment);
        else suggest(s.recommendation.family);
        advice();budget();renderRanking(s);renderStarter(s);
        const checks = get('checks');
        checks.replaceChildren();
        for (const issue of s.issues) {
            if(initial && needsInput(issue)){
                const pick=add(checks,'button','选择输入文件或确认纯公式题 →','pg-pick');
                pick.onclick=()=> (list.querySelector('input')||get('formula')).focus();
            } else add(checks,'p',issue,'risk');
        }
        const scripts=Object.entries(s.comparison?.scripts||s.scripts);
        const absent=scripts.filter(([,value])=>value==='缺少脚本');
        for (const [key,value] of scripts) {
            if(value!=='缺少脚本')add(checks,'p',key+' · '+value,value==='语法正常'?'ok':'risk');
        }
        if(absent.length){
            const details=add(checks,'details','');
            add(details,'summary',absent.length+' 个脚本待创建，可交给编程手');
            for(const [path] of absent)add(details,'small',path);
        }
        if(scripts.length>absent.length)add(checks,'small','语法检查不执行脚本，也不验证算法。');
        get('command').textContent = command() || '请先处理输入或环境问题。';
        const run = get('run'), r = s.receipt;
        run.replaceChildren();
        for (const issue of s.failures) add(run,'p',issue+'，请到「进度与复核」处理。','risk');
        if(initial && r.reason==='等待本轮运行记录' && !s.failures.length)
            add(run,'p','求解完成后，在这里核对结果与独立复跑记录。','pg-note');
        else add(run,'p',r.reason, r.current?'ok':r.phase || r.ok?'risk':'wait');
        if (r.diagnostic) add(run,'p',r.diagnostic,'risk');
        if (r.started) add(run,'small','记录时间　'+new Date(r.started*1000).toLocaleString());
        for (const step of r.steps) {
            add(run,'p',step.phase+'　退出码 '+step.code+'　'+step.seconds+' s',step.code?'risk':'');
        }
        if (r.current) {
            add(run,'p','独立复跑　'+r.replay_seconds+' s · CSV 指纹一致','ok');
            add(run,'p',r.rows+' 行结果　种子 '+r.seed);
            for (const [key,v] of Object.entries(r.metrics)) {
                add(run,'p',key+'　'+v.value+' '+v.unit+(v.lower_bound==null?'':'　下限 '+v.lower_bound)+(v.upper_bound==null?'':'　上限 '+v.upper_bound));
            }
            add(run,'code','SHA-256　'+r.result_sha256);
        } else if (r.phase && !r.ok) {
            const tips = {'小样本':'检查 --smoke 分支和最小算例断言。','正式求解':'检查读取路径、输出表头与非有限值。',
                '核验':'检查独立算法、单位、指标上限及边界断言。','独立复跑':'检查随机源、排序和未声明的输入。',
                '校验文件':'检查运行期间是否有并发改写。','准备':'检查文件名、目录和权限。'};
            if (tips[r.phase]) add(run,'small',tips[r.phase]);
        }
        const figs = get('figures');
        figs.replaceChildren();
        if (!s.charts.length) add(figs,'p','出图后，在这里核对图表与求解数据。','pg-note');
        for (const chart of s.charts) {
            add(figs,'h4',chart.name);
            add(figs,'p',chart.note,chart.tone);
        }
    }
    function validate(show=false){
        const errors={};
        const id=/^[a-z][a-z0-9_]{0,19}$/;
        for(const name of ['seed','timeout',...(multi?['repeats']:[])]){
            const field=get(name);
            if(!field.validity.valid)errors[name]='请输入 '+field.min+' 到 '+field.max+' 的整数。';
        }
        if(multi){
            const p=plan();
            if(p.methods.length<2||p.methods.length>6||new Set(p.methods).size!==p.methods.length||p.methods.some(m=>!id.test(m)))
                errors.methods='请填写 2–6 个不同标识，以小写字母开头，仅含小写字母、数字和下划线，最多 20 字符。';
            if(!id.test(p.metric)) errors.metric='主指标须以小写字母开头，仅含小写字母、数字和下划线，最多 20 字符。';
        }
        for(const name of ['seed','timeout','repeats','methods','metric'])window.mtField(get(name),errors[name]);
        if(show && Object.keys(errors).length){
            get(Object.keys(errors)[0]).focus();
            window.mtStatus(status,'risk','请修正标红字段。');
        }
        return !Object.keys(errors).length;
    }
    async function request(action, transfer=null) {
        if (busy || !select.value) return false;
        const body = {action};
        if (transfer) body.model_ticket=transfer;
        if (action !== 'load') {
            if (!state) return false;
            body.model_ticket=ticket;
            if(!validate(true)) return false;
            body.config = settings();
            if (action==='save' && !multi && lastPlan) body.last_experiment=lastPlan;
            body.revision = state.revision;
        }
        const q = select.value;
        busy = true;
        controls();
        window.mtStatus(status,'info','正在核对本问文件…');
        try {
            const res = await fetch('/api/programmer/'+q, {
                method:'POST', cache:'no-store', headers:{'X-Session-Token':window.__SESSION_TOKEN__,
                    'Content-Type':'application/json'}, body:JSON.stringify(body)
            });
            const result = await res.json();
            if (!res.ok) throw Error(result.detail || '预检失败');
            if (result.question !== q) throw Error('频道已变更，请重新打开。');
            state = result;
            ticket=result.model_ticket||null;
            get('detach').hidden=!ticket;
            if(action==='load') get('fix').checked=false;
            if(action!=='check') lastPlan=result.last_experiment||null;
            if (action !== 'check') dirty = !!transfer;
            const initial=action==='load' && !state.revision && !transfer;
            if(action==='load')grid.scrollTop=0;
            render(state,initial);
            if(action==='load')watchDelivery(q);
            validate();
            const alerts=state.issues.filter(msg=>!initial || !needsInput(msg));
            window.mtField(get('formula'),alerts.find(msg=>/输入|缺失|不可读/.test(msg)));
            status.textContent = alerts.length?'请检查输入或环境':initial?'待配置':
                action==='save'?'配置已保存':dirty?'预检完成 · 未保存':'输入设置有效';
            if (ticket) status.textContent=state.model_stale?'建模方案或数据已变动，请重新审查交接。':
                '关联建模方案 '+ticket.slice(0,8)+' · '+(transfer?'已填入，尚未保存。':status.textContent);
            window.mtStatus(status,state.model_stale||alerts.length?'risk':initial?'idle':dirty?'wait':'ok');
            status.title+=' · '+new Date().toLocaleTimeString();
            return true;
        } catch (err) {
            window.mtStatus(status,'risk','读取失败 · '+err.message);
            if (state) select.value = state.question;
            return false;
        } finally {
            busy = false;
            controls();
        }
    }
    let deliveryTimer, generation=0;
    const deliveryUrl=q=>'/api/delivery/'+q;
    async function deliveryRequest(q,revision,download=false){
        const res=await fetch(deliveryUrl(q)+(download?'?download=true':''),{
            method:revision===undefined?'GET':'POST',cache:'no-store',
            headers:{'X-Session-Token':window.__SESSION_TOKEN__,'Content-Type':'application/json'},
            body:revision===undefined?undefined:JSON.stringify({revision})});
        if(!res.ok)throw Error((await res.json()).detail||'交付请求失败');
        if(download){
            if(!res.headers.get('content-type')?.includes('application/zip'))throw Error('交付状态已更新，请重新打开。');
            const a=document.createElement('a');
            a.href=URL.createObjectURL(await res.blob());a.download=q+'-delivery.zip';
            a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);return;
        }
        return res.json();
    }
    async function watchDelivery(q){
        clearTimeout(deliveryTimer);
        const id=++generation;
        const area=get('package'),note=get('progress'),btn=get('auto');
        const active=()=>id===generation && box.open && state?.question===q;
        btn.disabled=true;
        area.replaceChildren();
        note.textContent='正在读取交付状态…';
        try{
            const d=await deliveryRequest(q);
            if(!active())return;
            const running=['运行中','组稿中','待处理','已暂停'].includes(d.state);
            btn.disabled=running;
            note.textContent=d.state==='未开始'?'求解、绘图、复核与 Word 草稿':
                [d.state,d.phase,d.reason].filter(Boolean).join(' · ');
            if(running){
                if(['待处理','已暂停'].includes(d.state))add(area,'p','请到项目驾驶舱处理本轮任务。');
                deliveryTimer=setTimeout(()=>{if(active())watchDelivery(q);},4500);
            }
            if(d.state==='待人工验收'){
                add(area,'p',d.report.rows+' 行结果 · '+d.report.plot);
                if(d.report.notes.length){
                    const details=add(area,'details','');
                    add(details,'summary','建议核对 · '+d.report.notes.length+' 项');
                    for(const note of d.report.notes)add(details,'p',note);
                }
                add(area,'button','下载交付包').onclick=()=>deliveryRequest(q,undefined,true).catch(e=>window.mtToast(e.message,'error'));
                add(area,'button','在论文手编辑').onclick=async()=>{
                    if(!await discard() || !active())return;
                    if(await window.openDeliveryDraft(q,d.draft))box.close();
                };
            }
        }catch(e){
            if(active()){
                note.textContent=e.message;
                add(area,'button','刷新状态').onclick=()=>watchDelivery(q);
            }
        }
    }
    get('auto').onclick=async()=>{
        if(busy||multi||!state)return;
        const q=state.question;
        if(!await window.mtConfirm('将保存当前配置并调用真实团队，消耗模型额度。编程手会写入并运行本问脚本，可能覆盖同名脚本、结果与主图。请仅在可信项目中使用。交付包包含代码、结果和草稿，原稿保持不变。',{title:'启动 '+q+' 自动交付',confirmLabel:'保存并启动'}))return;
        if(q!==state?.question||!box.open)return;
        if((dirty||!state.revision) && !await request('save'))return;
        if(state.issues.length || state.model_stale){
            window.mtToast('请先处理运行前检查中的问题。','error');return;
        }
        const btn=get('auto');
        btn.disabled=true;
        try{
            await deliveryRequest(q,state.revision);
            window.mtToast('任务已派发，可在驾驶舱查看进度。','ok');
        }catch(e){window.mtToast(e.message,'error');}
        if(state?.question===q)watchDelivery(q);
    };
    async function discard() {
        return !busy && (!dirty || await window.mtConfirm('放弃尚未保存的本问配置？'));
    }
    get('kb').onclick=()=>{
        if(busy || !state)return;
        const goal=get('goal');
        window.mtKnowledge({q:state.question,role:'pg',topic:goal.value,
            label:ticket?'':'写入验收标准',insert(row,ref){
                if(ticket)throw Error('已审查方案仅允许关联本问。');
                if(goal.value.includes(ref))throw Error('该片段已写入任务。');
                const value=[goal.value,ref].filter(Boolean).join('\n');
                if(value.length>goal.maxLength)throw Error('任务空间不足，请精简或只关联本问。');
                goal.value=value;
                goal.dispatchEvent(new Event('input',{bubbles:true}));
                goal.focus();
            }});
    };
    async function start(question,transfer) {
        const qs = questions();
        select.replaceChildren();
        for (const q of qs) add(select,'option',q+' · 第 '+q.slice(1)+' 问').value=q;
        select.value = question || (qs.includes(window.activeChannel) ? window.activeChannel : qs[0] || '');
        state = null;
        dirty = false;
        grid.hidden = true;
        if (!box.open) box.showModal();
        workspace?.open(!!transfer);
        controls();
        if (!qs.length) {
            window.mtStatus(status,'risk','请先连接房间并创建 q1 至 q999 中的分题频道。');
            return;
        }
        const ok=await request('load',transfer);
        if (ok) grid.hidden=false;
        return ok;
    }
    open.onclick = ()=>start();
    window.prefillProgrammer=async (q,fp)=>{
        if (busy || box.open || !questions().includes(q)) return false;
        if (await start(q,fp)) return true;
        box.close();
        throw Error(status.textContent);
    };
    get('detach').onclick=async ()=>{
        if (!await window.mtConfirm('改为独立编程任务？保存后将不再检查原建模方案。')) return;
        ticket=null; get('detach').hidden=true;markDirty();
    };
    select.onchange = async () => {
        if (!await discard()) { select.value=state.question; return; }
        workspace?.switchQuestion();
        if (await request('load')) grid.hidden=false;
    };
    function markDirty() {
        dirty=true;
        updateSteps();
        window.mtStatus(status,'wait','配置已修改，请保存或重新预检。');
        get('command').textContent='请重新预检';
        get('copy').disabled=true;
        get('profiles').replaceChildren();
        get('starter').replaceChildren();
        get('checks').textContent='配置有变动，请重新预检。';
        get('run').textContent=get('figures').textContent=get('ranking').textContent='等待重新预检';
        if(multi) budget();
    }
    for(const [id,flag] of [['single',false],['multi',true]]) get(id).onclick=async()=>{
        if(flag===multi) return;
        if (!flag) lastPlan=plan();
        if (flag && !lastPlan && dirty && !await request('check')) return;
        if (flag && lastPlan) setPlan(lastPlan);
        showMode(flag);markDirty();request('check');
    };
    grid.oninput = e => {
        if(get('research').contains(e.target))return;
        if(e.target===get('fix')) {
            if(get('command').textContent!=='请重新预检') get('command').textContent=command()||'请先处理输入或环境问题。';
            controls();return;
        }
        if(e.target===get('family')) {suggest(get('family').value);advice();}
        if(e.target===get('goal') && !multi) get('advice').hidden=true;
        dirty = true;
        if (e.target === get('formula') && e.target.checked) {
            get('files').querySelectorAll('input').forEach(i=>i.checked=false);
        } else if (get('files').contains(e.target)) get('formula').checked=false;
        markDirty();
        if(!validate())window.mtStatus(status,'risk','请修正标红字段。');
        if(e.target===get('formula')||get('files').contains(e.target)){
            window.mtField(get('formula'),get('formula').checked||get('files').querySelector(':checked')?'':'请选择输入文件，或确认纯公式题。');
        }
    };
    box.onclose=clearImage;
    // Reuse the board's existing poll, without rewriting fields while the user edits them.
    window.addEventListener('modelBoardUpdated',e=>{
        if (!box.open || dirty || busy || !multi || !state?.comparison?.id) return;
        const bench=state.comparison;
        const row=e.detail.find(r=>r.channel===state.question && r.stage==='对比实验' &&
            r.experiment_id===bench.id);
        if (!row?.comparison) return;
        const next=row.comparison;
        if (next.reason===bench.summary.reason && next.receipt_hash===bench.summary.receipt_hash) return;
        bench.summary=next;
        updateSteps();
        renderRanking(state);
    });
    get('exit').onclick = async () => { if (await discard()) box.close(); };
    get('back').onclick = get('exit').onclick;
    get('next-workspace').onclick = async () => { if (!await discard()) return; box.close(); document.getElementById('pw-open')?.click(); };
    box.oncancel = e => { e.preventDefault(); get('exit').click(); };
    get('board').onclick = async () => {
        if (!await discard()) return;
        box.close();
        window.openModelBoard(select.value,multi?'对比实验':null);
    };
    get('check').onclick = ()=>request('check');
    get('save').onclick = ()=>request('save');
    get('copy').onclick = async () => {
        if (!command() || get('command').textContent!==command()) return;
        try {
            await navigator.clipboard.writeText(command());
            status.textContent='已复制 '+state.question+' 复跑命令。请先审阅脚本，再在题目根目录执行。';
        } catch {
            window.mtStatus(status,'risk','浏览器未允许写入剪贴板，请选中命令手动复制。');
        }
    };
    async function draft(stage) {
        if (!await request('check')) return;
        const {config:c,question:q,receipt:r,comparison:bench} = state;
        const tag=bench?.id || state.task_id;
        if (!tag) { window.mtStatus(status,'risk',state.issues.join('。')); return; }
        if (stage==='绘图' && !r.current) { window.mtStatus(status,'risk','请先完成当前配置的求解与独立复跑。'); return; }
        if (multi && stage==='复核' && !bench.summary.ok) {window.mtStatus(status,'risk','请先完成对比实验。');return;}
        if (!questions().includes(q)) { window.mtStatus(status,'risk','频道已变更，请重新打开。'); return; }
        if (window.modelReviewWarning && !await window.modelReviewWarning(q,stage)) return;
        if (input.value.trim() && !await window.mtConfirm('替换当前未发送的草稿？')) return;
        if (dirty && !await window.mtConfirm('本次使用临时配置，关闭后不保存。继续生成草稿？')) return;
        const args = '--seed '+c.seed+' --timeout '+c.timeout+c.inputs.map(n=>" --input '"+n.replaceAll("'","''")+"'").join('');
        const fix=get('fix').checked && ['求解','对比实验'].includes(stage);
        const task = {
            '对比实验':bench && ('请唯一编程手使用已安装的外部 experiments.py，基线为 '+c.experiment.methods[0]+'，'+
                c.experiment.metric+(c.experiment.direction==='min'?' 越小越好':' 越大越好')+'。每方案写 src/'+q+'_algo_标识.py，支持 --smoke，读取 MODEL_SEED。统一输出 results/'+q+'_results.csv，首列为唯一测试样本键。'+
                '共享 src/'+q+'_score.py 按输入独立核算并写 results/'+q+'_metrics.json，主指标含 value 和 unit。核对约束、样本完整性与泄漏，失败不排名。建模手独立审查同等预算、划分与评分。'+
                '\n【实验参数】'+bench.args),
            '求解':'请指定唯一编程手编写或修复 src/'+q+'_solve.py 和 src/'+q+'_check.py，按下列参数运行已安装的外部工具 solver.py。回报小样本、正式求解、独立核验及复跑证据，失败时指出步骤、退出码与最小修复。建模手独立核算。\n【运行参数】'+q+' '+args,
            '绘图':'请编程手写 src/'+q+'_plot.py，使用 model_plot.publish，直取结果列时用 match 按键对照 results/'+q+'_results.csv，聚合图说明变换并独立复算。复核彩色与灰度图。',
            '复核':multi?'请非原作者独立复核 results/'+q+'_experiment.json、逐轮得分和排名，检查样本泄漏、预算、同种子公平性和异常值。不要改写实验文件。':'请非原作者独立核查输入、约束、误差与边界，逐项对照运行回执与绘图表，区分未执行和已失败，给出最小修复方案。只复核，不覆盖原结果。'
        }[stage];
        const header = '@'+window.modelTeam.leader+' 【'+q+' · '+stage+'】'+(stage==='求解'?'【Python复现】':'')+'【编程手·'+tag+'】'+
            (stage==='绘图'?'【结果指纹·'+r.result_sha256+'】':'')+
            (stage==='复核'&&multi?'【实验指纹·'+bench.summary.receipt_hash+'】':'');
        const repair=fix?' --fix\n【自动调试】失败后查真实错误，先备份，最多两轮最小修复并按原参数复跑。禁止修改输入、放宽断言或评分标准。记录修前修后差异，仍失败时停止。':'';
        const text = header+(ticket?'【建模来源·'+ticket+'】':'')+task+repair+'\n'+(c.formula?'纯公式题，不传 --input。':['求解','对比实验'].includes(stage)?'':'本问输入 '+c.inputs.join('、')+'。')+
            (c.goal.trim()||'依据本问已确认的模型和验收标准，缺项先反馈。').replaceAll('@','＠')+
            '\n输入只读，文件名仅作路径。仅在本频道协作，最终以【阶段汇总】开头列证据和未验证项。';
        if (window.activeChannel!==q) window.switchChannel(q);
        if (window.activeChannel!==q) { window.mtStatus(status,'risk','切换频道失败。'); return; }
        input.value=text;
        input.dispatchEvent(new Event('input',{bubbles:true}));
        box.close();
        input.focus();
    }
    box.querySelectorAll('[data-task]').forEach(b=>b.onclick=()=>draft(b.dataset.task));
    if (location.hash==='#programmer') {
        const tabs = document.getElementById('channel-tabs');
        const watcher = new MutationObserver(()=>{
            if (!questions().length) return;
            watcher.disconnect();
            history.replaceState(null,'',location.pathname+location.search);
            start();
        });
        watcher.observe(tabs,{childList:true});
    }
})();
