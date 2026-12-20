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
            if(action==='prepare'){notice.textContent='';return result;}
            if(action==='edit'){
                if(await window.openDeliveryDraft(result.questions.join(' '),result.draft)){
                    modal.close();cockpit.close();
                }
                return;
            }
            const opened=selector=>!!content.querySelector(selector+'[open]');
            const expanded={plan:opened('.race-plan'),judge:opened('.race-judge'),deep:opened('.race-deep')};
            if(!action&&!editing&&batch.state&&content.querySelector('.race-hero')&&JSON.stringify(batch)===JSON.stringify(result))return;
            batch=result;
            if(batch.state)showSeries(expanded);
            else setup(current);
        }catch(e){notice.textContent=e.message;}
        finally{working=false;}
    }
    function editOutline(panel){
        const draft=batch.planning;
        panel.replaceChildren();
        add(panel,'summary','调整分题计划');
        panel.open=true;
        const fields=draft.questions.map((q,index)=>{
            const block=add(panel,'section','','race-plan-edit');
            add(block,'b',channelName(q.channel));
            const values={};
            for(const [key,label,max] of [['title','标题',100],['goal','求解目标与约束',900],['output','结果与主图',300],['acceptance','验收标准',300]]){
                const el=add(add(block,'label',label),'textarea');
                el.dataset.field=key;
                el.rows=key==='goal'?5:key==='title'?1:2;
                el.value=q[key];el.maxLength=max;el.required=true;
                values[key]=el;
            }
            const list=(title,options,selected)=>{
                const area=add(block,'div','','race-deps');
                if(options.length)add(area,'span',title);
                const boxes=options.map(k=>[k,check(area,k,selected.includes(k))]);
                return ()=>boxes.filter(([,el])=>el.checked).map(([k])=>k);
            };
            const dependencies=list('前置题目',draft.questions.slice(0,index).map(s=>s.channel),q.depends);
            const files=list('可用附件',draft.files,q.inputs);
            return ()=>({channel:q.channel,depends:dependencies(),inputs:files(),
                ...Object.fromEntries(Object.entries(values).map(([k,el])=>[k,el.value.trim()]))});
        });
        for(const el of content.querySelectorAll('.race-actions button'))el.disabled=true;
        refresh.disabled=true;
        panel.addEventListener('toggle',()=>{if(!panel.open&&panel.isConnected)panel.open=true;});
        const line=add(panel,'div','','race-sources');
        const message=add(panel,'p');
        const save=button(line,'保存修订',async()=>{
            const invalid=Array.from(panel.querySelectorAll('textarea')).find(el=>!el.value.trim());
            if(invalid){invalid.focus();message.textContent='请填写每问的标题、目标、输出和验收标准。';return;}
            panel.inert=true;
            try{
                await seriesRequest('revise',{questions:fields.map(read=>read())});
                if(panel.isConnected)message.textContent=notice.textContent;
            }finally{panel.inert=false;}
        },'primary');
        save.id='race-save-plan';
        button(line,'取消',()=>showSeries({plan:true}));
    }
    function showSeries(keepReview=false){
        editing=false;
        refresh.hidden=false;
        refresh.disabled=false;
        notice.textContent='';
        content.replaceChildren();
        const hero=add(content,'div','','race-hero');
        const heading=add(hero,'div');
        add(heading,'h2',batch.name);
        add(heading,'p','整题自动交付 · '+batch.state+' · '+localDate(batch.deadline*1000).replace('T',' ')+' 截止');
        const progress=add(hero,'div','','race-progress');
        const count=batch.rows.filter(r=>r.state==='已核验').length;
        add(progress,'b',batch.rows.length?'已核验 '+count+' / '+batch.rows.length+' 问':'等待分题配置');
        const meter=add(progress,'progress');
        meter.max=batch.rows.length||1;meter.value=count;
        if(!batch.rows.length)meter.hidden=true;
        if(batch.planning){
            const plan=add(content,'details','','race-review race-plan');
            const questions=batch.planning.questions;
            add(plan,'summary','自主拆题 · '+batch.planning.seat+' · '+(questions.length?questions.length+' 问':'等待回报'));
            plan.open=!!keepReview?.plan||(!batch.rows.length&&!!questions.length);
            if(!batch.rows.length&&questions.length&&batch.state==='已暂停'){
                const revise=button(plan,'调整计划',()=>editOutline(plan));
                revise.id='race-revise';
                if(batch.planning.edited)add(plan,'small','　已人工修订');
            }
            for(const q of questions){
                add(plan,'div',channelName(q.channel)+'　'+q.title,'race-plan-name');
                add(plan,'p',q.depends.length?'依赖 '+q.depends.map(channelName).join('、'):'独立求解');
                if(q.inputs.length)add(plan,'p','输入　'+q.inputs.join('、'));
                add(plan,'div',q.goal);
                add(plan,'div','输出　'+q.output);
                add(plan,'div','验收　'+q.acceptance);
            }
        }
        if(batch.judge){
            const j=batch.judge,last=j.rounds.at(-1);
            const report=add(content,'details','','race-review race-judge');
            const state=batch.reason.startsWith('独立评审')?'评审中':last?last.decision+' · '+last.total+' / 20':'等待送审';
            add(report,'summary','独立评委 · '+j.seat+' · '+state);
            report.open=!!keepReview?.judge||!!last&&batch.state==='需处理';
            add(report,'p','评委不参与求解。每项满分 5 分，自动返工最多一轮。模拟评分仅供人工复核。');
            j.rounds.forEach((v,i)=>{
                add(report,'div','第 '+(i+1)+' 轮 · '+v.decision+' · '+v.total+' / 20','race-plan-name');
                const list=add(report,'div','','race-deps');
                j.axes.forEach((axis,k)=>add(list,'span',axis+' '+v.scores[k],'mt-chip mt-chip-'+(v.scores[k]<3?'wait':'info')));
                for(const [q,msg] of Object.entries(v.evidence))add(report,'div',channelName(q)+'　'+msg);
                for(const [q,msg] of Object.entries(v.fixes))add(report,'div',channelName(q)+' 返工要求　'+msg);
                if(v.rerun)add(report,'p','重新派发　'+v.rerun.map(channelName).join('、'));
            });
        }
        if(batch.reason)add(content,'p',batch.reason,'race-hint');
        if(batch.overlaps?.length){
            const longest=batch.overlaps.reduce((a,b)=>a.seconds>=b.seconds?a:b);
            add(content,'p','编程回合最长重叠 '+longest.seconds.toFixed(1)+' 秒 · '+
                longest.questions.map(channelName).join(' 与 ')+' · 从领取任务到提交回报');
        }
        if(batch.review){
            const review=add(content,'details','','race-review race-deep');
            const phase=batch.review.state==='运行中'?batch.review.phase:batch.review.state;
            add(review,'summary','智能体深度审题 · '+(batch.review.text?'查看审题报告':phase));
            if(batch.review.text){
                add(review,'div',batch.review.text.replace(/^【阶段汇总】/,'').replace(/【/g,'\n【').trim());
                review.open=!!keepReview?.deep||batch.state==='需处理'||batch.state==='已暂停';
            }else add(review,'p','团队核对硬约束、隐含假设、附件字段和前置关系。通过后才能派发求解。');
        }
        const table=add(content,'div','','race-route');
        for(const row of batch.rows){
            const line=add(table,'div','','race-line');
            const label=add(line,'div','','race-label');
            add(label,'b',channelName(row.channel)+'　'+row.title);
            add(label,'p',row.depends.length?'读取 '+row.depends.map(channelName).join('、')+' 的结果表':'独立求解');
            const tone=row.state==='已核验'?'ok':['等待审题','等待前问','排队中'].includes(row.state)?'idle':
                ['待核查','已终止','待处理'].includes(row.state)?'risk':'info';
            const flow=add(line,'div','','race-batch-flow');
            add(flow,'span',row.state,'mt-chip mt-chip-'+tone);
            if(row.coder)add(flow,'b',row.coder);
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
            if(['已暂停','需处理'].includes(batch.state)&&!batch.judge?.halted){
                const when=input(add(actions,'label','调整截止时间　'),'datetime-local',localDate(batch.deadline*1000));
                when.required=true;
                button(actions,'保存时间',async()=>{
                    const deadline=Math.floor(new Date(when.value).getTime()/1000);
                    if(!when.reportValidity()||!Number.isFinite(deadline))return;
                    if(deadline<=Date.now()/1000){notice.textContent='请设置将来的截止时间。';return;}
                    await seriesRequest('deadline',{deadline});
                });
            }
            if(batch.state==='推进中')button(actions,'暂停后续派发',()=>seriesRequest('pause'));
            else if(!batch.judge?.halted)button(actions,'继续推进',async()=>{
                const recovery=batch.recoverable?'服务重启中断的回合会从现有阶段恢复，只唤醒尚未回报的席位。':'';
                if(await window.mtConfirm(recovery+'继续可能保存分题配置、重新审题或重派小问，消耗模型额度、执行代码并覆盖本问产物。请确认项目可信且已备份。'))seriesRequest('resume');
            });
            button(actions,'停止后续派发',async()=>{
                if(await window.mtConfirm('停止后续派发？当前任务可在驾驶舱单独终止。'))seriesRequest('stop');
            });
            add(content,'p',(batch.parallel>1?'独立小问最多并行 '+batch.parallel+' 问。':'按依赖逐问执行。')+'查看回报或处理掉线，请返回驾驶舱。');
        }
    }
    function intake(form,fields,name,rows,sync){
        const panel=add(form,'details','','race-intake');
        fields.after(panel);
        add(panel,'summary','智能拆题　·　从文件、知识库或原文开始');
        add(panel,'p','在本机识别编号、前置关系和 inputs 里的附件。预览不保存、不调用模型。');
        const sources=add(panel,'div','','race-sources');
        const file=add(sources,'input');
        file.type='file';file.accept='.md,.txt,.pdf,.docx';file.hidden=true;
        button(sources,'选择赛题文件',()=>file.click());
        const docs=add(sources,'select');
        docs.setAttribute('aria-label','选择知识库赛题');
        add(docs,'option','从本地知识库选择').value='';
        const text=add(panel,'textarea');
        text.id='race-text';text.rows=5;text.maxLength=80000;
        text.placeholder='共享单车调度\n问题一：用附件 1 估计各站点的需求。\n问题二：根据上一问结果优化调度方案。';
        text.setAttribute('aria-label','赛题原文');
        const controls=add(panel,'div','','race-sources');
        const planArea=add(panel,'div','','race-planner');
        const limits=add(planArea,'div','','race-sources');
        const cap=add(add(limits,'label','自主拆题上限　'),'select');
        cap.id='race-cap';
        for(let n=2;n<=8;n++)add(cap,'option',n+' 问').value=n;
        cap.value=String(Math.min(3,Math.max(2,rows.length)));
        const planHold=check(limits,'拆题后等我确认',true);
        planHold.id='race-plan-hold';
        const files=add(planArea,'div','','race-deps');
        files.id='race-plan-files';
        add(planArea,'p','由总控从原文生成目标、关联附件、前置关系、结果表和验收标准。仅使用从 q1 开始的空闲新配置，规划会调用模型。');
        const run=button(controls,'预览拆题',()=>operate(run,async()=>{
            const draft=await api('series/preview',{text:text.value});
            if((active||rows.some(row=>row.title.value||row.options.some(([,box])=>box.checked))) &&
               !await window.mtConfirm('替换表单里的小问、依赖与未保存的拆题修改？已保存的编程手配置会保留。'))return;
            apply(draft);
        }));
        run.id='race-preview';
        const status=add(controls,'span');
        status.setAttribute('role','status');
        let active=false,loaded=false,busy=false,original="";
        const hint=add(form,'p','','race-hint');
        hint.hidden=true;
        form.querySelector('h3').after(hint);
        async function api(path,body){
            const headers={'X-Session-Token':window.__SESSION_TOKEN__};
            if(body && !(body instanceof FormData)){
                headers['Content-Type']='application/json';body=JSON.stringify(body);
            }
            const response=await fetch('/api/'+path,{headers,method:body?'POST':'GET',body,cache:'no-store'});
            const data=await response.json();
            if(!response.ok)throw Error(data.detail||'读取失败，请重试。');
            return data;
        }
        async function operate(btn,fn){
            if(busy)return;
            busy=true;
            const old=btn.textContent;
            btn.textContent='读取中…';
            panel.setAttribute('aria-busy','true');
            panel.querySelectorAll('button,textarea,select').forEach(el=>el.disabled=true);
            status.textContent='';status.className='';
            try{await fn();}
            catch(e){status.textContent=e.message;status.className='danger';}
            finally{
                busy=false;btn.textContent=old;
                panel.removeAttribute('aria-busy');
                panel.querySelectorAll('button,textarea,select').forEach(el=>el.disabled=false);
            }
        }
        panel.ontoggle=async()=>{
            if(!panel.open||loaded)return;
            loaded=true;
            try{
                const names=await api('series/inputs');
                files.replaceChildren();
                if(names.length)add(files,'span','可供规划使用的附件');
                for(const path of names)check(files,path.slice(7),false).value=path;
                docs.length=1;
                for(const doc of await api('knowledge'))add(docs,'option',doc.name).value=doc.id;
            }catch{loaded=false;status.textContent='知识库暂时不可用，可以直接粘贴。';}
        };
        function changed(){
            status.className='';
            status.textContent=active?'下方仍是上次预览，请重新拆题以应用原文修改。':'';
        }
        text.oninput=changed;
        async function replace(btn,path,body){
            await operate(btn,async()=>{
                if(text.value.trim()&&!await window.mtConfirm('用所选文件替换上方的赛题原文？'))return;
                const result=await api(path,body);
                text.value=result.text;changed();
                if(!active)status.textContent='已读取正文，请核对后预览。';
            });
        }
        file.onchange=async()=>{
            if(!file.files.length)return;
            const data=new FormData();
            data.append('file',file.files[0]);file.value='';
            await replace(sources.querySelector('button'),'series/document',data);
        };
        docs.onchange=async()=>{
            if(docs.value)await replace(run,'series/preview',{document:Number(docs.value)});
            docs.value='';
        };
        function apply(draft){
            active=true;original=text.value;notice.textContent="";
            if(!name.value.trim())name.value=draft.name;
            for(const row of rows){
                row.group.querySelector('.race-imported')?.remove();
                const item=draft.questions.find(x=>x.channel===row.ch);
                row.chosen.checked=!!item;
                row.title.value=item?.title||'';
                row.plot.checked=true;
                row.readDraft=null;
                for(const [other,box] of row.options)box.checked=!!item?.depends.includes(other);
                if(!item)continue;
                const area=add(row.group,'div','','race-imported');
                const label=add(area,'label','第 '+item.line+' 行起 · 编程手求解目标');
                const goal=add(label,'textarea');
                goal.value=item.saved?.goal??item.goal;goal.rows=3;
                if(item.saved){
                    goal.readOnly=true;
                    add(area,'p','保留已有配置 · '+(item.saved.inputs.join('、')||'无直接附件')+
                        (item.saved.experiment?'。请先在编程手切换为单方案。':'。修改请前往编程手。'));
                    row.readDraft=()=>({revision:item.saved.revision});
                }else{
                    const line=add(area,'div','','race-deps');
                    const none=check(line,'无直接附件（纯公式或只读前问）',false);
                    const extra=add(area,'details');
                    const summary=add(extra,'summary');
                    const list=add(extra,'div','','race-deps');
                    const choices=draft.files.map(f=>[f,check(list,f.slice(7),item.inputs.includes(f))]);
                    const selected=()=>choices.filter(([,box])=>box.checked).map(([f])=>f);
                    function update(){
                        const names=selected().map(f=>f.slice(7));
                        summary.textContent=names.length?'输入附件 · '+names.join('、'):
                            draft.files.length?'选择 inputs 中的附件':'inputs 中暂无可选附件';
                    }
                    none.onchange=()=>{if(none.checked)choices.forEach(([,box])=>box.checked=false);update();};
                    list.onchange=()=>{none.checked=false;update();};
                    update();
                    row.readDraft=()=>({revision:0,goal:goal.value,inputs:selected(),formula:none.checked});
                }
                for(const warning of item.warnings)add(area,'p',warning,'race-warning');
            }
            sync();
            const kept=draft.questions.filter(x=>x.saved).length;
            const edges=draft.questions.reduce((n,item)=>n+item.depends.length,0);
            hint.hidden=false;
            hint.textContent='识别 '+draft.questions.length+' 问 · '+edges+' 条前置关系 · 保留 '+kept+
                ' 份已有配置。请逐问核对目标、附件和依赖。启动时，所选题目与目标将发送给团队。';
            status.textContent='已填入下方表单，尚未保存。';
            panel.open=false;
            form.querySelector('#race-prepare').hidden=kept===draft.questions.length;
            form.querySelector('h3').scrollIntoView({block:'start'});
        }
        return selected=>{
            if(busy)throw Error('请等待读取完成。');
            if(!active)return;
            if(text.value!==original)throw Error('赛题原文已变化，请重新预览拆题。');
            const drafts={};
            for(const row of selected){
                if(!row.readDraft)throw Error(channelName(row.ch)+'未包含在拆题预览中，请重新拆题。');
                const d=row.readDraft();
                if(!d.revision){
                    if(!d.goal.trim()||d.goal.length>1600)throw Error(channelName(row.ch)+'请填写 1–1600 字求解目标。');
                    if(!d.formula&&!d.inputs.length)throw Error(channelName(row.ch)+'请选择输入附件，或确认无直接附件。');
                }
                drafts[row.ch]=d;
            }
            return drafts;
        };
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
            rows.push({ch,group,chosen,title,plot,difficulty,options});
        }
        function sync(){
            const enabled=new Set(rows.filter(r=>r.chosen.checked).map(r=>r.ch));
            for(const row of rows){
                const imported=row.group.querySelector('.race-imported');
                if(imported)imported.hidden=!row.chosen.checked;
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
            const readDrafts=intake(form,fields,name,rows,sync);
            const box=add(form,'section','','race-options');
            tools.before(box);
            add(box,'b','整题自动交付设置');
            const switches=add(box,'div','','race-deps');
            const deep=check(switches,'智能体深度审题',false);
            deep.id='race-deep';
            const hold=check(switches,'审题后等我确认',false);
            hold.disabled=true;
            deep.onchange=()=>{hold.disabled=!deep.checked;if(!deep.checked)hold.checked=false;};
            const team=window.__MODEL_TEAM__;
            const available=(team?.members||[]).filter(n=>n!==team.leader && /^(codex|claude)(-|$)/.test(n));
            const reserved=[team?.reviewer,...(team?.members||[]).slice().reverse()].find(n=>
                n&&n!==team.leader&&available.some(worker=>worker!==n));
            const judge=check(switches,'独立评委'+(reserved?' · '+reserved:'（需至少三席）'),false);
            judge.id='race-judge';judge.disabled=!reserved;
            const concurrent=add(add(switches,'label','同时求解　'),'select');
            concurrent.id='race-parallel';
            add(concurrent,'option','逐问执行').value=1;
            for(let n=2;n<=available.length;n++)add(concurrent,'option',n+' 问并行').value=n;
            concurrent.disabled=available.length<2;
            const explanation=add(box,'p');
            function describe(){
                const capacity=available.filter(n=>!judge.checked||n!==reserved).length;
                for(const o of concurrent.options)o.disabled=Number(o.value)>Math.max(capacity,1);
                if(Number(concurrent.value)>capacity)concurrent.value=String(Math.max(1,capacity));
                concurrent.disabled=capacity<2;
                explanation.textContent=(deep.checked?'审题将共享分题目标、文件名和表格抽样统计。':'')+
                    (judge.checked?'评委独立阅读题面、论文摘录与实测证据，最多自动返工一轮。':'')+
                    (capacity<2?'当前可逐问执行。':concurrent.value==='1'?'当前逐问执行。':'总控逐问派工、复核，每问一名编程席位写入文件。');
            }
            judge.onchange=describe;
            const autonomous=button(form.querySelector('.race-planner .race-sources'),'自主拆题并规划',async()=>{
                if(working||!form.reportValidity())return;
                const text=form.querySelector('#race-text').value.trim();
                if(text.length<10||text.length>24000){notice.textContent='请提供 10–24000 字的完整赛题。';return;}
                const inputs=Array.from(form.querySelectorAll('#race-plan-files input:checked'),el=>el.value);
                const planPause=form.querySelector('#race-plan-hold').checked;
                const config={text,inputs,name:name.value,deadline:Math.floor(new Date(end.value).getTime()/1000),
                    maxQuestions:Number(form.querySelector('#race-cap').value),parallel:Number(concurrent.value),
                    planPause,deep:deep.checked,reviewPause:hold.checked,judge:judge.checked};
                const msg='将向模型发送完整题面和 '+inputs.length+' 个已选附件名，按原文重新规划，不采用手动分题。'+
                    (planPause?'生成计划后暂停，确认前不保存编程配置。':'将自动保存配置、执行代码、覆盖同名产物并合稿。')+
                    (judge.checked?'独立评委可要求重跑指定问题及下游一次。':'')+
                    '请确认项目可信、材料可分享且已备份。';
                if(!await window.mtConfirm(msg,{title:'启动自主拆题',confirmLabel:'开始规划'}))return;
                form.inert=true;
                try{await seriesRequest('autoplan',config);}
                finally{form.inert=false;}
            });
            autonomous.id='race-autoplan';
            concurrent.onchange=describe;deep.addEventListener('change',describe);describe();
            async function submitSeries(onlySave){
                if(!form.reportValidity()||working)return;
                const selected=rows.filter(r=>r.chosen.checked);
                const questions=selected.map(r=>({
                    channel:r.ch,title:r.title.value,plot:r.plot.checked,
                    depends:r.options.filter(([,el])=>el.checked).map(([other])=>other)
                }));
                let drafts;
                try{drafts=readDrafts(selected);}
                catch(error){notice.textContent=error.message;return;}
                notice.textContent='';
                const config={name:name.value,deadline:Math.floor(new Date(end.value).getTime()/1000),
                              questions,auto:false,python:python.checked,drafts,judge:!onlySave&&judge.checked,deep:!onlySave&&deep.checked,reviewPause:!onlySave&&hold.checked,parallel:onlySave?1:Number(concurrent.value)};
                const count=Object.values(drafts||{}).filter(d=>!d.revision).length;
                const action=onlySave?'prepare':'start';
                const message=(count?'将在编程手新建 '+count+' 份配置，保留已有配置。':'')+
                    (onlySave?'仅保存所选小问的目标和附件，不派工。':
                     (deep.checked?'审题会发送目标、文件名和抽样列统计。':'')+(judge.checked?'独立评委将阅读论文摘录与实测证据，最多自动返工一轮。':'')+concurrent.selectedOptions[0].textContent+
                     '。题目会发送给模型，执行代码并覆盖同名产物，复制前问结果到 inputs。请确认内容可分享且项目可信、已备份。');
                if(!await window.mtConfirm(message,{title:onlySave?'保存分题配置':'启动 '+questions.length+' 问自动交付',
                    confirmLabel:onlySave?'保存配置':'启动整题'}))return;
                const btn=onlySave?prepare:start;
                const label=btn.textContent;
                btn.textContent=onlySave?'保存中…':'启动中…';
                form.inert=true;
                let result;
                try{result=await seriesRequest(action,config);}
                finally{form.inert=false;btn.textContent=label;}
                if(result?.revisions){
                    for(const row of selected){
                        const revision=result.revisions[row.ch];
                        row.readDraft=()=>({revision});
                        row.group.querySelectorAll('.race-imported input,.race-imported textarea').forEach(el=>el.disabled=true);
                    }
                    prepare.hidden=!rows.some(r=>r.readDraft&&!r.readDraft().revision);
                    form.querySelector('.race-hint').textContent='已保存所选小问配置。可在编程手检查，也可以直接启动整题。';
                    window.mtToast('已保存编程手配置，未启动任务。');
                }
            }
            const prepare=button(tools,'保存分题配置',()=>submitSeries(true));
            prepare.id='race-prepare';prepare.hidden=true;
            const start=button(tools,'整题自动交付',()=>submitSeries(false));
            start.id='race-series';
            const highlight=()=>{
                const advanced=judge.checked||deep.checked||Number(concurrent.value)>1;
                save.classList.toggle('primary',!advanced);
                start.classList.toggle('primary',advanced);
            };
            judge.addEventListener('change',highlight);
            deep.addEventListener('change',highlight);
            concurrent.addEventListener('change',highlight);
            add(form,'p','普通计划只记录标题和依赖。整题自动交付使用已保存的单方案配置，或按拆题预览新建配置。请选择 2–20 问，启用 Python 和每问主图。按前置关系派工并自动合稿。');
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
    modal.onclose=()=>{refresh.disabled=false;document.getElementById('co-refresh').click();};
    document.getElementById('mm-board').addEventListener('close',()=>{
        if(modal.open&&!editing) load();
    });
    setInterval(tick,1000);
    setInterval(()=>{
        if(modal.open && !editing && !refresh.disabled && !document.hidden && !document.getElementById('mm-board').open &&
            !pending && !working && !modal.querySelector('.race-content button:focus,.race-actions input:focus,details[open]:not(.race-review)')) load();
    },6000);
})();
