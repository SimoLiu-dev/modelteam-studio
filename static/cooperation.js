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
          <div id="co-metrics"></div>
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
              </details>
              <p>一次唤醒指一个席位领取一次任务。模型内部调用与计费以服务商为准。</p>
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
    }
    function render(data){
        const {team,seats,tasks}=data;
        const active=tasks.filter(t=>['运行中','已暂停','待处理'].includes(t.state));
        const offline=t=>t.steps.filter(s=>s.status!=='已回报'&&!seats[s.agent]?.online).map(s=>s.agent);
        const progressing=active.filter(t=>t.state==='运行中'&&!offline(t).length);
        const metrics=$('metrics');
        metrics.replaceChildren();
        for(const [title,count] of [
            ['席位在线',team.members.filter(n=>seats[n]?.online).length+' / '+team.members.length],
            ['运行中',progressing.length],
            ['需处理',active.length-progressing.length+data.stages.filter(r=>['文件变动','待返工'].includes(r.status)).length],
            ['待人工复核',data.stages.filter(r=>r.status==='待复核').length]
        ]){
            const tile=add(metrics,'div','');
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
                b.onclick=()=>{
                    const warning={stop:'终止后不再接收旧回报。已运行的命令可能仍在执行。',pause:'暂停后未完成的回报会失效，已发出的请求仍可能计费。',
                        retry:'仅重派该席位，请先确认原进程已停止，避免重复写文件或计费。',resume:'继续将重派未完成的席位，可能产生费用。',extend:'增加 5 次唤醒预算，最多 60 次。'};
                    const target=key==='takeover'?agent.value:agent;
                    warning.takeover='本轮由 '+target+' 接管汇总，原回报将失效。若接管者参与过求解，请另行核对其结论。';
                    if(confirm(warning[key]+'确认操作？')) refresh({uid:t.uid,updated:t.updated,action:key,agent:target});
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
                if(t.phase==='汇总'&&t.state!=='已暂停'&&t.used<t.limits.turns){
                    const line=add(card,'div','','co-row');
                    const select=add(line,'select','');
                    select.dataset.uid=t.uid;
                    select.setAttribute('aria-label','本轮汇总接管人');
                    for(const n of team.members.filter(n=>n!==t.leader)){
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
    async function refresh(body){
        if (busy) return;
        busy=true;
        const headers={'X-Session-Token':window.__SESSION_TOKEN__,'Content-Type':'application/json'};
        try{
            if (body){
                const res=await fetch('/api/cooperation',{headers,method:'POST',body:JSON.stringify(body)});
                if(!res.ok)throw Error((await res.json()).detail||'操作失败');
                if(body.action==='limits') $('budget').open=false;
            }
            const res=await fetch('/api/cooperation',{headers,cache:'no-store'});
            if(!res.ok)throw Error('请重新启动新版房间');
            render(await res.json());
            $('sync').textContent='更新于 '+new Date().toLocaleTimeString();
        }catch(e){$('sync').textContent=String(e.message)}
        finally{busy=false;}
    }
    form.onsubmit=e=>{
        e.preventDefault();
        const limits=Object.fromEntries([...new FormData(form)].map(([k,v])=>[k,Number(v)]));
        refresh({action:'limits',limits});
    };
    open.onclick=()=>{box.showModal();refresh()};
    $('close').onclick=()=>box.close();
    $('refresh').onclick=()=>refresh();
    setInterval(()=>{if(box.open&&!document.hidden&&!box.querySelector('article button:focus,article select:focus'))refresh()},5000);
})();
