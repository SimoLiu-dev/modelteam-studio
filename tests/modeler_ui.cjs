const {JSDOM}=require('../.venv/model-ui/node_modules/jsdom');
const assert=require('node:assert/strict');
const tick=()=>new Promise(resolve=>setTimeout(resolve,20));
(async()=>{
    const url=process.argv[2],html=await (await fetch(url)).text();
    const dom=new JSDOM(html,{url,runScripts:'outside-only'});
    const w=dom.window,d=w.document;
    try {
        w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
        w.HTMLDialogElement.prototype.close=function(){this.open=false;};
        w.activeChannel='q3';w.channelList=['general','q1','q2','q3'];
        w.switchChannel=q=>w.activeChannel=q;
        w.mtConfirm=async()=>true;
        w.__SESSION_TOKEN__=html.match(/window.__SESSION_TOKEN__="([a-f0-9]+)"/)[1];
        w.__MODEL_TEAM__=JSON.parse(html.match(/window.__MODEL_TEAM__=(\{[^<]+\});/)[1]);
        w.fetch=(path,options)=>fetch(new URL(path,url),options);
        for(const name of ['mathlib/katex.min','model','model-board','programmer','modeler']){
            const script=d.querySelector('script[src^="/static/'+name+'.js"]');
            w.eval(await (await fetch(script.src)).text());
        }
        const get=id=>d.getElementById('md-'+id);
        const wait=async()=>{
            for(let i=0;i<300;i++){
                await tick();
                if(get('room').getAttribute('aria-busy')==='false')return;
            }
            throw Error('timeout '+get('status').textContent);
        };
        const fill=(el,value)=>{
            el.value=value;el.dispatchEvent(new w.Event('input',{bubbles:true}));
        };
        await wait();
        assert.ok(get('room').open);
        const parallel=process.argv[3]==='parallel';
        if(parallel||process.argv[3]==='debate'){
            get('question').value='q1';
            get('question').dispatchEvent(new w.Event('change'));await wait();
            get('files').querySelector('input').click();
            for(const [k,v] of Object.entries({goal:'预测每日需求',constraints:'预测非负',output:'逐日预测表',
                    family:'forecast',baseline:'last',metric:'mae',validation:'固定 14 天滚动窗口'}))fill(get(k),v);
            get('save').click();await wait();
            d.querySelector('[data-page="3"]').click();await wait();
            get('repeats').value='2';
            if(parallel){
                assert.ok(get('parallel')&&!get('parallel').disabled,'Missing parallel solver choice');
                get('parallel').click();
                assert.equal(get('top').value,'2');
            }
            get('debate-start').click();await wait();
            assert.match(get('debate-status').textContent,/独立提案|交叉评估/);
            for(let i=0;i<4500&&!get('debate-status').textContent.includes('已验证');i++)await tick();
            assert.match(get('debate-status').textContent,/已验证/);
            assert.ok(get('debate-plans').textContent.includes('总分 / '+(w.modelTeam.members.length-1)*25));
            assert.match(get('debate-run').textContent,/seasonal/);
            assert.match(get('debate-run').textContent,/复跑、复评一致/);
            if(parallel){
                assert.match(get('debate-run').textContent,/主指标领先.*seasonal/);
                assert.match(get('debate-run').textContent,/moving/);
                assert.equal(get('debate-run').querySelectorAll('[data-route]').length,3);
            }
            get('close').click();await tick();
            w.activeChannel='q1';
            d.getElementById('pg-open').click();
            for(let i=0;i<250&&d.getElementById('pg-debate').hidden;i++)await tick();
            assert.match(d.getElementById('pg-debate').textContent,/已验证/);
            if(parallel)assert.match(d.getElementById('pg-debate').textContent,/主指标领先.*seasonal/);
            d.querySelector('#pg-debate button').click();await wait();
            assert.ok(!get('debate').hidden);
            console.log('OK: Model debate screen, verified metrics and programmer link');
            return;
        }
        assert.equal(get('question').value,'q3');
        const path=get('files').querySelector('input');
        assert.ok(path,get('status').textContent);
        path.click();
        fill(get('problem'),'问题三：预测下一周每日需求。要求非负。给出预测表。\n问题二：根据第三问优化库存。');
        get('analyze').click();await wait();
        get('parts').querySelector('button').click();await wait();
        assert.match(get('goal').value,/预测/);
        get('next').click();await wait();
        get('rec').querySelector('button').click();
        get('options').querySelector('button').click();
        assert.equal(get('family').value,'forecast');
        fill(get('assumptions'),'同一周期需求接近');
        fill(get('reason'),'检查周周期');
        fill(get('validation'),'时间滚动');
        fill(get('equation'),'y_t=y_{t-7}');
        assert.ok(get('preview').querySelector('.katex'));
        get('add').click();
        const inputs=get('symbols').querySelectorAll('input');
        ['y_t','需求 @test','件'].forEach((s,i)=>fill(inputs[i],s));
        get('save').click();await wait();
        get('next').click();await wait();
        assert.ok(get('transfer').disabled);
        fill(get('note'),'独立核对时间切分与单位');
        d.querySelector('[data-decision="通过"]').click();await wait();
        assert.equal(get('transfer').disabled,false,get('issues').textContent+get('status').textContent);
        get('transfer').click();await wait();
        assert.ok(d.getElementById('pg').open,get('status').textContent);
        assert.equal(d.querySelector('#pg select').value,'q3');
        assert.equal(d.getElementById('pg-methods').value,'last moving');
        assert.match(d.getElementById('pg-goal').value,/需求 @test/);
        d.getElementById('pg-exit').click();await tick();
        get('open').click();await wait();
        assert.ok(!get('transfer').disabled);
        fill(get('equation'),'\\unknownCommand{1}');
        assert.equal(get('transfer').disabled,true);
        assert.match(get('preview').textContent,/语法/);
        fill(get('equation'),'y_t=y_{t-7}');
        get('save').click();await wait();
        d.querySelector('[data-page="2"]').click();await wait();
        if(process.argv[3]==='review'){
            get('begin').click();await wait();
            assert.ok(!get('stop').hidden,get('status').textContent);
            assert.ok(get('transfer').disabled);
            for(let i=0;i<1200&&get('adopt').hidden;i++)await tick();
            assert.ok(!get('adopt').hidden,get('progress').textContent+get('status').textContent);
            const lead=w.modelTeam.leader;
            assert.ok(get('history').textContent.includes((lead==='claude'?'Claude':lead)+' 汇总'));
            assert.match(get('history').textContent,/R1-1/);
            assert.match(get('history').textContent,/已解决/);
            assert.match(get('ledger').textContent,/已解决 1 \/ 1/);
            assert.match(get('ledger').textContent,/首窗至少包含七天/);
            assert.equal(get('ledger').querySelectorAll('details small').length,Math.min(2,w.modelTeam.members.length-1));
            assert.match(get('history').textContent,/首窗至少七天/);
            assert.equal(get('validation').value,'时间滚动');
            assert.ok(d.querySelector('[data-decision="通过"]').disabled);
            get('adopt').click();await wait();
            assert.match(get('validation').value,/首窗至少七天/);
            assert.ok(get('transfer').disabled);
            fill(get('note'),'已核对首窗和时间顺序');
            d.querySelector('[data-decision="通过"]').click();await wait();
            assert.ok(!get('transfer').disabled);
        }
        get('draft').click();await tick();
        assert.ok(d.getElementById('input').value.startsWith('@'+w.modelTeam.leader+' 【q3 · 复核】'));
        assert.ok(!d.getElementById('input').value.includes('@test'));
        get('open').click();await wait();
        get('parts').querySelectorAll('button')[1].click();await wait();
        assert.equal(get('question').value,'q2');
        assert.match(get('goal').value,/库存/);
        assert.equal(get('symbols').children.length,0);
        if(process.argv[3]==='review'){
            get('question').value='q3';
            get('question').dispatchEvent(new w.Event('change'));await wait();
            d.querySelector('[data-page="2"]').click();await wait();
            get('begin').click();await wait();
            assert.equal(d.querySelectorAll('[data-retry]').length,w.modelTeam.members.length-1,get('status').textContent);
            get('pause').click();await wait();
            assert.ok(!get('resume').hidden,get('status').textContent);
            get('close').click();await wait();get('open').click();await wait();
            d.querySelector('[data-page="2"]').click();await wait();
            assert.match(get('progress').textContent,/已暂停/);
            get('resume').click();await wait();
            assert.ok(!get('pause').hidden,get('status').textContent);
            const version=get('version').textContent;
            d.querySelector('[data-retry]').click();await wait();
            assert.notEqual(version,get('version').textContent,get('status').textContent);
            get('stop').click();await wait();
            assert.match(get('progress').textContent,/已停止/);
            assert.ok(get('transfer').disabled);
        }
        console.log('OK: modeler launch, prompts, KaTeX, approval and programmer handoff');
    }finally{w.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
