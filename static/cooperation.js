(() => {
    'use strict';
    const open=document.createElement('button');
    open.id='co-open';
    open.textContent='项目驾驶舱';
    document.querySelector('#model-panel>strong').after(open);
    const box=document.createElement('dialog');
    box.id='co-room';
    box.setAttribute('aria-labelledby','co-title');
    box.innerHTML=`
        <header><h2 id="co-title">项目驾驶舱</h2><span id="co-sync" role="status"></span>
            <button id="co-refresh">刷新</button><button id="co-close">返回聊天室</button></header>
        <div class="co-body">
          <div class="co-overview">
            <section id="co-progress"><span>阶段验收</span><strong id="co-total"></strong>
              <progress id="co-bar" aria-label="已记录阶段的验收进度"></progress></section>
            <div id="co-metrics"></div>
          </div>
          <section id="co-recovery" aria-label="竞赛续跑" hidden></section>
          <section id="co-next" aria-label="下一步"></section>
          <div class="co-grid">
            <main><h3>分题进度</h3><div id="co-matrix"></div>
              <h3>协作任务</h3><div id="co-tasks"></div></main>
            <aside><h3>团队席位</h3><div id="co-team"></div>
              <details id="co-budget"><summary>新任务预算</summary>
                <form><label>最多唤醒次数<input name="turns" type="number" required min="3" max="60"></label>
                  <label>时限（分钟）<input name="minutes" type="number" required min="1" max="360"></label>
                  <label>每步自动重试<input name="retries" type="number" required min="0" max="2"></label>
                  <label>每轮自动返工上限<input name="reworks" type="number" value="0" required min="0" max="2"></label>
                  <p>填 0 关闭。返工和复查都计入唤醒次数。</p>
                  <button>保存设置</button></form>
              <p>一次唤醒指一个席位领取一次任务。模型内部调用与计费以服务商为准。</p></details>
              <details id="co-project-budget"><summary id="co-quota-label">项目额度</summary>
                <form id="co-quota-form">
                  <p>协作、聊天唤醒、建模深审和编辑器 GPT 共享上限。按领取计数，失败不退回。留空不限，填 0 暂停新领取。</p>
                  <div id="co-quota-inputs"></div>
                  <button>保存项目额度</button>
                  <button type="button" id="co-quota-reset">开始新周期</button>
                </form>
              </details>
              <p>从任务阶段生成草稿并发给总控，即可跟踪协作。任务正文、回报和汇总在本机独立存档，清空聊天不会删除。</p>
            </aside>
          </div>
        </div>`;
    document.body.append(box);
    const $=id=>document.getElementById('co-'+id);
    const form=box.querySelector('form');
    const labels={leader:'总控',modeler:'建模手',programmer:'编程手',reviewer:'复核手'};
    const stages=['审题','建模','求解','对比实验','绘图','复核','论文','交付检查'];
    const add=(parent,tag,text,cls='')=>{
        const el=document.createElement(tag);
        el.textContent=text;
        el.className=cls;
        parent.append(el);
        return el;
    };
    const tone=status=>['已通过','已回报'].includes(status)?'ok':
        ['待处理','失败','待返工','文件变动','已暂停'].includes(status)?'risk':
        ['待复核','执行中','运行中','进行中'].includes(status)?'live':'';
    const chipIcon={ok:'✓',risk:'!',wait:'◷',info:'●',idle:'○'};
    const chipTone=(status,oldTone='')=>{
        if(status==='待复核'||(status||'').startsWith('等待'))return 'wait';
        if(['进行中','执行中','运行中','工作中'].includes(status))return 'info';
        if(oldTone==='ok'||status==='已通过'||status==='已回报')return 'ok';
        if(oldTone==='risk')return 'risk';
        return 'idle';
    };
    const chip=(parent,status,oldTone='')=>{
        const kind=chipTone(status,oldTone);
        return add(parent,'span',chipIcon[kind]+' '+status,'mt-chip mt-chip-'+kind);
    };
    const name=ch=>window.modelChannels?.[ch]||ch;
    function review(ch,stage){
        box.close();
        window.openModelBoard(ch,stage);
    }
    function matrix(data){
        const el=$('matrix');
        const offset=el.scrollLeft;
        el.replaceChildren();
        const channels=[...new Set([...(window.channelList||[]),...data.stages.map(r=>r.channel)])];
        const table=add(el,'table','');
        const head=table.createTHead().insertRow();
        for(const title of ['频道',...stages])add(head,'th',title);
        const body=table.createTBody();
        for(const ch of channels){
            const tr=body.insertRow();
            const link=add(tr.insertCell(),'button',name(ch),'co-link');
            link.onclick=()=>{box.close();window.switchChannel(ch)};
            for(const stage of stages){
                const r=data.stages.find(x=>x.channel===ch&&x.stage===stage);
                const cell=tr.insertCell();
                if (!r) {cell.textContent='—';continue;}
                const kind=chipTone(r.status,tone(r.status));
                const b=add(cell,'button',chipIcon[kind]+' '+r.status,'mt-chip mt-chip-'+kind);
                b.title='查看'+name(ch)+'的'+stage+'记录';
                b.onclick=()=>review(ch,stage);
            }
        }
        el.scrollLeft=offset;
    }
    function overview(data,active,offline,cards){
        const rows=data.stages;
        const passed=rows.filter(r=>r.status==='已通过').length;
        $('total').textContent=rows.length?passed+' / '+rows.length+' 已通过':'尚无阶段记录';
        $('bar').max=rows.length||1;
        $('bar').value=passed;
        $('bar').title='只统计有记录的分题阶段，每个阶段取最新一轮';
        const panel=$('next');
        const expanded=panel.querySelector('details')?.open;
        panel.replaceChildren();
        const actions=[];
        const locate=t=>()=>{
            const card=cards.get(t.uid);
            card?.focus({preventScroll:true});
            card?.scrollIntoView?.({block:'center'});
        };
        const label=t=>name(t.channel)+' · '+t.stage;
        for(const t of active){
            const absent=offline(t);
            const failed=t.steps.find(s=>s.status==='失败');
            let reason='';
            if(t.state==='已暂停')reason='已暂停，确认分工后可继续';
            else if(t.reason)reason=t.reason;
            else if(failed)reason=failed.agent+' · '+(failed.reason||'执行失败，请检查后重派');
            else if(absent.length)reason=absent.join('、')+' 离线，请检查终端，时限仍在计时';
            else if(t.state==='待处理')reason='等待处理，请核对任务记录';
            if(reason)actions.push({title:label(t),reason,button:'定位任务',run:locate(t),kind:'risk'});
        }
        for(const status of ['文件变动','待返工','待复核']){
            for(const r of rows.filter(row=>row.status===status)){
                const reason={'文件变动':'验收依据有变化，请重新核对文件','待返工':'请查看返工意见，确认修改范围','待复核':'汇总已就绪，请核对证据并验收'}[status];
                actions.push({title:label(r),reason,button:status==='待复核'?'去复核':'查看记录',
                    run:()=>review(r.channel,r.stage),kind:status==='待复核'?'wait':'risk'});
            }
        }
        if(!actions.length){
            const t=active[0],pending=rows.find(r=>r.status==='进行中');
            if(t)actions.push({title:label(t),reason:t.phase+'中 · 已唤醒 '+t.used+' / '+t.limits.turns+' 次',button:'查看任务',run:locate(t)});
            else if(pending)actions.push({title:label(pending),reason:'进行中，等待阶段汇总',button:'查看进度',run:()=>review(pending.channel,pending.stage)});
            else if(rows.some(r=>r.contest))actions.push({title:'查看竞赛计划',reason:'按赛程核对已解锁的阶段和剩余时间。',button:'竞赛模式',run:()=>window.openContest()});
            else if(rows.some(r=>r.next_stage)){
                for(const r of rows.filter(r=>r.next_stage))actions.push({title:label(r)+'已验收',reason:'可交接至「'+r.next_stage+'」，请在复核页确认。',button:'查看交接',run:()=>review(r.channel,r.stage)});
            }
            else if(rows.length)actions.push({title:'已记录阶段均已通过',reason:'对照题目核对尚未安排的阶段和交付材料。',button:'查看验收记录',run:()=>review(rows[0].channel,rows[0].stage)});
            else actions.push({title:'从审题开始',reason:'导入题面，明确每一问的目标和数据。',button:'打开建模手',run:()=>{box.close();document.getElementById('md-open').click();}});
        }
        const draw=(parent,item)=>{
            const row=add(parent,'div','','co-priority');
            const text=add(row,'div','');
            add(text,'small',item.kind==='risk'?'当前瓶颈':item.kind==='wait'?'待验收':'下一步',item.kind||'');
            add(text,'b',item.title);
            add(text,'p',item.reason);
            add(row,'button',item.button).onclick=item.run;
        };
        draw(panel,actions[0]);
        if(actions.length>1){
            const more=add(panel,'details','');
            add(more,'summary','还有 '+(actions.length-1)+' 项待处理');
            more.open=!!expanded;
            for(const item of actions.slice(1))draw(more,item);
        }
        return actions.filter(a=>a.kind==='risk').length;
    }
    let impact=null;
    const questionNames=items=>items.map(q=>({review:'深度审题',judgeTask:'独立评审'}[q]||'第 '+q.slice(1)+' 问')).join('、');
    function renderImpact(section,plan){
        const panel=add(section,'div','','co-impact');
        panel.setAttribute('role','region');
        panel.setAttribute('aria-label','变更影响');
        const head=add(panel,'div','','co-recovery-head');
        add(head,'b',plan.rerun.length?'重跑 '+plan.rerun.length+' 问 · 预计 '+plan.turns+' 个模型回合':'未发现需要重跑的变更');
        const close=add(head,'button','收起预览','co-link');
        close.onclick=()=>{impact=null;panel.remove();section.querySelector('.co-preview').focus();};
        if(!plan.rerun.length){
            add(panel,'p','本次只做了本地核对，没有唤醒智能体。');
            return;
        }
        const list=add(panel,'ul','');
        for(const q of plan.rerun)add(list,'li',questionNames([q])+' · '+plan.reasons[q]);
        if(plan.retained.length)add(panel,'p','保留已核验成果 · '+questionNames(plan.retained));
        if(plan.pending.length)add(panel,'p','继续未完成任务 · '+questionNames(plan.pending));
        const stages=[plan.review?'重新深度审题':'',plan.judge?'重新独立评审':'','合稿打包'].filter(Boolean);
        add(panel,'p',stages.join(' · ')+'。估算不含重试及额外返工。');
        const stopped=plan.interrupted.length?'将终止重启前已中断的回合（'+questionNames(plan.interrupted)+'）。':'';
        if(stopped)add(panel,'p',stopped,'co-recovery-warning');
        let deadline;
        if(plan.deadline*1000<=Date.now()){
            const label=add(panel,'label','原计划已截止，请设置新的截止时间');
            deadline=add(label,'input','');
            deadline.type='datetime-local';
            deadline.required=true;
            deadline.oninput=()=>deadline.setCustomValidity('');
            deadline.onchange=()=>panel.scrollIntoView({block:'nearest'});
        }
        const start=add(panel,'button','按变更重跑','co-recovery-primary');
        start.onclick=async()=>{
            const body={action:'rerun',revision:plan.revision,token:plan.token};
            if(deadline){
                body.deadline=Math.floor(new Date(deadline.value).getTime()/1000);
                if(body.deadline<=Date.now()/1000)deadline.setCustomValidity('请设置将来的截止时间');
                if(!deadline.reportValidity())return;
            }
            const message='重新执行'+questionNames(plan.rerun)+'，'+(plan.pending.length?'继续未完成任务，':'')+
                '预计 '+plan.turns+' 个模型回合。'+stopped+'将唤醒智能体、执行代码并覆盖相关同名产物，请确认项目可信且已备份。';
            if(await window.mtConfirm(message,{title:'按变更范围重跑',confirmLabel:'确认重跑'})){
                start.disabled=true;
                await refresh(body,'/api/series');
                start.disabled=false;
            }
        };
    }
    function recovery(data){
        const section=$('recovery');
        if(!data?.canPreview||impact?.revision!==data.revision)impact=null;
        section.hidden=!data;
        if(!data){section.replaceChildren();return;}
        const expanded=section.querySelector('details')?.open;
        section.replaceChildren();
        const heading=add(section,'div','','co-recovery-head');
        const title=add(heading,'div','');
        add(title,'h3','竞赛续跑');
        chip(title,data.state,data.state==='待人工验收'?'ok':'');
        add(heading,'p',data.name);
        if(data.rerun){
            const reused=data.rerun.retained.length?' · 复用'+questionNames(data.rerun.retained):'';
            const extra=data.rerun.judgeRerun?.length?' · 评委追加'+questionNames(data.rerun.judgeRerun):'';
            add(section,'p','本轮重跑'+questionNames(data.rerun.rerun)+reused+extra,'co-recovery-reason');
        }
        if(data.reason&&['已暂停','需处理'].includes(data.state))add(section,'p',data.reason,'co-recovery-reason');

        const estimate=data.partial?'已知步骤约 '+data.turns+' 回合':'预计 '+data.turns+' 个模型回合';
        const grid=add(section,'dl','','co-recovery-grid');
        const tile=(label,value)=>{
            const group=add(grid,'div','');
            add(group,'dt',label);
            add(group,'dd',value);
        };
        tile('恢复位置',data.positions.join('、')||'等待前置小问');
        const kept=data.retained.slice(0,3).map(item=>item.title).join('、');
        tile('已保留成果',data.retained.length>3?kept+' 等 '+data.retained.length+' 项':kept||'暂无');
        tile('剩余步骤',data.steps.length?data.steps.length+' 项':'已完成自动流程');
        tile('预计模型回合',data.partial?'已知约 '+data.turns+' 回合，拆题后更新':data.turns+' 回合');

        for(const warning of data.warnings)add(section,'p',warning,'co-recovery-warning');
        const footer=add(section,'div','','co-recovery-footer');
        if(data.steps.length)add(footer,'small','按席位唤醒估算。重试、额外返工及服务商内部调用另计。');
        const action=add(footer,'button',data.canResume?'继续推进':data.state==='待人工验收'?'查看交付':'打开竞赛模式',
                         data.canResume?'co-recovery-primary':'');
        action.onclick=async()=>{
            if(!data.canResume){window.openContest();return;}
            const next=data.positions.join('、');
            if(await window.mtConfirm('将从「'+next+'」继续，'+estimate+'。系统会核对已保留成果。继续可能唤醒智能体并执行项目代码。确认继续？')){
                await refresh({action:'resume',revision:data.revision},'/api/series');
            }
        };
        if(data.canPreview){
            const preview=add(footer,'button',impact?'重新预览':'预览变更','co-preview');
            preview.onclick=async()=>{
                preview.disabled=true;
                preview.textContent='正在核对文件…';
                await refresh({action:'impact',revision:data.revision},'/api/series');
                preview.disabled=false;
                preview.textContent=impact?'重新预览':'预览变更';
            };
            if(impact)renderImpact(section,impact);
        }
        if(data.retained.length||data.steps.length){
            const details=add(section,'details','');
            details.open=!!expanded;
            add(details,'summary','查看成果和剩余步骤');
            const lists=add(details,'div','','co-recovery-lists');
            for(const [name,items] of [['已保留成果',data.retained],['剩余步骤',data.steps]]){
                if(!items.length)continue;
                const group=add(lists,'div','');
                add(group,'b',name);
                const list=add(group,name==='剩余步骤'?'ol':'ul','');
                for(const item of items){
                    const agents=item.agents?.length?' · '+item.agents.join('、'):'';
                    add(list,'li',item.title+' · '+(item.detail||item.status+' · '+item.turns+' 回合'+agents));
                }
            }
        }
    }
    function quotaPanel(data){
        const quota=data.quota;
        if(!quota)return;
        $('quota-label').textContent='项目额度 · 已用 '+quota.used+
            (quota.remaining===null?' 回合':' · 剩余 '+quota.remaining+' 回合');
        const panel=$('quota-inputs');
        if($('project-budget').open && panel.dataset.revision===String(quota.revision))return;
        panel.replaceChildren();
        panel.dataset.revision=quota.revision;
        function input(name,label,value){
            const el=add(add(panel,'label',label),'input','');
            el.name=name;el.type='number';el.min=0;el.max=10000;
            el.placeholder='不限';el.value=value??'';
        }
        input('total','项目总上限',quota.total);
        if(quota.counts['editor-gpt'])add(panel,'p','编辑器 GPT 已用 '+quota.counts['editor-gpt']+' 回合');
        for(const name of data.team.members)
            input(name,name+' · 已用 '+(quota.counts[name]||0),quota.seats[name]);
    }
    function render(data){
        quotaPanel(data);
        const {team,seats,tasks}=data;
        const active=tasks.filter(t=>['运行中','已暂停','待处理'].includes(t.state));
        const offline=t=>t.steps.filter(s=>s.status!=='已回报'&&!seats[s.agent]?.online).map(s=>s.agent);
        const cards=new Map();
        recovery(data.recovery);
        const blocked=overview(data,active,offline,cards);
        const progressing=active.filter(t=>t.state==='运行中'&&!t.reason&&!offline(t).length&&!t.steps.some(s=>s.status==='失败'));
        const metrics=$('metrics');
        metrics.replaceChildren();
        for(const [title,count] of [
            ['席位在线',team.members.filter(n=>seats[n]?.online).length+' / '+team.members.length],
            ['运行中',progressing.length],
            ['当前瓶颈',blocked],
            ['待人工复核',data.stages.filter(r=>r.status==='待复核').length]
        ]){
            const tile=add(metrics,'div','');
            if(count && (title==='当前瓶颈'||title==='待人工复核'))tile.className='co-attention';
            add(tile,'span',title);
            add(tile,'strong',count);
        }
        $('team').replaceChildren();
        for(const n of team.members){
            const seat=add($('team'),'div','','co-seat');
            add(seat,'b',n);
            const status=seats[n];
            chip(seat,!status?.online?'离线':status.busy?'工作中':'在线',status?.online?'ok':'');
            add(seat,'small',Object.keys(labels).filter(k=>team[k]===n).map(k=>labels[k]).join(' · ')||'协作者');
        }
        if (!$('budget').open) for(const [k,v] of Object.entries(data.limits))form.elements.namedItem(k).value=v;
        matrix(data);
        const list=$('tasks');
        const expanded=new Set([...list.querySelectorAll('details[open]')].map(x=>x.dataset.uid));
        const choices=new Map([...list.querySelectorAll('select')].map(x=>[x.dataset.uid,x.value]));
        list.replaceChildren();
        if (!tasks.length) add(list,'p','暂无协作任务。选择「审题」等阶段，补充题目后发送给总控。');
        for (const t of [...active,...tasks.filter(t=>!active.includes(t))]){
            const card=add(list,'article','');
            card.tabIndex=-1;
            cards.set(t.uid,card);
            const title=add(card,'div','','co-row');
            add(title,'b',name(t.channel)+' · '+t.stage+' · 总控 '+t.leader);
            const waiting=t.state==='运行中'&&offline(t).length>0;
            chip(title,waiting?'等待上线':t.state,waiting?'risk':tone(t.state));
            const runs=active.includes(t);
            const time=runs&&t.state!=='已暂停'?' · 剩余 '+Math.max(0,Math.ceil((t.deadline-Date.now()/1000)/60))+' 分钟':'';
            add(title,'small','唤醒 '+t.used+' / '+t.limits.turns+time);
            if (t.source?.contest) add(card,'small','竞赛任务 · '+t.source.node);
            else if (t.source) add(card,'small','由'+t.source.stage+'交接 · 第 '+t.source.revision+' 次验收');
            add(card,'p',t.request,'co-request');
            const flow=add(card,'div','','co-flow');
            for (const phase of ['派工','执行',...(t.reworks?['返工']:[]),...(t.crosscheck?['交叉复核']:[]),'汇总']){
                add(flow,'span',phase,t.phase===phase?'live':'');
            }
            if (t.quality) {
                const result=add(card,'details','');
                result.dataset.uid=t.uid+'-checks';
                result.open=expanded.has(result.dataset.uid);
                add(result,'summary','验收完整度　'+t.quality.score+' / 100');
                for (const [label,passed] of Object.entries(t.quality.checks)) {
                    add(result,'p',(passed?'✓　':'○　')+label);
                }
                for (const issue of t.quality.issues) add(card,'p',issue,'risk');
            }
            if (t.deliveries?.length || t.unplanned?.length) {
                const links=add(card,'div','','co-row');
                const verified=t.deliveries.filter(item=>item.status==='一致').length;
                if (t.deliveries.length) chip(links,'交付核验 '+verified+' / '+t.deliveries.length,
                    verified===t.deliveries.length?'ok':'risk');
                if (t.unplanned.length) add(links,'span','同期未声明变动 '+t.unplanned.length+' 个文件');
                add(links,'button','核对文件','co-link').onclick=()=>review(t.channel,t.stage);
            }
            if (t.reworks || Object.keys(t.owners||{}).length) {
                const log=add(card,'details','');
                log.dataset.uid=t.uid+'-log';
                log.open=expanded.has(log.dataset.uid);
                add(log,'summary','写入分工与返工记录 · 已返工 '+t.reworks+' 次');
                for (const [path,owner] of Object.entries(t.owners||{})) add(log,'p',owner+' · '+path);
                for (const request of t.corrections||[]) add(log,'p',request);
            }
            if (t.reports.length) add(card,'p','已回报　'+t.reports.join('、'));
            if (t.blocked.length && !t.quality) add(card,'p','报告阻塞　'+t.blocked.join('、'),'risk');
            if (t.reason) add(card,'p',t.reason,'risk');
            if (waiting) add(card,'p','等待席位上线　'+offline(t).join('、')+'。请检查对应终端，时限仍在计时。','risk');
            const action=(parent,key,label,agent)=>{
                const b=add(parent,'button',label);
                b.dataset.action=key;
                b.onclick=async ()=>{
                    const warning={stop:'终止后不再接收旧回报。已运行的命令可能仍在执行。',pause:'暂停后未完成的回报会失效，已发出的请求仍可能计费。',
                        retry:'仅重派该席位，请先确认原进程已停止，避免重复写文件或计费。',resume:'继续将重派未完成的席位，可能产生费用。',extend:'增加 5 次唤醒预算，最多 60 次。'};
                    const target=key==='takeover'?agent.value:agent;
                    warning.takeover='本轮由 '+target+' 接管汇总，原回报将失效。若接管者参与过求解，请另行核对其结论。';
                    if(await window.mtConfirm(warning[key]+'确认操作？')) refresh({uid:t.uid,updated:t.updated,action:key,agent:target});
                };
            };
            if (runs){
                for (const s of t.steps){
                    const line=add(card,'div','','co-row');
                    add(line,'span',s.agent);
                    chip(line,s.status,tone(s.status));
                    if(s.reason) add(line,'span',s.reason,'risk');
                    if(s.retries) add(line,'small','自动重试 '+s.retries+' 次');
                    if(t.state!=='已暂停'&&s.status!=='已回报') action(line,'retry','重派',s.agent);
                }
                const controls=add(card,'div','','co-row');
                if(t.used>=t.limits.turns&&t.used<60) action(controls,'extend','增加预算');
                if(t.state==='已暂停') action(controls,'resume','继续');
                else action(controls,'pause','暂停');
                action(controls,'stop','终止');
                if((t.members||team.members).length>1&&t.phase==='汇总'&&t.state!=='已暂停'&&t.used<t.limits.turns){
                    const line=add(card,'div','','co-row');
                    const select=add(line,'select','');
                    select.dataset.uid=t.uid;
                    select.setAttribute('aria-label','本轮汇总接管人');
                    for(const n of (t.members||team.members).filter(n=>n!==t.leader)){
                        const opt=add(select,'option',n+(seats[n]?.online?'':'（离线）'));
                        opt.value=n;
                        if(choices.get(t.uid)===n) opt.selected=true;
                    }
                    action(line,'takeover','接管汇总',select);
                }
            }
            if(t.summary){
                const detail=add(card,'details','');
                detail.dataset.uid=t.uid;
                detail.open=expanded.has(t.uid);
                add(detail,'summary','查看汇总');
                const report=add(detail,'p',t.summary,'co-summary');
                window.typesetModelText?.(report);
                if(data.stages.some(r=>r.uid===t.uid)){
                    add(card,'button','进度与复核','co-link').onclick=()=>review(t.channel,t.stage);
                }
            }
        }
    }
    let busy=false;
    async function refresh(body,path='/api/cooperation'){
        if (busy) return;
        busy=true;
        const headers={'X-Session-Token':window.__SESSION_TOKEN__,'Content-Type':'application/json'};
        try{
            let message='';
            if (body){
                if(body.action==='impact'||body.action==='rerun')impact=null;
                const res=await fetch(path,{headers,method:'POST',body:JSON.stringify(body)});
                if(!res.ok)message=(await res.json()).detail||'操作失败';
                else if(path==='/api/series'){
                    const result=await res.json();
                    if(body.action==='impact')impact=result;
                    else if(result.state==='需处理')message=result.reason;
                }
                else if(body.action==='limits') $('budget').open=false;
                else if(body.action==='quota') $('project-budget').open=false;
            }
            const res=await fetch('/api/cooperation',{headers,cache:'no-store'});
            if(!res.ok)throw Error('请重新启动新版房间');
            render(await res.json());
            if(body?.action==='impact'&&impact){
                const panel=$('recovery').querySelector('.co-impact');
                panel.querySelector('button').focus({preventScroll:true});
                panel.scrollIntoView({block:'nearest'});
            }
            if(message&&path==='/api/series'){
                add($('recovery'),'p',message,'co-recovery-warning').setAttribute('role','alert');
                window.mtToast?.(message);
            }
            $('sync').textContent=message||'更新于 '+new Date().toLocaleTimeString();
        }catch(e){$('sync').textContent=String(e.message)}
        finally{busy=false;}
    }
    form.onsubmit=e=>{
        e.preventDefault();
        const limits=Object.fromEntries([...new FormData(form)].map(([k,v])=>[k,Number(v)]));
        refresh({action:'limits',limits});
    };
    async function saveQuota(reset){
        const editor=$('quota-form');
        if(!editor.reportValidity())return;
        const {total,...seats}=Object.fromEntries([...new FormData(editor)].map(([k,v])=>[k,v===''?null:Number(v)]));
        const revision=Number($('quota-inputs').dataset.revision);
        if(reset && !await window.mtConfirm('保存当前上限，并把已用回合重新从零计算？原协作记录会保留，已领取的任务继续执行。'))return;
        refresh({action:'quota',total,seats,revision,reset});
    }
    $('quota-form').onsubmit=e=>{e.preventDefault();saveQuota(false)};
    $('quota-reset').onclick=()=>saveQuota(true);
    open.onclick=()=>{box.showModal();box.querySelector('.co-body').scrollTop=0;refresh()};
    $('close').onclick=()=>box.close();
    $('refresh').onclick=()=>refresh();
    setInterval(()=>{if(box.open&&!document.hidden&&!document.querySelector('#mt-confirm[open]')&&!box.querySelector('article button:focus,article select:focus,#co-next button:focus,#co-matrix button:focus,#co-recovery :is(button,summary,input):focus'))refresh()},5000);
})();
