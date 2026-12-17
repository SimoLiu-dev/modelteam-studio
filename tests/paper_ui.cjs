const {JSDOM}=require('../.venv/model-ui/node_modules/jsdom');
const assert=require('node:assert/strict');
(async()=>{
    const url=process.argv[2],html=await (await fetch(url)).text();
    const dom=new JSDOM(html,{url,runScripts:'outside-only'});
    const w=dom.window,d=w.document;
    try{
        w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
        w.HTMLDialogElement.prototype.close=function(){this.open=false;};
        w.__SESSION_TOKEN__=html.match(/window.__SESSION_TOKEN__="([a-f0-9]+)"/)[1];
        w.__MODEL_TEAM__=JSON.parse(html.match(/window.__MODEL_TEAM__=(\{[^<]+\});/)[1]);
        w.fetch=(path,opts)=>fetch(new URL(path,url),opts);
        w.activeChannel='q1';
        const $=id=>d.getElementById('pw-'+id);
        const wait=async()=>{
            for(let i=0;i<400;i++){
                await new Promise(done=>setTimeout(done,20));
                if(!d.querySelector('.pw-body').inert)return;
            }
            throw Error($('state').textContent);
        };
        for(const name of ['model','model-board','paper']){
            const src=d.querySelector('script[src^="/static/'+name+'.js"]').src;
            w.eval(await (await fetch(src)).text());
        }
        await wait();
        assert.ok(d.getElementById('pw').open);
        d.querySelector('[data-key="methods"]').click();
        const card=Array.from($('items').querySelectorAll('button')).find(b=>b.textContent.includes('seasonal'));
        assert.ok(card,$('items').textContent);
        card.click();
        assert.match($('input').value,/\[\[q1:seasonal/);
        $('save').click();await wait();
        assert.match($('state').textContent,/已保存/);
        $('read').click();await wait();
        assert.match($('preview').textContent,/2\.9714286 ±/);
        $('review').click();await wait();
        assert.ok(d.getElementById('input').value.startsWith('@'+w.modelTeam.leader+' 【q1 · 论文】'));
        console.log('OK: paper editor, linked experiment, save, preview and review draft');
    }finally{w.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
