(() => {
    'use strict';
    const panel = document.getElementById('model-panel');
    const open = document.createElement('button');
    open.id = 'mm-open';
    open.textContent = '进度与复核';
    panel.querySelector('.mm-actions').after(open);
    const dialog = document.createElement('dialog');
    dialog.id = 'mm-board';
    dialog.innerHTML = '<div class="mb-head"><strong>进度与复核</strong><button id="mb-refresh">重算文件指纹</button><button id="mb-export">导出记录</button><button id="mb-close" aria-label="关闭">关闭</button></div>' +
        '<p id="mb-notice" role="status"></p><div class="mb-body"><nav aria-label="分题进度"></nav><section></section></div>';
    document.body.append(dialog);
    const nav = dialog.querySelector('nav');
    const detail = dialog.querySelector('section');
    const notice = dialog.querySelector('#mb-notice');
    const recovery = document.createElement('div');
    recovery.style.cssText="max-height:22vh;overflow:auto;padding:0 16px";
    notice.after(recovery);
    function showRecovery() {
        recovery.replaceChildren();
        create(recovery,'p','总控 · '+(state.leader||window.modelTeam.leader)+
            (state.leader_model?' · CLI 配置模型 '+state.leader_model:''));
        for(const item of state.failures||[]) {
            const line=create(recovery,'div','','mb-tools');
            create(line,'span',new Date(item.time*1000).toLocaleString()+' · '+item.channel+' · '+item.agent+' · '+item.reason);
            const stage=state.rows.find(r=>r.channel===item.channel && r.status==='进行中');
            if(stage && item.agent!=='claude') button(line,'队长接管草稿',()=>draft(stage,'接管',item));
            for(const [action,label] of [['retry','重新唤醒'],['discard','已接管，移除记录']]) {
                button(line,label,async()=>{
                    if(loading || !await window.mtConfirm(action==='retry'?'将按频道最新上下文重新唤醒，可能重复工作并产生费用。已检查现有交付？':'确认移除这条失败记录？')) return;
                    try {
                        const res=await fetch('/api/model-recovery',{method:'POST',headers:{...headers,'Content-Type':'application/json'},body:JSON.stringify({id:item.id,action})});
                        if(!res.ok) throw Error();
                        await refresh(true);
                    } catch {notice.textContent='处理失败，请刷新后重试。';}
                });
            }
        }
    }
    const input = document.getElementById('input');
    const names = window.modelChannels;
    const stages = Array.from(panel.querySelectorAll('.mm-actions button')).map(b=>b.textContent);
    const navStages = [...stages];
    navStages.splice(navStages.indexOf('求解')+1,0,'对比实验');
    const headers = {'X-Session-Token':window.__SESSION_TOKEN__};
    let state = {rows:[], files:[]}, selected, focus, loading = false, dirty = false, pendingOpen = false;
    const create = (parent, tag, text, cls='') => {
        const el = document.createElement(tag);
        el.textContent = text;
        el.className = cls;
        parent.append(el);
        return el;
    };
    const button = (parent, label, action, cls) => {
        const btn = create(parent, 'button', label, cls);
        btn.onclick = action;
        return btn;
    };
    const tone = s => s==='已通过' ? 'ok' : ['文件变动','待返工','待处理','已终止','已暂停'].includes(s) ? 'risk' : 'wait';
    const chipIcon = {ok:'✓', risk:'!', wait:'◷', info:'●', idle:'○'};
    const chipTone = s => s==='已通过' ? 'ok' :
        ['文件变动','待返工','待处理','已终止','已暂停'].includes(s) ? 'risk' :
        s==='进行中' ? 'info' : s==='未开始' ? 'idle' : 'wait';
    const chip = (parent, status) => {
        const kind = chipTone(status);
        return create(parent, 'span', chipIcon[kind]+' '+status, 'mt-chip mt-chip-'+kind);
    };
    function badge() {
        const count = state.rows.filter(r=>r.status!=='已通过' && r.status!=='进行中').length;
        open.textContent = '进度与复核' + (count ? ' · '+count : '')+(state.failures?.length?' · '+state.failures.length+' 项失败':'');
        panel.querySelectorAll('.mm-actions button').forEach(btn=>{
            const row = state.rows.find(r=>r.channel===window.activeChannel && r.stage===btn.textContent);
            btn.dataset.progress = row ? tone(row.status) : '';
            btn.title = (row ? row.status+' · ' : '') + '填入任务草稿';
        });
    }
    window.modelReviewWarning = async (ch, stage) => {
        const rows = state.rows.filter(r=>r.channel===ch);
        if (rows.some(r=>r.status==='进行中')) return await window.mtConfirm('本频道还有任务未收到阶段汇总。继续填入新草稿？');
        const invalid = rows.filter(r=>r.status!=='已通过' && navStages.indexOf(r.stage)<navStages.indexOf(stage));
        if (invalid.length) return await window.mtConfirm(invalid.map(r=>r.stage+'：'+r.status).join('\n')+'\n建议先检查上游结果。仍要填入草稿？');
        return true;
    };
    async function draft(row, mode, failure) {
        if (dirty && !await window.mtConfirm('复核意见尚未保存，仍要离开？')) return;
        const ch = mode==='交接' ? 'general' : row.channel;
        if (input.value.trim() && !await window.mtConfirm('替换当前未发送的草稿？')) return;
        if (window.activeChannel!==ch) window.switchChannel(ch);
        if (window.activeChannel!==ch) {
            notice.textContent='频道不存在，请刷新。';
            return;
        }
        const next = row.stage==='对比实验'?'复核':stages[stages.indexOf(row.stage)+1];
        const label = mode==='下一阶段' ? next : row.stage;
        const evidence = Object.keys(row.evidence).join('、') || '未绑定文件';
        const source = (names[row.channel]||row.channel) + ' · ' + row.stage;
        const refs = ('依据 '+source+' #'+(row.message??row.request)+'。复核意见：'+(row.note||'无')+
            '。证据：'+evidence+'。'+(row.changed.length ? '变动文件：'+row.changed.join('、')+'。' : '')+
            '原记录摘录：'+row.text.slice(0,600)).replaceAll('@','＠');
        let action = '请依据原任务和复核意见，针对缺口返工并列明修改前后的差异。';
        if (mode==='交接') action = '请将以下已复核的小问结论纳入总控计划，核对依赖和符号冲突，不重复求解。';
        if (mode==='下一阶段') action = '请进入'+next+'阶段，基于已复核结果开展本阶段工作。';
        if (mode==='接管') action = '请接管未完成任务。'+(failure.agent+' '+failure.reason).replaceAll('@','＠')+'。先查本轮文件与回报，并确认原进程已停止。仅将缺口派给一名能力匹配的在线成员。无人能执行时明确报告阻塞。';
        if (mode==='续办') action = '请核实原任务尚缺的回报，仅继续未完成的工作，避免重复派工。';
        const plotTag = mode!=='交接' && label==='绘图' && (row.plot_task || row.task_id);
        const plotHash = row.plot_hash || row.solver?.result_sha256;
        const bench = mode!=='交接' && label==='对比实验' && row.experiment_id;
        const audit = mode!=='交接' && label==='复核' && row.experiment_id && (row.audit_hash||row.comparison?.receipt_hash);
        const bound = mode!=='交接' && ((label==='求解' && row.task_id) || plotTag || bench || audit);
        const header = mode==='交接' ? '【分题交接】' : '【'+(bound?ch:names[ch]||ch)+' · '+label+'】';
        const python = mode!=='交接' && label==='求解' && (row.solver ||
            (mode==='下一阶段' && /^q[1-9][0-9]{0,2}$/.test(ch) && panel.querySelector('.mm-mode input').checked));
        const keep = bound ? '【编程手·'+row.task_id+'】请回读任务 #'+row.request+' 的输入与参数，保持不变。'+
            (row.run_args?'\n【运行参数】'+row.run_args.replaceAll('@','＠')+'\n':'') : '';
        const plot = plotTag ? '【编程手·'+plotTag+'】'+(plotHash?'【结果指纹·'+plotHash+'】':'')+
            '请使用 model_plot.publish，直接引用的结果列须用 match 按键核对。' : '';
        const experiment=bench?'【编程手·'+bench+'】请回读任务 #'+row.request+'，沿用原评分脚本与样本划分，运行已安装的 experiments.py。\n【实验参数】'+
            (row.experiment_args||'见原文').replaceAll('@','＠')+'\n':'';
        const auditTag=audit?'【编程手·'+row.experiment_id+'】【实验指纹·'+audit+'】请独立复核本次对比的评分、切分、成本和排名，勿覆盖实验文件。':'';
        input.value = '@'+window.modelTeam.leader+' '+header+plot+experiment+auditTag+(python?'【Python复现】'+keep+'请编程手按本问约定执行已安装的外部工具 solver.py（勿在项目里创建它）。':'')+action+' 最终汇总以【阶段汇总】开头。'+
            (ch==='general'?'':'文件名用 '+ch+'_ 前缀。')+'\n'+refs;
        input.dispatchEvent(new Event('input',{bubbles:true}));
        dirty=false;
        dialog.close();
        input.focus();
    }
    async function handoff(row,revision) {
        const usePython=panel.querySelector('.mm-mode input').checked;
        const res=await fetch('/api/model-board/handoff',{
            method:'POST',headers:{...headers,'Content-Type':'application/json'},
            body:JSON.stringify({uid:row.uid,revision,python:usePython})
        });
        const data=await res.json();
        if (!res.ok || !data.uid) throw Error(data.detail||'交接失败，请查看项目驾驶舱');
        selected=data.uid;
    }
    function showDeliveries(row) {
        const {deliveries=[], unplanned=[], manual_paths=[]}=row;
        if (!deliveries.length && !unplanned.length && !manual_paths.length) return;
        const box=create(detail,'div','','mb-delivery');
        if (deliveries.length) create(box,'b','交付核验 · 回报时的 SHA-256');
        for (const item of deliveries) {
            const record=create(box,'details','');
            const line=create(record,'summary',item.path+' · '+item.owner+' · ');
            create(line,'span',item.status,item.status==='一致'?'ok':'risk');
            create(record,'code',item.sha256 || '回报时未取得文件指纹');
        }
        if (deliveries.some(item=>item.status!=='一致')) create(box,'p','请恢复回报时的版本，或记录返工意见并重新派工。','risk');
        if (manual_paths.length) create(box,'p','需人工核验并填写依据　'+manual_paths.join('、'));
        if (unplanned.length) {
            const other=create(box,'details','');
            create(other,'summary','同期未声明的变动 · '+unplanned.length+' 个文件');
            create(other,'p','包含其他频道或外部编辑器可能产生的变动。请核对来源。','mb-muted');
            for (const path of unplanned) create(other,'div',path);
        }
    }
    function render() {
        dirty=false;
        nav.replaceChildren();
        detail.replaceChildren();
        if (!state.rows.length) {
            create(detail,'h3','还没有阶段记录');
            create(detail,'p','关闭后选择「审题」等阶段，补充说明并发送给总控。收到以【阶段汇总】开头的回复后，可在这里核对证据、确认或返工。');
            return;
        }
        const row = state.rows.find(r=>r.uid===selected) ||
            state.rows.find(r=>r.channel===focus?.ch && (!focus.stage||r.stage===focus.stage)) ||
            state.rows.find(r=>r.channel===focus?.ch) || state.rows[0];
        focus=null;
        selected=row.uid;
        const channels = [...new Set(state.rows.map(r=>r.channel))].sort();
        for (const ch of channels) {
            create(nav,'h4',names[ch]||ch);
            for (const stage of navStages) {
                const r=state.rows.find(x=>x.channel===ch && x.stage===stage);
                if (!r) continue;
                const btn=button(nav,r.stage,async ()=>{
                    if (dirty && !await window.mtConfirm('切换会丢弃未保存的复核意见，继续？')) return;
                    selected=r.uid;render();
                },r===row?'selected':'');
                chip(btn,r.status);
            }
        }
        const heading=create(detail,'h3',(names[row.channel]||row.channel)+' / '+row.stage+' ');
        chip(heading,row.status);
        create(detail,'p','任务 #'+row.request+'　已发言：'+(row.responses.join('、')||'暂无')+
            (row.reviewed?'　复核于 '+row.reviewed:''),'mb-muted');
        if (row.quality) {
            const quality=create(detail,'details','','mb-quality');
            create(quality,'summary','验收完整度　'+row.quality.score+' / 100');
            for(const [label,ok] of Object.entries(row.quality.checks)){
                create(quality,'p',(ok?'✓　':'○　')+label+'　'+(ok?'20':'0')+' 分');
            }
            for(const issue of row.quality.issues) {
                if (!row.deliveries?.some(item=>issue.includes(item.path))) create(detail,'p',issue,'risk');
            }
        }
        showDeliveries(row);
        const report=create(detail,'div',row.text||(row.managed?'请在项目驾驶舱查看任务进度和恢复操作。':'正在等候 '+(row.leader||window.modelTeam.leader)+' 的【阶段汇总】。如已中断，可生成续办草稿。'),'mb-report');
        window.typesetModelText(report);
        if (row.charts && !row.charts.length) create(detail,'p','暂无本轮图表，请等待编程手导出。','risk');
        for (const chart of row.charts || []) {
            const card=create(detail,'div','','mb-solver');
            create(card,'strong',chart.claim);
            create(card,'p',chart.note,'mb-muted');
            const v=chart.verification;
            if(chart.audit) create(card,'p',chart.audit_note,chart.audit);
            else if(!chart.changed.length) create(card,'p',v && Array.isArray(v.columns)
                ? '导出时已按键对照 '+v.source+' · '+v.rows+' 行 · '+v.columns.join('、')
                : '未逐行自动比对。请核查绘图表、单位及汇总口径。','mb-muted');
            if (chart.changed.length) {
                create(card,'p','需重绘或修复：'+chart.changed.join('、'),'risk');
                continue;
            }
            const img=create(card,'img','');
            img.alt=chart.claim;
            img.style.width='100%';
            const load=async gray=>{
                try {
                    const url='/api/model-preview/'+chart.name+(gray?'_grayscale':'')+'_preview.png';
                    const response=await fetch(url,{headers,cache:'no-store'});
                    if(!response.ok) throw Error();
                    const src=URL.createObjectURL(await response.blob());
                    img.onload=img.onerror=()=>URL.revokeObjectURL(src);
                    img.src=src;
                } catch { img.alt='预览加载失败，请检查 figures 文件夹'; }
            };
            const actions=create(card,'div','','mb-tools');
            button(actions,'彩色',()=>load(false));
            button(actions,'灰度',()=>load(true));
            create(actions,'span',chart.dpi+' dpi · '+chart.name,'mb-muted');
            load(false);
        }
        if (row.comparison) {
            const run=row.comparison;
            const card=create(detail,'div','','mb-solver');
            create(card,'strong',run.reason,run.ok?'ok':'risk');
            if(run.ok) {
                create(card,'p',run.plan.metric+' · '+(run.plan.direction==='min'?'越小越好':'越大越好')+
                    ' · 基线 '+run.plan.methods[0]+' · '+run.plan.repeats+' 组');
                for (const r of run.scores) create(card,'div',r.rank+'　'+r.method+'　'+Number(r.mean.toPrecision(6))+
                    ' '+run.unit+'　标准差 '+Number(r.sd.toPrecision(4))+'　'+r.seconds.toFixed(3)+' s');
                create(card,'small','耗时为中位数。确认时自动绑定 '+run.files.length+' 个文件，请核实切分、约束与预算。');
                if(run.plan.chart) {
                    const image=create(card,'img','');
                    image.style.width='100%';
                    image.alt='对比图';
                    fetch('/api/model-preview/compare_'+row.channel+'_preview.png',{headers,cache:'no-store'})
                        .then(res=>{if(!res.ok)throw Error();return res.blob();})
                        .then(blob=>{
                            const url=URL.createObjectURL(blob);
                            image.onload=image.onerror=()=>URL.revokeObjectURL(url);
                            image.src=url;
                        }).catch(()=>{image.alt='请检查项目 figures/ 对比图';});
                }
            }
        }
        if (row.solver) {
            const run = row.solver;
            const card = create(detail,'div','','mb-solver');
            create(card,'strong','编程手 · '+run.reason,run.ok?'ok':'risk');
            if(run.diagnostic) create(card,'p',run.diagnostic,'risk');
            for (const step of run.steps) create(card,'div',step.phase+'　退出码 '+step.code+'　'+step.seconds+' 秒');
            if (run.ok) {
                create(card,'div','结果 '+run.rows+' 行　种子 '+run.seed+'　确认时自动绑定 '+run.files.length+' 个文件');
                create(card,'code',run.command);
                for (const [name, metric] of Object.entries(run.metrics || {})) {
                    const bound = (metric.lower_bound === undefined ? '' : '，下限 '+metric.lower_bound)+
                        (metric.upper_bound === undefined ? '' : '，上限 '+metric.upper_bound);
                    create(card,'p',name+' = '+metric.value+' '+metric.unit+bound,'mb-muted');
                }
                create(card,'p','这是运行记录与文件一致性检查，数学正确性仍需人工复核。','mb-muted');
            }
        }
        if (row.changed.length) create(detail,'p','与复核时不同或已缺失：'+row.changed.join('、'),'risk');
        const tools = create(detail,'div','','mb-tools');
        if (row.contest) {
            button(tools,'竞赛进度',async ()=>{
                if(dirty&&!await window.mtConfirm('复核意见尚未保存，仍要离开？')) return;
                dialog.close();
                window.openContest();
            });
            if (!row.summary) {
                button(tools,'项目驾驶舱',()=>{
                    dialog.close();
                    document.getElementById('race-room')?.close();
                    if (!document.getElementById('co-room').open) document.getElementById('co-open').click();
                });
                return;
            }
        } else if (row.status==='已通过') {
            if (row.stage!==stages.at(-1)) button(tools,'下一阶段草稿',()=>draft(row,'下一阶段'));
            if (row.channel!=='general') button(tools,'交接到总控台',()=>draft(row,'交接'));
        } else if (row.managed && !row.summary) {
            button(tools,'项目驾驶舱',()=>{dialog.close();document.getElementById('co-open').click()});
            return;
        } else if (row.status==='进行中') button(tools,'续办草稿',()=>draft(row,'续办'));
        else if (row.status!=='待复核') button(tools,'返工草稿',()=>draft(row,'返工'));
        create(detail,'h4','绑定证据文件 · SHA-256');
        const bound=new Set((row.deliveries||[]).filter(item=>item.status==='一致').map(item=>item.path));
        const list = create(detail,'div','','mb-files');
        if (!state.files.length) create(list,'span','暂无可选文件');
        for (const path of state.files) {
            const label=create(list,'label','');
            const box=create(label,'input','');
            box.type='checkbox';
            box.value=path;
            box.checked=bound.has(path) || Object.hasOwn(row.evidence,path) || !!row.solver?.files.includes(path);
            if (bound.has(path)) {
                box.disabled=true;
                label.title='通过验收时自动绑定回报文件';
            }
            box.onchange=()=>dirty=true;
            label.append(path);
        }
        create(detail,'p','列出根目录、分题目录和六个标准目录第一层的常用文件。请自行核对内容，指纹仅用于检测文件变更。','mb-muted');
        const note=create(detail,'textarea','');
        note.placeholder=row.plot_task && row.charts?.some(c=>c.audit==='wait') ?
            '有图表待人工核对，请填写来源、变换过程和核算依据。' : '填写选择依据、复算偏差或需要返工的具体问题';
        note.value=row.note; note.maxLength=800; note.oninput=()=>dirty=true;
        const canHandoff=row.next_stage && row.summary && !row.quality.issues.length &&
            !state.rows.some(other=>other.channel===row.channel && other.started_at>row.started_at);
        if (row.contest) create(detail,'p',row.contest_auto?
            '竞赛自动推进已开启，验收后将派发新解锁的阶段。':'请在竞赛进度中启动后续阶段。','mb-muted');
        let auto;
        if (canHandoff && row.status!=='已通过') {
            const label=create(detail,'label','','mb-auto');
            auto=create(label,'input','');
            auto.type='checkbox';
            label.append('通过后自动交给总控，启动「'+row.next_stage+'」');
        }
        const decisions=create(detail,'div','','mb-tools');
        if (canHandoff && row.status==='已通过') {
            button(decisions,'交接并启动'+row.next_stage,async()=>{
                if (loading) return;
                if (dirty) {notice.textContent='请先保存修改后的复核意见。';return;}
                if (!await window.mtConfirm('按当前预算启动「'+row.next_stage+'」并唤醒总控？')) return;
                loading=true;
                try {await handoff(row,row.revision);}
                catch(err){notice.textContent=err.message;return;}
                finally {loading=false;}
                await refresh(true);
            });
        }
        const save=async decision=>{
            if (loading) return;
            const files=Array.from(list.querySelectorAll(':checked'),el=>el.value);
            const revision=row.revision;
            const startNext=decision==='通过' && auto?.checked;
            const question=row.contest_auto?'确认验收并派发新解锁的竞赛阶段？':startNext?'确认验收并按当前预算启动「'+row.next_stage+'」？':'确认已人工核验该阶段及所选文件？';
            const repeat=row.contest && row.status==='已通过';
            if (repeat && !await window.mtConfirm('更新这次验收会使依赖它的旧成果失效，相关阶段需要重新执行。继续？')) return;
            if (!repeat && decision==='通过' && !await window.mtConfirm(question)) return;
            let warning='';
            loading=true;
            try {
                const res=await fetch('/api/model-board',{method:'POST',headers:{...headers,'Content-Type':'application/json'},
                    body:JSON.stringify({uid:row.uid,summary:row.summary,revision,decision,files,note:note.value,versions:state.versions,contest_revision:row.contest_revision})});
                if (!res.ok) throw Error((await res.json()).detail||'保存失败');
                dirty=false;
                if (row.contest) {
                    const result=await res.json();
                    const notices=[];
                    if (result.started?.length) notices.push('已启动 '+result.started.join('、'));
                    if (result.warnings?.length) notices.push(...result.warnings);
                    warning=notices.join('。');
                }
                if (startNext) {
                    try {await handoff(row,revision+1);}
                    catch(err){warning='验收已保存。交接状态请核对驾驶舱。'+err.message;}
                }
            } catch (err) {notice.textContent=err.message;return;}
            finally { loading=false; }
            await refresh(true);
            if (warning) notice.textContent=warning;
        };
        if (row.summary && !row.deliveries?.some(item=>item.status!=='一致') && (!row.comparison || row.comparison.ok) && (!row.solver || row.solver.ok) && (!row.charts || (row.charts.length && row.charts.every(c=>!c.changed.length && c.audit!=='risk')))) button(decisions,'确认通过',()=>save('通过'),'approve');
        button(decisions,'记录返工意见',()=>save('返工'));
    }
    async function refresh(show=false,verify=false) {
        if (loading) { pendingOpen ||= show; return; }
        loading=true;
        try {
            const res=await fetch('/api/model-board'+(verify?'?verify=true':''),{headers,cache:'no-store'});
            if (!res.ok) throw Error();
            state=await res.json();
            window.dispatchEvent(new CustomEvent('modelBoardUpdated',{detail:state.rows}));
            badge();
            showRecovery();
            if (show) {
                notice.textContent='每问每阶段显示最新一轮。请核对证据后再验收。';
                render();
            }
        } catch {
            notice.textContent='无法读取复核记录，请用桌面菜单重新启动建模室。';
        } finally { loading=false; if(pendingOpen) {pendingOpen=false;refresh(true);} }
    }
    window.openModelBoard=(ch,stage)=>{
        selected=null;
        focus={ch,stage};
        nav.replaceChildren();
        detail.replaceChildren();
        recovery.replaceChildren();
        notice.textContent='正在读取最新复核记录…';
        dirty=false;
        dialog.showModal();
        refresh(true);
    };
    open.onclick=()=>window.openModelBoard(window.activeChannel,null);
    dialog.querySelector('#mb-refresh').onclick=async ()=>{
        if (!dirty || await window.mtConfirm('刷新会丢弃未保存的修改，继续？')) refresh(true,true);
    };
    dialog.querySelector('#mb-close').onclick=async ()=>{if(!dirty||await window.mtConfirm('放弃未保存的复核意见？')) dialog.close();};
    dialog.oncancel=e=>{e.preventDefault();dialog.querySelector('#mb-close').click();};
    dialog.querySelector('#mb-export').onclick=()=>{
        const a=document.createElement('a');
        const url=URL.createObjectURL(new Blob([JSON.stringify({exported:new Date().toISOString(),rows:state.rows},null,2)],{type:'application/json'}));
        a.href=url; a.download='建模复核记录.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    };
    new MutationObserver(badge).observe(document.getElementById('channel-tabs'),{childList:true});
    refresh();
    setInterval(()=>{if(!document.hidden&&!dialog.open)refresh();},12000);
})();
