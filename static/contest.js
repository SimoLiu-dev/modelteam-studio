(() => {
    'use strict';
    const add=(parent,tag,text='',cls='')=>{
        const el=document.createElement(tag);
        el.className=cls;
        el.textContent=text;
        parent.append(el);
        return el;
    };
    function button(parent,title,click,cls=''){
        const el=add(parent,'button',title,cls);
        el.type='button';
        el.onclick=click;
        return el;
    }
    function input(parent,type,value){
        const el=add(parent,'input');
        el.type=type;
        if(type==='checkbox') el.checked=value;
        else el.value=value;
        return el;
    }
    function check(parent,label,value){
        const line=add(parent,'label','','race-check');
        const el=input(line,'checkbox',value);
        line.append(label);
        return el;
    }
    const channelName=ch=>ch==='general'?'总控台':'第 '+ch.slice(1)+' 问';
    const localDate=ms=>{
        const date=new Date(ms);
        return new Date(ms-date.getTimezoneOffset()*60000).toISOString().slice(0,16);
    };
    const modal=add(document.body,'dialog');
    modal.id='race-room';
    modal.setAttribute('aria-label','全流程竞赛模式');
    const header=add(modal,'div','','race-head');
    add(header,'strong','竞赛模式');
    const refresh=button(header,'刷新',()=>load());
    button(header,'返回驾驶舱',()=>modal.close());
    const notice=add(modal,'div','','race-notice');
    notice.setAttribute('role','status');
    const content=add(modal,'div','','race-content');
    const cockpit=document.getElementById('co-room');
    const entry=button(cockpit.querySelector('header'),'竞赛模式',()=>window.openContest(),'race-entry');
    document.getElementById('co-refresh').before(entry);
    let current=null, pending=false, editing=false, offset=0;

    let batch={},working=false;
    async function seriesRequest(action,plan){
        if(working)return;
        working=true;
        try{
            const headers={'X-Session-Token':window.__SESSION_TOKEN__,'Content-Type':'application/json'};
            const file=action==='download'||action==='edit';
            const path='/api/series'+(file?'/package?revision='+batch.revision+'&draft='+(action==='edit'):'');
            const options=file||!action?{}:{method:'POST',body:JSON.stringify({action,plan,revision:batch.revision})};
            const response=await fetch(path,{headers,cache:'no-store',...options});
            if(!response.ok)throw Error((await response.json()).detail||'请刷新后重试。');
            if(action==='download'){
                const link=document.createElement('a');
                link.href=URL.createObjectURL(await response.blob());
                link.download='modelteam-contest.zip';link.click();
                setTimeout(()=>URL.revokeObjectURL(link.href),30000);return;
            }
            const result=await response.json();
            if(action==='edit'){
                if(await window.openDeliveryDraft(result.questions.join(' '),result.draft)){
                    modal.close();cockpit.close();
                }
                return;
            }
            batch=result;
            if(batch.state)showSeries();
            else setup(current);
        }catch(e){notice.textContent=e.message;}
        finally{working=false;}
    }
    function showSeries(){
        editing=false;
        refresh.hidden=false;
        notice.textContent='';
        content.replaceChildren();
        const hero=add(content,'div','','race-hero');
        const heading=add(hero,'div');
        add(heading,'h2',batch.name);
        add(heading,'p','整题自动交付 · '+batch.state+' · '+localDate(batch.deadline*1000).replace('T',' ')+' 截止');
        const progress=add(hero,'div','','race-progress');
        const count=batch.rows.filter(r=>r.state==='已核验').length;
        add(progress,'b','已核验 '+count+' / '+batch.rows.length+' 问');
        const meter=add(progress,'progress');
        meter.max=batch.rows.length;meter.value=count;
        if(batch.reason)add(content,'p',batch.reason,'race-hint');
        const table=add(content,'div','','race-route');
        for(const row of batch.rows){
            const line=add(table,'div','','race-line');
            const label=add(line,'div','','race-label');
            add(label,'b',channelName(row.channel)+'　'+row.title);
            add(label,'p',row.depends.length?'读取 '+row.depends.map(channelName).join('、')+' 的结果表':'独立求解');
            const tone=row.state==='已核验'?'ok':['等待前问','排队中'].includes(row.state)?'idle':
                ['待核查','已终止','待处理'].includes(row.state)?'risk':'info';
            const flow=add(line,'div','','race-batch-flow');
            add(flow,'span',row.state,'mt-chip mt-chip-'+tone);
            if(row.detail)add(flow,'p',row.detail);
        }
        const actions=add(content,'div','','race-actions');
        if(batch.state==='待人工验收'){
            button(actions,'下载整题交付包',()=>seriesRequest('download'),'primary');
            button(actions,'在论文手编辑整稿',()=>seriesRequest('edit'));
            for(const note of batch.issues||[])add(content,'p',note);
        }
        if(['已停止','待人工验收'].includes(batch.state)){
            button(actions,'新建计划',()=>setup(current));
        }else{
            if(batch.state==='推进中')button(actions,'暂停后续派发',()=>seriesRequest('pause'));
            else button(actions,'继续推进',async()=>{
                if(await window.mtConfirm('继续后可能重派失败的小问，消耗模型额度并覆盖本问产物。'))seriesRequest('resume');
            });
            button(actions,'停止后续派发',async()=>{
                if(await window.mtConfirm('停止后续派发？当前任务可在驾驶舱单独终止。'))seriesRequest('stop');
            });
            add(content,'p','由同一支团队按依赖顺序执行。查看回报或处理掉线，请返回驾驶舱。');
        }
    }
    function setup(data){
        editing=true;
        refresh.hidden=true;
        content.replaceChildren();
        const plan=data.plan;
        const form=add(content,'form','','race-setup');
        add(form,'h2',plan?'调整竞赛计划':'建立竞赛计划');
        const fields=add(form,'div','','race-fields');
        const name=input(add(fields,'label','比赛名称'),'text',plan?.name||'');
        name.maxLength=80;
        name.placeholder='例如　城市交通流量预测';
        name.required=true;
        name.name='title';
        const end=input(add(fields,'label','截止时间 · 本地时间'),'datetime-local',
            localDate(plan?plan.deadline*1000:Date.now()+72*3600000));
        end.required=true;
        end.name='deadline';
        const budgets=add(form,'div','','race-fields race-budgets');
        function reserve(label,key){
            const field=input(add(budgets,'label',label),'number',plan?.[key]??1);
            field.name=key;
            field.required=true;
            field.min=1;
            field.max=10080;
            field.oninput=()=>field.dataset.custom='1';
            return field;
        }
        const paper=reserve('论文预留 · 分钟','paper_min');
        const final=reserve('终检预留 · 分钟','final_min');
        const preview=add(form,'p');
        function targets(reset=false){
            const deadline=new Date(end.value).getTime();
            if(!Number.isFinite(deadline)) {preview.textContent='';return;}
            const minutes=(deadline-Date.now())/60000;
            if(reset && !plan){
                if(!paper.dataset.custom) paper.value=Math.max(1,Math.min(480,Math.round(minutes*.15)));
                if(!final.dataset.custom) final.value=Math.max(1,Math.min(120,Math.round(minutes*.05)));
            }
            const target=deadline-(Number(paper.value)+Number(final.value))*60000;
            preview.textContent=target<=Date.now()?'预留时间已超过剩余时间，请核对计划。':
                '建议在 '+localDate(target).replace('T',' ')+' 前完成所有分题复核。';
        }
        end.oninput=()=>targets(true);
        budgets.oninput=()=>targets();
        targets(true);
        add(form,'h3','分题与依赖');
        add(form,'p',data.started?'已有任务，题目依赖已固定。':'选择题目对应的频道。需要更多分题时，在聊天室新增 q4、q5 等频道。');
        const rows=[];
        const channels=Array.from(new Set([...data.channels,...(plan?.questions||[]).map(q=>q.channel)]));
        for (const ch of channels){
            const q=plan?.questions.find(item=>item.channel===ch);
            const group=add(form,'fieldset');
            const row=add(group,'div','','race-question');
            const chosen=check(row,channelName(ch),!plan||!!q);
            chosen.name=ch;
            const title=input(row,'text',q?.title||'');
            title.placeholder='本问目标（选填）';
            title.maxLength=300;
            title.setAttribute('aria-label',channelName(ch)+'目标');
            const plot=check(row,'需要绘图',q?.plot??true);
            const difficulty=add(row,'select');
            difficulty.setAttribute('aria-label',channelName(ch)+'难度');
            for(const [index,label] of ['较易','常规','较难'].entries()){
                add(difficulty,'option',label).value=index+1;
            }
            difficulty.value=plan?.difficulty[ch]??2;
            chosen.disabled=!!data.started;
            const deps=add(group,'div','','race-deps');
            const options=[];
            if(channels.length>1){
                add(deps,'span','前置题目');
                for (const other of channels.filter(x=>x!==ch)){
                    options.push([other,check(deps,channelName(other),q?.depends.includes(other)||false)]);
                }
            }
            rows.push({ch,chosen,title,plot,difficulty,options});
        }
        function sync(){
            const enabled=new Set(rows.filter(r=>r.chosen.checked).map(r=>r.ch));
            for(const row of rows){
                row.difficulty.disabled=!row.chosen.checked;
                row.title.disabled=row.plot.disabled=!!data.started||!row.chosen.checked;
                for(const [other,box] of row.options){
                    const excluded=!row.chosen.checked||!enabled.has(other);
                    box.disabled=!!data.started||excluded;
                    if(excluded) box.checked=false;
                }
            }
        }
        for(const row of rows) row.chosen.onchange=sync;
        sync();
        const python=check(form,data.can_code?'分题求解使用 Python 复现流程':'Python 复现需 Codex 或 Claude 担任编程手',data.can_code && (plan?.python??true));
        python.disabled=!data.can_code;
        const auto=check(form,'人工验收后，自动派发刚解锁的阶段',plan?.auto??false);
        add(form,'p','独立分题可并行。各阶段分别使用驾驶舱的唤醒预算，截止后停止新派工。');
        const tools=add(form,'div','','race-actions');
        const save=add(tools,'button',plan?'保存设置':'创建计划','primary');
        save.disabled=!channels.length;
        if(plan) button(tools,'取消',()=>draw(data));
        if(!plan){
            const start=button(tools,'整题自动交付',async()=>{
                if(!form.reportValidity())return;
                const questions=rows.filter(r=>r.chosen.checked).map(r=>({
                    channel:r.ch,title:r.title.value,plot:r.plot.checked,
                    depends:r.options.filter(([,el])=>el.checked).map(([other])=>other)
                }));
                const config={name:name.value,deadline:Math.floor(new Date(end.value).getTime()/1000),
                              questions,auto:false,python:python.checked};
                if(await window.mtConfirm('将按依赖顺序连续调用团队，执行代码并覆盖同名分题产物。前问结果会复制到 inputs 供后问使用。整稿独立保存，需人工验收。请确认项目可信且已备份。',{title:'启动 '+questions.length+' 问自动交付',confirmLabel:'启动整题'}))
                    seriesRequest('start',config);
            });
            start.id='race-series';
            add(form,'p','整题自动交付使用编程手已保存的单方案配置。请选择 2–20 问，启用 Python 和每问主图。按依赖逐问执行，自动合稿，无需逐阶段确认。');
            if(batch.state)button(tools,'返回交付进度',showSeries);
        }
        form.onsubmit=event=>{
            event.preventDefault();
            const questions=rows.filter(r=>r.chosen.checked).map(r=>({
                channel:r.ch, title:r.title.value, plot:r.plot.checked,
                depends:r.options.filter(([,el])=>el.checked).map(([other])=>other)
            }));
            load({action:'save',plan:{name:name.value,deadline:Math.floor(new Date(end.value).getTime()/1000),
                paper_min:Number(paper.value),final_min:Number(final.value),
                difficulty:Object.fromEntries(rows.filter(r=>r.chosen.checked).map(r=>[r.ch,Number(r.difficulty.value)])),
                python:python.checked,auto:auto.checked,questions}});
        };
    }

    function tick(){
        if (!modal.open || editing || !current?.plan) return;
        const remaining=Math.ceil(current.plan.deadline-Date.now()/1000-offset);
        const el=content.querySelector('.race-clock');
        if(!el) return;
        const seconds=Math.max(0,remaining);
        el.textContent=remaining<=0?'已截止':[Math.floor(seconds/3600),Math.floor(seconds/60)%60,seconds%60]
            .map(v=>String(v).padStart(2,'0')).join(':');
        el.classList.toggle('urgent',remaining<3600);
        if(remaining<=0) for (const b of content.querySelectorAll('[data-launch]')) b.disabled=true;
    }
    function showStage(parent,node){
        const cell=add(parent,'div','','race-stage');
        cell.dataset.key=node.key;
        const risk=['待返工','需重做','需核查','文件变动','待处理','已终止'].includes(node.status);
        const kind=risk?'risk':node.status==='已通过'?'ok':node.status==='进行中'?'info':node.status==='未开始'?'idle':
            (node.ready||node.status==='待复核')?'wait':'idle';
        const icon={ok:'✓',risk:'!',wait:'◷',info:'●',idle:'○'}[kind];
        const chipClass='race-state mt-chip mt-chip-'+kind;
        add(cell,'strong',node.stage);
        if(node.uid){
            const view=button(cell,icon+' '+node.status,()=>{
                if(['进行中','已暂停','待处理'].includes(node.status)){
                    modal.close();
                    document.getElementById('co-refresh').click();
                    document.getElementById('co-tasks').scrollIntoView({block:'start'});
                }else window.openModelBoard(node.channel,node.stage);
            },chipClass);
            view.title='查看'+channelName(node.channel)+'的'+node.stage;
        }else if(!node.ready) add(cell,'span',icon+' '+node.status,chipClass);
        if(node.ready){
            const start=button(cell,node.uid?'重新执行':'开始',async ()=>{
                if(await window.mtConfirm('启动'+channelName(node.channel)+'「'+node.stage+'」并按当前预算唤醒团队？'))
                    load({action:'launch',key:node.key,uid:node.uid});
            },'race-launch');
            start.dataset.launch=node.key;
        }
        if(node.reason) cell.title=node.reason;
    }

    const when=seconds=>localDate(seconds*1000).slice(5).replace('T',' ');
    function duration(minutes){
        const h=Math.floor(minutes/60),m=minutes%60;
        return (h?h+' 小时':'')+(m?' '+m+' 分':'');
    }
    function schedulePanel(data){
        const {schedule:s,nodes,plan}=data;
        if(!s || !s.serial_min) return;
        const panel=add(content,'div','','race-schedule');
        const row=add(panel,'div','','race-projection');
        add(row,'strong','赛程'+s.risk,'mt-chip mt-chip-'+(s.risk==='正常'?'ok':s.risk==='偏紧'?'wait':'risk'));
        add(row,'span','并行约 '+duration(s.parallel_min));
        if(s.serial_min!==s.parallel_min) add(row,'span','串行约 '+duration(s.serial_min));
        add(row,'span',s.samples?'按最近 '+s.samples+' 个阶段校准':'按初始耗时估算','race-basis');
        const dates=add(panel,'div','','race-projection');
        for(const [stage,label,at,budget] of [['论文','论文',s.paper_at,plan.paper_min],['交付检查','终检',s.final_at,plan.final_min]]){
            const item=nodes.find(n=>n.stage===stage);
            const done=item.status==='已通过';
            const started=['进行中','待处理','已暂停','待复核'].includes(item.status);
            const late=!started && !done && at<data.now;
            add(dates,'span',label+(done?'已验收':started?'已启动':'计划 '+when(at)+' 开始')+
                (done?'':' · 预留 '+duration(budget)),late?'urgent':'');
        }
        const first=nodes.find(n=>n.key===s.priority[0]);
        if(first){
            const action=first.ready?'优先启动':first.status==='待复核'?'优先验收':first.status==='进行中'?'重点跟踪':'优先处理';
            const limit=s.stages[first.key].latest_start;
            const timing=first.ready?(limit<data.now?'，已过建议启动时间':'，建议 '+when(limit)+' 前开始'):'';
            add(panel,'p',action+'　'+channelName(first.channel)+' · '+first.stage+timing,'race-focus');
        }
        const details=add(panel,'details');
        add(details,'summary','查看关键路径与估算依据');
        const chain=[...new Set(s.path.map(key=>channelName(key.split('/')[0])))];
        if(chain.length) add(details,'p','影响论文开工的最长路径　'+chain.join(' → '));
        add(details,'p','按难度和本场实际耗时估算，耗时系数 '+s.pace.toFixed(2)+'。各分题阶段含 5 分钟人工验收。论文和终检使用预留值，排队、暂停与返工可能延长用时。');
        for(const key of s.priority){
            const item=s.stages[key];
            const [ch,stage]=key.split('/');
            add(details,'p',channelName(ch)+' · '+stage+'　预计还需 '+duration(item.minutes));
        }
    }

    function draw(data){
        if(!data.plan) return seriesRequest();
        editing=false;
        refresh.hidden=false;
        notice.textContent='';
        content.replaceChildren();
        const {plan,nodes}=data;
        const hero=add(content,'div','','race-hero');
        const overview=add(hero,'div');
        add(overview,'h2',plan.name);
        const lineStatus=add(overview,'p');
        const tone={'已完成':'ok','已暂停':'wait','已截止':'risk','进行中':'info'}[data.status]||'idle';
        add(lineStatus,'span',data.status,'mt-chip mt-chip-'+tone);
        lineStatus.append('　'+(plan.auto?'验收后自动推进':'手动推进')+'　·　已唤醒 '+data.used+' 次');
        const countdown=add(hero,'div');
        add(countdown,'strong','','race-clock');
        add(countdown,'p',localDate(plan.deadline*1000).replace('T',' ')+' 截止');
        const progress=add(hero,'div','','race-progress');
        const pct=Math.round(data.passed/nodes.length*100);
        add(progress,'b','已验收 '+data.passed+' / '+nodes.length+' 个阶段');
        add(progress,'b',pct+'%');
        const meter=add(progress,'progress');
        meter.max=nodes.length;
        meter.value=data.passed;
        meter.setAttribute('aria-label','全项目验收进度');
        tick();
        const tools=add(content,'div','','race-actions');
        button(tools,'调整计划',()=>{
            if(pending && !pending.poll) return;
            if(pending) pending.controller.abort();
            pending=false;
            setup(data);
        });
        if(data.status!=='已完成'){
            button(tools,plan.paused?'恢复推进':'暂停推进',()=>load({action:plan.paused?'resume':'pause'}));
        }
        button(tools,'导出进度',async()=>{
            const report=await load(null,true);
            if(!report?.plan) return;
            if(report.plan.id!==plan.id){
                notice.textContent='竞赛计划已切换，请确认后重新导出。';
                return;
            }
            const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
            const link=document.createElement('a');
            link.href=url;
            link.download='竞赛进度.json';
            link.click();
            setTimeout(()=>URL.revokeObjectURL(url),1000);
        });
        button(tools,'退出竞赛',async()=>{
            if(await window.mtConfirm('将移除当前竞赛计划，但保留任务和复核记录。此操作不可撤销。',{title:'退出竞赛',confirmLabel:'退出竞赛'}))load({action:'close'});
        },'race-exit');
        schedulePanel(data);
        const info=add(content,'p','','race-hint');
        if(data.status==='已完成') info.textContent='全部阶段已通过人工验收，请核对交付清单。';
        else if(plan.paused || data.status==='已截止') info.textContent='已停止派发新阶段，当前任务按原预算执行。';
        else {
            const ready=nodes.filter(n=>n.ready).sort((a,b)=>data.schedule.priority.indexOf(a.key)-data.schedule.priority.indexOf(b.key))
                .map(n=>channelName(n.channel)+' · '+n.stage);
            const review=nodes.filter(n=>n.status==='待复核').length;
            info.textContent=(ready.length?'可启动　'+ready.join('、'):'')+
                (review?'　待验收 '+review+' 项':'') || '在驾驶舱查看正在执行的任务。';
        }
        const missing=Array.from(new Set(nodes.map(node=>node.reason).filter(reason=>reason.startsWith('请恢复频道'))));
        if(missing.length) info.textContent=missing.join('、');
        const table=add(content,'div','','race-route');
        function line(title,description,steps){
            const row=add(table,'div','','race-line');
            const label=add(row,'div','','race-label');
            add(label,'b',title);
            if(description) add(label,'p',description);
            const flow=add(row,'div','','race-flow');
            for(const node of steps) showStage(flow,node);
        }
        line('赛题分析','总控台',nodes.slice(0,1));
        for(const q of plan.questions){
            const steps=nodes.filter(n=>n.channel===q.channel);
            const depends=q.depends.length?'前置　'+q.depends.map(channelName).join('、'):'可独立推进';
            const difficulty=['','较易','常规','较难'][plan.difficulty[q.channel]];
            line(channelName(q.channel)+(q.title?'　'+q.title:''),difficulty+' · '+depends,steps);
        }
        line('整篇论文与交付','所有分题复核通过后汇总',nodes.slice(-2));
        const evidence=add(content,'details','','race-evidence');
        add(evidence,'summary','已验收证据 · '+data.evidence.length+' 个文件');
        for(const path of data.evidence) add(evidence,'div',path);
    }

    async function load(body,verify=false){
        if(pending){
            if(!pending.poll) return;
            pending.controller.abort();
        }
        const request={controller:new AbortController(),poll:!body&&!verify};
        pending=request;
        const headers={'X-Session-Token':window.__SESSION_TOKEN__,'Content-Type':'application/json'};
        try{
            const options=body?{method:'POST',body:JSON.stringify({...body,revision:current?.plan?.revision??null})}:{};
            const response=await fetch('/api/contest'+(verify?'?verify=true':''),{
                headers,cache:'no-store',signal:request.controller.signal,...options});
            const data=await response.json();
            if(request!==pending) return;
            if(!response.ok) throw Error(data.detail||'操作失败');
            current=data;
            offset=data.now-Date.now()/1000;
            notice.textContent='';
            draw(data);
            return data;
        }catch(error){if(request===pending) notice.textContent=error.message;}
        finally{if(request===pending) pending=false;}
    }
    window.openContest=()=>{
        if(!cockpit.open) document.getElementById('co-open').click();
        if(!modal.open) modal.showModal();
        load();
    };
    modal.onclose=()=>document.getElementById('co-refresh').click();
    document.getElementById('mm-board').addEventListener('close',()=>{
        if(modal.open&&!editing) load();
    });
    setInterval(tick,1000);
    setInterval(()=>{
        if(modal.open && !editing && !document.hidden && !document.getElementById('mm-board').open &&
            !pending && !modal.querySelector('.race-content button:focus,details[open]')) load();
    },6000);
})();
