// Run against the isolated test server created by programmer_smoke.py.
const {JSDOM} = require('../.venv/model-ui/node_modules/jsdom');
const assert = require('node:assert/strict');
const url = process.argv[2];
const verify = process.argv[3] === 'verify';
const dispatchPlot = process.argv[3] === 'plot';
const tick = () => new Promise(resolve=>setTimeout(resolve,20));
(async()=>{
    const html = await (await fetch(url)).text();
    const dom = new JSDOM(html,{runScripts:'outside-only',url});
    const w = dom.window, d=w.document;
    try {
        w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
        w.HTMLDialogElement.prototype.close=function(){this.open=false;};
        w.activeChannel='general';
        w.channelList=['general','q1','q2'];
        w.switchChannel=q=>w.activeChannel=q;
        w.mtConfirm=async()=>true;
        w.__SESSION_TOKEN__=html.match(/window.__SESSION_TOKEN__="([a-f0-9]+)"/)[1];
        w.__MODEL_TEAM__=JSON.parse(html.match(/window.__MODEL_TEAM__=(\{[^<]+\});/)[1]);
        w.fetch=(path,options)=>fetch(new URL(path,url),options);
        for (const name of ['model','model-board','programmer']) {
            const src=d.querySelector('script[src^="/static/'+name+'.js"]').src;
            w.eval(await (await fetch(src)).text());
        }
        const get=id=>d.getElementById('pg-'+id);
        const modal=d.getElementById('pg');
        const ready=async()=>{
            for(let i=0;i<200;i++) {
                await tick();
                if (!get('exit').disabled && modal.open) return;
            }
            throw Error('dialog did not load');
        };
        d.getElementById('channel-tabs').append(d.createElement('button'));
        await ready();
        assert.equal(d.querySelector('#pg select').value,'q1');
        const solve=d.querySelector('#pg [data-task="求解"]');
        const plot=d.querySelector('#pg [data-task="绘图"]');
        if(process.argv[3]==='experiment') {
            const lab=get('research');
            const waitLab=async find=>{
                for(let i=0;i<300;i++){const el=find();if(el)return el;await tick();}
                throw Error('Research panel timeout: '+lab.textContent.slice(-400));
            };
            const control=label=>waitLab(()=>[...lab.querySelectorAll('button')].find(b=>b.textContent===label));
            lab.open=true;
            (await control('检查全部记录')).click();
            await waitLab(()=>lab.textContent.includes('56 → 56 行'));
            const select=[...lab.querySelectorAll('select')].find(s=>s.querySelector('[value="arena"]'));
            select.value='arena';select.dispatchEvent(new w.Event('change'));
            (await control('预览实验计划')).click();
            (await control('运行本地实验')).click();
            await waitLab(()=>lab.textContent.includes('留出 RMSE'));
            assert.ok(lab.textContent.includes('基线 MAE'));
            lab.open=false;
            get('goal').value='时间序列预测，检查周周期。';
            get('goal').dispatchEvent(new w.Event('input',{bubbles:true}));
            get('files').querySelector('input').click();
            get('multi').click();await ready();
            assert.equal(get('family').value,'forecast');
            assert.equal(get('methods').value,'last moving trend');
            get('methods').value+=' seasonal';
            get('repeats').value='5';
            get('fix').click();
            get('save').click();await ready();
            assert.match(get('budget').textContent,/20 次求解/);
            assert.match(get('command').textContent,/experiments.py.*--fix/);
            get('single').click();await ready();
            assert.equal(get('regular').hidden,false);
            get('save').click();await ready();
            const channel=d.querySelector('#pg select');
            channel.value='q2';channel.dispatchEvent(new w.Event('change'));await ready();
            channel.value='q1';channel.dispatchEvent(new w.Event('change'));await ready();
            assert.equal(get('regular').hidden,false);
            get('multi').click();await ready();
            assert.equal(get('methods').value,'last moving trend seasonal');
            assert.equal(get('repeats').value,'5');
            get('save').click();await ready();
            channel.value='q2';channel.dispatchEvent(new w.Event('change'));await ready();
            get('files').querySelector('input').click();
            get('goal').value='时间预测';
            get('multi').click();await ready();
            const form=get('starter');
            assert.ok(form.querySelector('details'));
            const selectors=form.querySelectorAll('select');
            selectors[0].value='demand';selectors[1].value='day';
            const unit=form.querySelector('input[type=text]');
            unit.value='件';unit.dispatchEvent(new w.Event('input',{bubbles:true}));
            assert.match(form.querySelector('code').textContent,/starter.py.*--target=demand.*--feature=day/);
            const study=form.querySelectorAll('details')[1];
            const [y,x]=study.querySelectorAll('select');
            y.value='demand';x.value='day';
            const [scale,grid]=study.querySelectorAll('input[type=text]');
            scale.value='件';
            grid.value='1 1';grid.dispatchEvent(new w.Event('input',{bubbles:true}));
            assert.equal(study.querySelector('button').disabled,true);
            grid.value='0.1，1 10';grid.dispatchEvent(new w.Event('input',{bubbles:true}));
            assert.match(study.querySelector('code').textContent,/study.py.*--target=demand.*--feature=day.*--grid' '0.1' '1' '10'/);
            channel.value='q1';channel.dispatchEvent(new w.Event('change'));await ready();
            get('fix').click();
            d.querySelector('[data-task="对比实验"]').click();
            for(let i=0;i<200 && modal.open;i++) await tick();
            const draft=d.getElementById('input').value;
            assert.match(draft,new RegExp('^@'+w.modelTeam.leader+' 【q1 · 对比实验】【编程手·[a-f0-9]{20}】'));
            assert.match(draft,/自动调试/);
            console.log(JSON.stringify({draft}));
        } else if(process.argv[3]==='ranking') {
            assert.equal(get('fix').checked,false);
            assert.equal(get('experiment').hidden,false);
            assert.equal(get('ranking').querySelectorAll('tr').length,5);
            assert.match(get('ranking').textContent,/样本键与表头/);
            assert.match(get('ranking').textContent,/70 条记录，跨轮去重后有 18 个样本键/);
            assert.match(get('ranking').querySelector('tr[data-rank="best"]').textContent,/seasonal/);
            get('board').click();
            for(let i=0;i<100 && !d.querySelector('.mb-solver');i++) await tick();
            assert.match(d.querySelector('.mb-solver').textContent,/seasonal/);
            assert.match(d.querySelector('#mm-board nav').textContent,/对比实验/);
            assert.equal(d.querySelector('#mm-board .approve'),null);
            console.log('OK: paired summary, preferred method, board and review gate');
        } else if (dispatchPlot) {
            plot.click();
            for(let i=0;i<200 && modal.open;i++) await tick();
            const draft=d.getElementById('input').value;
            assert.match(draft,/【结果指纹·[a-f0-9]{64}】/);
            console.log(JSON.stringify({draft}));
        } else if (!verify) {
            get('goal').value='核验 13 组输入的根数。@deepseek';
            get('files').querySelector('input').click();
            get('save').click();await ready();
            assert.match(get('status').textContent,/已保存/);
            assert.match(get('command').textContent,/inputs\/cases.csv/);
            assert.match(get('profiles').textContent,/抽查前 13 条记录/);
            assert.match(get('profiles').textContent,/expected/);
            let clipboard;
            Object.defineProperty(w.navigator,'clipboard',{value:{writeText:async text=>{clipboard=text;}}});
            get('copy').click();await tick();
            assert.equal(clipboard,get('command').textContent);
            const select=d.querySelector('#pg select');
            select.value='q2';select.dispatchEvent(new w.Event('change'));await ready();
            assert.equal(get('goal').value,'');
            select.value='q1';select.dispatchEvent(new w.Event('change'));await ready();
            assert.match(get('goal').value,/13/);
            plot.click();await ready();
            assert.match(get('status').textContent,/先完成/);
            const input = d.getElementById('input');
            input.value='existing'; w.mtConfirm=async()=>false;
            solve.click();await ready();
            assert.equal(input.value,'existing');
            w.mtConfirm=async()=>true;
            solve.click();
            for(let i=0;i<200 && modal.open;i++) await tick();
            assert.equal(w.activeChannel,'q1');
            assert.match(input.value,new RegExp('^@'+w.modelTeam.leader+' 【q1 · 求解】【Python复现】【编程手·[a-f0-9]{20}】'));
            assert.doesNotMatch(input.value,/@deepseek/);
            console.log(JSON.stringify({draft:input.value}));
        } else {
            assert.match(get('run').textContent,/13 行结果/);
            assert.match(get('run').textContent,/CSV 指纹一致/);
            assert.match(get('figures').textContent,/复算 12 行/);
            assert.match(get('figures').textContent,/覆盖 12\/13 个结果键/);
            get('exit').click();await tick();
            assert.equal(modal.open,false);
            get('open').click();await ready();
            plot.click();
            for(let i=0;i<200 && modal.open;i++) await tick();
            assert.match(d.getElementById('input').value,/q1 · 绘图.*model_plot.publish/);
            assert.match(d.getElementById('input').value,/【结果指纹·[a-f0-9]{64}】/);
            console.log('OK: actual room UI, 13 rows replayed, 12 chart values checked, plot draft');
        }
    } finally {dom.window.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
