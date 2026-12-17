const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require('../.venv/model-ui/node_modules/jsdom');
const dom=new JSDOM('<section id="model-panel"><strong>工作台</strong></section>',{runScripts:'outside-only'});
const w=dom.window,d=w.document;
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(){this.open=false};
w.confirm=()=>true;
let action;
const tick=()=>new Promise(resolve=>setTimeout(resolve,20));
const limits={turns:12,minutes:60,retries:1};
const team={leader:'codex-1',members:['codex-1','codex-2']};
const task={stage:'建模',channel:'q1',state:'运行中',phase:'执行',uid:'test',used:2,updated:45,
    steps:[{agent:'codex-2',status:'执行中',reason:''}],leader:team.leader,limits,deadline:Date.now()/1000+1200,
    request:'<img src=x onerror=alert(1)>',reports:[],blocked:[],summary:''};
w.fetch=async(url,opts)=>{
    assert.equal(url,'/api/cooperation');
    if(opts.method==='POST')action=JSON.parse(opts.body);
    return {ok:true,json:async()=>({tasks:[task],team,limits,seats:{},stages:[task]})};
};
(async()=>{
    w.eval(fs.readFileSync('static/cooperation.js','utf8'));
    d.getElementById('co-open').click();await tick();
    const room=d.getElementById('co-room');
    assert.ok(room.open);
    assert.match(room.textContent,/codex-2/);
    assert.ok(!room.querySelector('img'));
    assert.match(d.getElementById('co-tasks').textContent,/等待席位上线.*codex-2/);
    assert.equal(d.querySelector('#co-metrics>div:nth-child(3) strong').textContent,'1');
    room.querySelector('[data-action="pause"]').click();await tick();
    assert.equal(action.uid,'test');
    assert.equal(action.updated,45);
    assert.equal(action.action,'pause');
    task.phase='汇总';
    task.steps=[{agent:'codex-1',status:'失败',reason:'额度不足'}];
    d.getElementById('co-refresh').click();await tick();
    room.querySelector('[data-action="takeover"]').click();await tick();
    assert.equal(action.action,'takeover');
    assert.equal(action.agent,'codex-2');
    console.log('OK: dashboard rendering, untrusted text, revision-bound pause, summary takeover');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>w.close());
