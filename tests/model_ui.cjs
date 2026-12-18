// Run from AgentChattr after installing jsdom under .venv/model-ui.
const { JSDOM } = require('../.venv/model-ui/node_modules/jsdom');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const read = f => fs.readFileSync('static/'+f,'utf8');
const dom = new JSDOM(read('index.html'),{runScripts:'outside-only', url:'http://127.0.0.1/'});
const w = dom.window, d = w.document;
let openCalls=0;
w.fetch = async (url) => {
    const target=String(url);
    if(target.includes('/api/model-inventory')) return {ok:true,json:async()=>({inputs:3,src:null})};
    if(target.includes('/api/model-board')) return {ok:true,json:async()=>({rows:[]})};
    if(target.includes('/api/open-path')) {
        openCalls++;
        return {ok:false,json:async()=>({error:'仅允许打开当前项目或附件目录'})};
    }
    return {ok:true,json:async()=>({})};
};
w.eval(read('mathlib/katex.min.js'));
w.eval(read('vendor/marked-17.0.6.js'));
w.eval(read('vendor/dompurify-3.5.1.js'));
w.eval(read('model.js'));
const chat = read('chat.js');
const render = w.eval('(()=>{const colorMentions=x=>x,linkifyPaths=x=>x,linkifyUrls=x=>x;'+
    chat.slice(chat.indexOf('function renderMarkdown'), chat.indexOf('function linkifyUrls'))+';return renderMarkdown})()');
const el = d.createElement('div');
el.innerHTML = render('参数 $\\theta + \\nu$，约束 $$\\sum_i x_i \\le 5$$ 和 ' + String.fromCharCode(96) + '$x$' + String.fromCharCode(96));
assert.equal(el.querySelectorAll('.katex').length,2);
assert.equal(el.querySelector('code').textContent,'$x$');
assert.ok(el.textContent.includes('θ'));
assert.equal(el.querySelectorAll('.katex-display').length,1);
el.innerHTML = render('$\\badcommand$');
assert.equal(el.textContent,'$\\badcommand$');
const btns = d.querySelectorAll('#model-panel .mm-actions button');
assert.equal(btns.length,7);
const card = d.getElementById('mm-task-card');
assert.ok(card, 'task card dialog exists');
const input = d.getElementById('input');
const fillFromCard = i => { btns[i].click(); card.querySelector('[data-act="fill"]').click(); };
w.activeChannel = 'q2';
btns[0].click();
// 点任务阶段先弹出任务卡，不再把整段指令直接倒进输入框
assert.equal(input.value,'');
assert.ok(card.open);
assert.equal(card.querySelector('#mm-tc-title').textContent,'审题');
assert.equal(card.querySelector('#mm-tc-scope').textContent,'第 2 问');
assert.equal(card.querySelector('#mm-tc-note').hidden,true);
assert.match(card.querySelector('#mm-tc-command').textContent,/^@claude .*第 2 问.*q2_/);
card.querySelector('[data-act="fill"]').click();
assert.equal(card.open,false);
assert.match(input.value,/^@claude .*第 2 问.*q2_/);
const before=input.value;
const welcome = d.querySelector('.mm-welcome');
assert.ok(!d.getElementById('messages').contains(welcome));
const startProblem=welcome.querySelector('#mm-start-problem');
const startSend=welcome.querySelector('#mm-start-send');
const startError=welcome.querySelector('#mm-start-error');
const startExample=welcome.querySelector('#mm-start-example');
const startDraft=welcome.querySelector('#mm-start-draft');
const startOpen=welcome.querySelector('#mm-start-open');
assert.ok(startProblem && startSend && startError && startDraft);
let startSent=0;
w.sendMessage=()=>{startSent++;};
input.value=before;
// 空输入：不发送，就地显示提示，焦点回到开始页输入框
startSend.click();
assert.equal(startSent,0);
assert.equal(input.value,before);
assert.equal(startError.hidden,false);
assert.equal(d.activeElement,startProblem);
// 看示例：填入题目，但不会发送，也不改聊天输入框
startExample.click();
assert.match(startProblem.value,/负荷预测/);
assert.equal(input.value,before);
assert.equal(startSent,0);
// 有内容：写入聊天输入框并发送一次
startProblem.value='题目：预测未来 14 天的电力负荷。\n说明数据清洗与验证方式。';
startProblem.dispatchEvent(new w.Event('input',{bubbles:true}));
assert.equal(startError.hidden,true);
startSend.click();
assert.equal(startSent,1);
assert.equal(input.value,'题目：预测未来 14 天的电力负荷。\n说明数据清洗与验证方式。');
assert.equal(startProblem.value,'');
// 生成审题草稿文字链接：仍打开任务卡，不改输入框
input.value=before;
startProblem.value='';
startDraft.click();
assert.equal(input.value,before);
assert.ok(card.open);
assert.equal(card.querySelector('#mm-tc-title').textContent,'审题');
card.querySelector('[data-act="cancel"]').click();
assert.equal(card.open,false);
const modeler = d.createElement('button');
modeler.id='md-open';
d.body.append(modeler);
let opened=false;
modeler.onclick=()=>{opened=true;};
startOpen.click();
assert.ok(opened);
assert.equal(input.value,before);
// 输入框已有草稿时，任务卡会提示发送将替换草稿；取消不改动草稿
input.value=before;
btns[1].click();
assert.ok(card.open);
assert.equal(card.querySelector('#mm-tc-note').hidden,false);
card.querySelector('[data-act="cancel"]').click();
assert.equal(card.open,false);
assert.equal(input.value,before);
// 直接发送：填入指令并调用 sendMessage
let sent=0;
w.sendMessage=()=>{sent++;};
btns[2].click();
card.querySelector('[data-act="send"]').click();
assert.equal(sent,1);
assert.equal(card.open,false);
assert.match(input.value,/【Python复现】.*q2_solve\.py.*q2_check\.py/);
fillFromCard(2);
assert.match(input.value,/【Python复现】/);
d.querySelector('.mm-mode input').checked=false;
fillFromCard(2);
assert.doesNotMatch(input.value,/【Python复现】/);
d.querySelector('.mm-mode input').checked=true;
w.activeChannel='general';
fillFromCard(2);
assert.doesNotMatch(input.value,/【Python复现】/);
fillFromCard(3);
assert.match(input.value,/绘图.*model_plot\.publish/);
(async () => {
    try {
        await new Promise(resolve => setTimeout(resolve, 20));
        const cells = [...d.querySelectorAll('#model-panel .mm-count')];
        assert.equal(cells.length, 6);
        assert.equal(cells[0].querySelector('b').textContent, '3');
        assert.equal(cells[1].querySelector('b').textContent, '—');
        assert.equal(cells[1].querySelector('span').textContent, '代码');
        d.getElementById('mm-open-folder').click();
        await new Promise(resolve => setTimeout(resolve, 20));
        assert.equal(openCalls, 1);
        assert.match(d.getElementById('mm-files-state').textContent, /仅允许打开/);
        dom.window.close();
        console.log('OK: KaTeX, invalid TeX, inline code, task card, start page, 7 drafts, file counts');
    } catch (error) {
        console.error(error);
        process.exitCode = 1;
    }
})();
