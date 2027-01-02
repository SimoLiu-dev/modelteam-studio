"""Exercise live workbenches in a fresh local room without connecting an agent.

Run from the repository root with .venv/Scripts/python.exe tests/workbench_browser.py OUT.
Set CHROME_PATH to override the Chrome/Chromium executable.
Pass --narrow to run the Playwright regressions at 390px and 125% zoom, or
--channel-touch to run just the Playwright channel editor regression.
For that mode, copy tests/package*.json to .venv/model-ui and run
npm ci --prefix .venv/model-ui --ignore-scripts, as in the Windows workflow.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager, ExitStack
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_room
import team_roles


def wait_for(read):
    for _ in range(100):
        try:
            value = read()
            if value:
                return value
        except (OSError, IndexError):
            pass
        time.sleep(.1)
    raise TimeoutError(str(read))


def stop(process):
    process.terminate()
    process.wait(timeout=12)


def exercise(ws, url, out, project):
    errors = []
    failures = []

    def c(method, **params):
        ws.send(json.dumps(dict(id=1, method=method, params=params)))
        while True:
            reply = json.loads(ws.recv(timeout=12))
            if reply.get("id") == 1:
                return reply["result"]
            if reply.get("method") == "Runtime.exceptionThrown":
                errors.append(str(reply["params"]["exceptionDetails"])[:400])

    def js(expression):
        data = c("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        assert "exceptionDetails" not in data, str(data)[:400]
        return data["result"].get("value")

    def click(selector):
        js(f"document.querySelector({json.dumps(selector)}).click()")

    def tap(selector, edge=False):
        point = js("""(() => {
            const target=document.querySelector(%s), rect=target.getBoundingClientRect();
            const x=rect.left+(%s ? 4 : rect.width/2);
            const y=rect.top+(%s ? rect.height-4 : rect.height/2);
            return target.contains(document.elementFromPoint(x,y)) ? {x,y} : null;
        })()""" % (json.dumps(selector), json.dumps(edge), json.dumps(edge)))
        assert point, selector
        c("Input.dispatchTouchEvent",type="touchStart",touchPoints=[point])
        c("Input.dispatchTouchEvent",type="touchEnd",touchPoints=[])

    def wait(expr):
        try:
            wait_for(lambda: js(expr))
        except TimeoutError as e:
            raise AssertionError((expr, errors)) from e

    def fill(selector, value):
        js("""(() => {
            const field=document.querySelector(%s);
            field.value=%s;
            field.dispatchEvent(new Event('input',{bubbles:true}));
        })()""" % (json.dumps(selector), json.dumps(value)))

    def press(key, code, number, modifiers=0):
        for kind in ('keyDown', 'keyUp'):
            c('Input.dispatchKeyEvent', type=kind, key=key, code=code,
              windowsVirtualKeyCode=number, modifiers=modifiers)

    def shot(name, selector):
        time.sleep(.33)
        metrics = js("""(() => {
            const root=document.querySelector(%s), b=root.getBoundingClientRect();
            const inside=b.width>0 && b.left>=-2 && b.top>=-2 && b.right<=innerWidth+2 && b.bottom<=innerHeight+2;
            const overflow=[root,...root.querySelectorAll('header,footer,.race-content,.pw-body,.pg-grid,.co-body,.mb-body,#md-body,.mm-start-editor')]
                .filter(el=>el.offsetWidth && el.scrollWidth>el.clientWidth+3)
                .map(el=>[el.id||el.className||el.tagName,el.scrollWidth-el.clientWidth]);
            const heading=document.querySelector('.mm-start h2').getBoundingClientRect();
            const timeline=document.querySelector('#timeline').getBoundingClientRect();
            const visible=heading.height>0 && heading.top>=timeline.top-1 && heading.bottom<=timeline.bottom+1;
            // A stale id selector can silently override the tone even with the right class.
            const chip=root.querySelector('header .mt-chip');
            if(chip && chip.textContent) {
                const probe=document.createElement('span');
                probe.className=chip.className;
                document.body.append(probe);
                if(!chip.offsetWidth || getComputedStyle(chip).color!==getComputedStyle(probe).color)
                    overflow.push(['incorrect status style',chip.id,chip.className]);
                probe.remove();
            }
            return {inside,overflow,visible};
        })()""" % json.dumps(selector))
        target = out / f"{width}-{theme}-{name}.png"
        target.write_bytes(base64.b64decode(c("Page.captureScreenshot", format="png")["data"]))
        if not metrics["inside"] or metrics["overflow"] or (name.startswith("start") and not metrics["visible"]):
            failures.append((target.name, metrics))

    c("Runtime.enable")
    c("Page.navigate", url=url)
    wait("!!document.querySelector('.mt-onboarding-tip [data-skip]')")
    click(".mt-onboarding-tip [data-skip]")
    assert js("localStorage.getItem('mt-onboarded')==='1'")
    press('k', 'KeyK', 75, modifiers=2)
    wait("!!document.querySelector('#mt-palette[open]')")
    js("document.getElementById('mt-palette').close()")
    theme = "light"
    js("window.mtSetTheme('light')")
    wait("!!document.querySelector('.mm-start h2')?.offsetHeight")
    for width,height,zoom in ((1536,960,100),(390,844,100),(390,844,125)):
        c("Emulation.setDeviceMetricsOverride",width=width,height=height,deviceScaleFactor=1,mobile=False)
        js(f"document.querySelector('#setting-zoom').value='{zoom}';document.querySelector('#setting-zoom').dispatchEvent(new Event('change'))")
        js("document.querySelector('#timeline').scrollTo({top:0,behavior:'instant'})")
        columns=js("document.querySelector('.mm-start-intro').getBoundingClientRect().right<=document.querySelector('.mm-start-editor').getBoundingClientRect().left")
        assert columns == (width==1536), (width,zoom)
        shot(f"start-{zoom}","#timeline")

    # Use the real touch hit-test near the edge of the edit button, away from its glyph.
    c("Emulation.setTouchEmulationEnabled",enabled=True,maxTouchPoints=1)
    tab = '#channel-tabs .channel-tab[data-channel="q3"]'
    edit = '#channel-actions-q3 .ch-edit-btn'
    delete = '#channel-actions-q3 .ch-delete-btn'
    js(f"document.querySelector({json.dumps(tab)}).scrollIntoView({{inline:'nearest',block:'nearest'}})")
    tap(tab)
    wait("window.activeChannel==='q3'")
    tap(tab)
    wait("document.querySelector('#channel-actions-q3').offsetWidth>0")
    targets = js("""Array.from(document.querySelectorAll('#channel-actions-q3 button'), button=>{
        const box=button.getBoundingClientRect(), rail=document.querySelector('#channel-tabs').getBoundingClientRect();
        return {width:button.offsetWidth,height:button.offsetHeight,scaled:box.width,
                visible:box.left>=rail.left-1 && box.right<=rail.right+1};
    })""")
    assert len(targets)==2 and all(t["width"]>=44 and t["height"]>=44 and t["scaled"]>=54 and t["visible"] for t in targets),targets
    shot('channel-actions-125','#channel-bar')
    tap(edit,edge=True)
    wait("document.activeElement.matches('#channel-tabs [data-rename-channel=q3] input')")
    assert js("document.activeElement.value==='q3'")
    shot('channel-rename-125','#channel-bar')
    tap('#channel-tabs [data-rename-channel=q3] .cancel-btn',edge=True)
    wait("document.activeElement.matches('#channel-actions-q3 .ch-edit-btn')")
    tap(delete,edge=True)
    wait("document.querySelector('#mt-confirm').open")
    click('#mt-confirm-cancel')
    wait("!document.querySelector('#mt-confirm').open && window.channelList.includes('q3')")
    js("window.testQ3Label=window.modelChannels.q3;window.modelChannels.q3='第三问：比较多种预测方法及其在长周期下的误差';renderChannelTabs()")
    js(f"document.querySelector({json.dumps(tab)}).scrollIntoView({{inline:'nearest',block:'nearest'}})")
    tap(tab)
    wait("document.querySelector('#channel-actions-q3').offsetWidth>0")
    assert js("document.querySelector('#channel-actions-q3').getBoundingClientRect().right<=document.querySelector('#channel-tabs').getBoundingClientRect().right+1")
    js("window.modelChannels.q3=window.testQ3Label;renderChannelTabs()")
    c("Emulation.setTouchEmulationEnabled",enabled=False)
    click('#channel-tabs .channel-tab[data-channel="general"]')
    wait("window.activeChannel==='general'")
    click("#mm-start-send")
    assert js("document.activeElement.id==='mm-start-problem' && !document.querySelector('#mm-start-error').hidden")
    click("#mm-start-example")
    assert js("document.activeElement.id==='mm-start-problem' && document.activeElement.value.includes('负荷预测') && document.querySelector('#mm-start-error').hidden")
    press('Tab','Tab',9)
    assert js("document.activeElement.id==='mm-start-send'")
    click("#mm-start-draft")
    wait("document.querySelector('#mm-task-card').open")
    click("#mm-task-card [data-act=cancel]")
    assert js("document.querySelector('#mm-start-problem').value.includes('负荷预测')")
    fill("#mm-start-problem", "标明输入数据、假设与验收条件。\n" * 18)
    js("const view=document.querySelector('#timeline');view.scrollTo({top:view.scrollHeight,behavior:'instant'})")
    assert js("document.querySelector('#timeline').scrollTop>0")
    js("scrollToBottom(true)")
    assert js("document.querySelector('#timeline').scrollTop===0")
    fill("#mm-start-problem", "")
    js("document.activeElement.blur();document.querySelector('#timeline').scrollTo({top:0,behavior:'instant'})")
    js("document.getElementById('setting-zoom').value='125';document.getElementById('setting-zoom').dispatchEvent(new Event('change'))")
    assert js("document.documentElement.dataset.zoom==='125'")
    for width, height in ((1024,768),(768,1024)):
        c("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        for theme in ("light","dark"):
            assert js(f"window.mtSetTheme('{theme}')") == theme
            shot("start", "#timeline")
            for name, button, box in (("model","#md-open","#md-room"), ("program","#pg-open","#pg"),
                                      ("paper","#pw-open","#pw"), ("board","#mm-open","#mm-board"),
                                      ("dashboard","#co-open","#co-room")):
                click(button)
                wait(f"document.querySelector('{box}').open")
                if name == "program":
                    wait("!document.querySelector('#pg-exit').disabled")
                    click("#ide-code")
                    assert js("!document.querySelector('#pg footer').offsetHeight")
                    shot("code", box)
                    click("#ide-experiment")
                if name in ("model", "program"):
                    wait(f"!!document.querySelector('{box} header .mt-chip-idle:not(:empty)')")
                    assert js(f"!document.querySelector('{box} [aria-invalid=true]')")
                shot(name, box)
                if name == "model":
                    click('#md-room [data-page="3"]')
                    wait("!!document.querySelector('#md-parallel').offsetHeight")
                    assert js("!document.querySelector('#md-parallel').checked")
                    click('#md-parallel')
                    assert js("document.querySelector('#md-top').disabled && document.querySelector('#md-top').value==='2'")
                    assert js("document.querySelector('#md-version').textContent!=='未保存'")
                    shot('routes',box)
                if name == "paper":
                    wait("!document.querySelector('.pw-body').inert")
                    click('#pw-focus')
                    wait("document.querySelector('#pw').classList.contains('pw-focus')")
                    assert js("!document.querySelector('.pw-left').offsetWidth && !document.querySelector('.pw-right').offsetWidth")
                    shot("focus",box)
                    press('Escape','Escape',27)
                    assert js("document.querySelector('#pw').open && !document.querySelector('#pw').classList.contains('pw-focus')")
                if name == "dashboard":
                    wait("!!document.querySelector('#co-next button')")
                    assert js("document.querySelector('#co-total').textContent==='尚无阶段记录'")
                    click(".race-entry")
                    wait("!!document.querySelector('.race-setup')")
                    shot("contest","#race-room")
                    assert js("!!document.querySelector('#race-series')")
                    assert js("document.querySelector('#race-parallel').options.length===2")
                    click('#race-deep')
                    assert js("!document.querySelector('.race-options label:nth-of-type(2) input').disabled")
                    js("document.querySelector('#race-parallel').value='2';document.querySelector('#race-parallel').dispatchEvent(new Event('change'));document.querySelector('.race-options').scrollIntoView()")
                    shot("parallel","#race-room")
                    fill('.race-setup [name=title]','两问交接')
                    click('#race-series')
                    wait("document.querySelector('#mt-confirm').open")
                    assert js("document.querySelector('#mt-confirm-message').textContent.includes('2 问并行')")
                    click('#mt-confirm-cancel')
                    wait("!document.querySelector('#mt-confirm').open")
                    fill('.race-setup [name=title]', '')
                    sample=project/"inputs/附件1.csv"
                    sample.write_text("id,y\n1,3\n")
                    click(".race-intake summary")
                    assert js("!!document.querySelector('#race-autoplan') && !!document.querySelector('#race-judge')")
                    click("#race-judge")
                    assert js("document.querySelector('#race-parallel').value==='1' && document.querySelector('#race-parallel').disabled")
                    click("#race-judge")
                    assert js("!document.querySelector('#race-parallel').disabled")
                    click("#race-judge")
                    fill('.race-setup [name=title]','自动审题')
                    fill('#race-text','估算站点需求及误差，比较不同站点的差异。')
                    assert js("document.querySelector('#race-plan-hold').checked")
                    click('#race-autoplan')
                    wait("document.querySelector('#mt-confirm').open")
                    assert js("document.querySelector('#mt-confirm-message').textContent.includes('独立评委')")
                    click('#mt-confirm-cancel')
                    wait("!document.querySelector('#mt-confirm').open")
                    click("#race-judge")
                    fill('.race-setup [name=title]','')
                    fill("#race-text","共享单车调度\n问题一：用附件 1 估算各站需求。\n问题二：根据第一问结果优化调度。")
                    click("#race-preview")
                    wait("document.querySelectorAll('.race-imported').length===2")
                    assert js("document.querySelector('.race-setup [name=title]').value==='共享单车调度'")
                    assert js("document.querySelector('.race-imported summary').textContent.includes('附件1.csv')")
                    assert js("document.querySelectorAll('.race-setup fieldset')[1].querySelector('.race-deps input').checked")
                    click('#race-prepare')
                    wait("document.querySelector('.race-notice').textContent.includes('无直接附件')")
                    click('.race-setup fieldset:nth-of-type(2) .race-imported input')
                    click('#race-prepare')
                    wait("document.querySelector('#mt-confirm').open")
                    click('#mt-confirm-cancel')
                    wait("!document.querySelector('#mt-confirm').open")
                    assert js("!document.querySelector('.race-notice').textContent")
                    shot('intake','#race-room')
                    sample.unlink()
                    js("document.getElementById('race-room').close()")
                js(f"document.querySelector('{box}').close()")
    # Reload the same isolated profile. Theme, zoom and onboarding must persist.
    js("window.__beforeReload=true")
    c("Page.reload")
    wait("!window.__beforeReload && !!document.querySelector('.mm-start h2')")
    wait("!document.querySelector('#pins-list[aria-busy],#jobs-list[aria-busy],#rules-list[aria-busy]')")
    assert js("document.documentElement.dataset.zoom==='125' && document.documentElement.dataset.theme==='dark'")
    assert js("!document.querySelector('.mt-onboarding-tip') && roleName('Planner')==='规划师'")
    assert js("document.title.includes('ModelTeam Studio')")
    js("void mtConfirm('first').then(x=>{window.first=x;return mtConfirm('second')}).then(x=>window.second=x)")
    click('#mt-confirm-ok')
    time.sleep(.1)
    assert js("window.first && document.querySelector('#mt-confirm[open] #mt-confirm-message').textContent==='second'")
    click('#mt-confirm-cancel')
    wait('window.second===false')

    # Exercise the actual deletion handlers, with no real destructive request.
    js("""window.originalRules=window.rules;
          window.rules=[{id:678,text:'测试规则'}];
          document.querySelector('#jobs-conv-messages').insertAdjacentHTML('beforeend',
              '<div class="job-msg" data-msg-id="789"><button class="job-msg-del-btn">删除</button></div>');
          window.origSend=window.mtSend;window.origFetch=window.fetch;window.writeCount=0;
          window.mtSend=()=>{window.writeCount++;return false};
          window.fetch=(url,options)=>{if(options?.method==='DELETE'){window.writeCount++;return Promise.resolve(new Response('',{status:403}))}return window.origFetch(url,options)}""")
    for action, title in (
        ("deleteChannel('q2')", "删除频道"),
        ("deleteRule(678)", "删除规则"),
        ("toggleDeleteSessionTemplateConfirm(null,'test',new Event('click'))", "删除会话模板"),
        ("startDeleteJobMessage(678,789)", "删除任务消息"),
    ):
        js("void "+action)
        assert js(f"document.querySelector('#mt-confirm[open] #mt-confirm-title').textContent==='{title}'")
        click('#mt-confirm-cancel')
        assert js("!document.querySelector('#mt-confirm').open && window.writeCount===0")
    js("""window.rules=window.originalRules;window.mtSend=window.origSend;window.fetch=window.origFetch;
          document.querySelector('.job-msg[data-msg-id="789"]').remove()""")

    click('#md-open')
    wait("document.querySelector('#md-room').open && !document.querySelector('#md-close').disabled")
    assert js("document.querySelector('#md-sample').hidden")
    click('#md-save')
    wait("!!document.querySelector('#md-goal[aria-invalid=true]') && !document.querySelector('#md-close').disabled")
    click('#md-room [data-page="1"]')
    wait("document.querySelector('#md-room [data-page=\"1\"]').getAttribute('aria-current')==='step'")
    for _ in range(2):
        click('#md-add')
    for index in (1, 2):
        fill(f'.md-symbol:nth-child({index}) [data-key=name]', 'x')
    assert js("document.querySelectorAll('#md-symbols [data-key=name][aria-invalid=true]').length===2")
    assert js("['补齐','重复符号'].every(s=>document.querySelector('#md-error-symbols').textContent.includes(s))")
    for index in (1, 2):
        for key in ('meaning','unit'):
            fill(f'.md-symbol:nth-child({index}) [data-key={key}]', '1')
    assert js("document.querySelector('#md-error-symbols').textContent.includes('重复符号')")
    fill('.md-symbol:nth-child(2) [data-key=name]', 'y')
    assert js("!document.querySelector('#md-symbols [aria-invalid]') && document.querySelector('#md-error-symbols').hidden")
    click('#md-close')
    wait("!!document.querySelector('#mt-confirm[open]')")
    press('Escape','Escape',27)
    assert js("document.querySelector('#md-room').open && !document.querySelector('#mt-confirm').open")
    click('#md-close')
    click('#mt-confirm-ok')
    wait("!document.querySelector('#md-room').open")

    for prefix, field, invalid, valid, close in (
        ('pg','seed','-1','42','exit'), ('pw','qs','q1 q1','q1 q2','close')):
        click(f'#{prefix}-open')
        wait(f"document.querySelector('#{prefix}').open && !document.querySelector('#{prefix}-{close}').disabled")
        if prefix=='pw':
            wait("!document.querySelector('.pw-body').inert")
            click('#pw-focus')
            fill('#pw-input','测试稿件与章节定位')
            js("document.querySelector('#pw-input').setSelectionRange(1,4)")
            click('#pw-next')
            click('#pw-prev')
            assert js("document.querySelector('#pw-input').value==='测试稿件与章节定位' && document.querySelector('#pw-input').selectionStart===1")
            click('#pw-tools')
            assert js("document.querySelector('#pw-sidebar').offsetWidth>0")
        selector=f'#{prefix}-{field}'
        if prefix=='pg':
            click('#ide-experiment')
            wait("!document.querySelector('#pg-auto').disabled")
            click('#pg-auto')
            wait("document.querySelector('#mt-confirm').open")
            click('#mt-confirm-cancel')
            wait("!document.querySelector('#mt-confirm').open")
            assert js("document.querySelector('#pg-progress').textContent.includes('Word')")
            click('#pg-checks .pg-pick')
            assert js("document.activeElement.id==='pg-formula'")
            click('#pg-check')
            wait("!!document.querySelector('#pg-formula[aria-invalid=true]')")
            click('#pg-formula')
            assert js("!document.querySelector('#pg-formula[aria-invalid]')")
        fill(selector, invalid)
        assert js(f"!!document.querySelector('{selector}[aria-invalid=true]') && !!document.querySelector('{selector}-error')")
        fill(selector, valid)
        assert js(f"!document.querySelector('{selector}[aria-invalid]') && !document.querySelector('{selector}-error')")
        if prefix=='pw':
            click('#pw-refresh')
            wait("!!document.querySelector('#pw-question option[value=q2]')")
            js("document.querySelector('#pw-question').value='q2';document.querySelector('#pw-question').dispatchEvent(new Event('change'))")
            assert js("document.querySelector('#pw-qs').value==='q1 q2'")
        click(f'#{prefix}-{close}')
        if js("!!document.querySelector('#mt-confirm[open]')"):
            click('#mt-confirm-ok')
        wait(f"!document.querySelector('#{prefix}').open")

    click('#co-open')
    wait("!!document.querySelector('.race-entry')")
    click('.race-entry')
    wait("!!document.querySelector('.race-setup input[name=title]')")
    click(".race-intake summary")
    js("""(() => {
        const picker=document.querySelector('.race-intake input[type=file]'), dt=new DataTransfer();
        const lines=['平方模型','Task 1: Square 2.','Task 2: Use the result of Task 1.'];
        dt.items.add(new File([lines.join(String.fromCharCode(10))],'题面.md'));
        picker.files=dt.files;
        picker.dispatchEvent(new Event('change'));
    })()""")
    wait("document.querySelector('#race-text').value.includes('Square 2') && !document.querySelector('#race-preview').disabled")
    click("#race-preview")
    wait("document.querySelectorAll('.race-imported').length===2")
    for n in (1,2):
        click(f".race-setup fieldset:nth-of-type({n}) .race-imported input")
    click('#race-prepare')
    wait("document.querySelector('#mt-confirm').open")
    click('#mt-confirm-ok')
    wait("document.querySelector('.race-hint').textContent.includes('已保存所选小问配置')")
    assert js("document.querySelector('#race-prepare').hidden")
    assert js("document.querySelector('.race-imported textarea').disabled")
    assert js("document.querySelector('.race-setup [name=title]').value==='平方模型'")
    fill('.race-setup input[name=title]', '协作回归测试')
    click('.race-setup .primary')
    wait("!!document.querySelector('.race-hero .mt-chip')")
    shot('overview','#race-room')
    js("document.querySelector('#race-room').close();document.querySelector('#co-room').close()")
    # Render populated views with a deterministic fixture, separate from the live room assertions.
    width, height, theme = 1024, 768, "light"
    c("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
    js("window.mtSetTheme('light')")
    click('#pw-open')
    wait("!document.querySelector('.pw-body').inert")
    fill('#pw-input','城市共享单车需求预测与调度优化')
    click('#pw-next')
    click('#pw-focus')
    fill('#pw-input','为缓解早晚高峰时段的车辆供需失衡，本文将站点需求预测与车辆调度分为两个相互衔接的问题。\n\n首先，按小时汇总站点的借还记录，区分工作日与周末的出行规律。为避免未来信息泄漏，采用滚动时间窗口评估预测误差。\n\n随后，以站点库存和运输能力为约束，在缺车损失与调度成本之间寻找平衡。')
    js("document.querySelector('#pw-input').blur()")
    shot('writing-sample','#pw')
    click('#pw-close')
    js("""window.originalRequest=window.fetch;
          window.fetch=async (url,opts)=>{
            const response=await window.originalRequest(url,opts);
            if(url!=='/api/cooperation')return response;
            const data=await response.json();
            data.stages=[['general','审题','已通过'],['q1','建模','已通过'],['q1','求解','文件变动'],
                         ['q2','建模','待复核'],['q3','建模','已通过']].map(([channel,stage,status])=>({channel,stage,status}));
            data.recovery=window.recoverySample;
            if(data.recovery){
                data.stages.find(item=>item.channel==='q1'&&item.stage==='求解').status='已通过';
                data.seats=Object.fromEntries(data.team.members.map(name=>[name,{online:true,busy:false}]));
            }
            return new Response(JSON.stringify(data));
          }""")
    click('#co-open')
    wait("document.querySelector('#co-total').textContent.includes('3 / 5')")
    assert js("document.querySelector('#co-next').textContent.includes('核对文件')")
    click('#co-next summary')
    shot('dashboard-sample','#co-room')
    assert js("document.querySelector('#co-matrix').scrollWidth<=document.querySelector('#co-matrix').clientWidth+2")
    js("""window.recoverySample={name:'1997 MCM A · 迅猛龙追猎',state:'已暂停',revision:'recovery-1',
          reason:'服务重启，请核对驾驶舱后继续。',positions:['独立评审 · 汇总'],turns:1,partial:false,canResume:true,warnings:[],
          retained:[{title:'第 1 问',detail:'960 行结果 · 1 张图 · Word 草稿'},
                    {title:'第 2 问',detail:'6720 行结果 · 2 张图 · Word 草稿'}],
          steps:[{title:'独立评审 · 汇总',status:'可续跑',turns:1,agents:['codex-3']},
                 {title:'自动合稿与打包',status:'本地处理',turns:0,agents:[]}]};""")
    click('#co-refresh')
    wait("!document.querySelector('#co-recovery').hidden")
    click('#co-recovery summary')
    assert js("document.querySelector('#co-recovery').textContent.includes('6720 行结果')")
    shot('dashboard-recovery','#co-room')
    width,height,theme=768,1024,"dark"
    c("Emulation.setDeviceMetricsOverride",width=width,height=height,deviceScaleFactor=1,mobile=False)
    js("window.mtSetTheme('dark')")
    shot('dashboard-recovery','#co-room')
    assert js("document.querySelector('#co-recovery').scrollWidth<=document.querySelector('#co-recovery').clientWidth+2")
    click('#co-recovery button')
    wait("document.querySelector('#mt-confirm').open")
    assert js("document.querySelector('#mt-confirm-message').textContent.includes('预计 1 个模型回合')")
    click('#mt-confirm-cancel')
    width,height,theme=1024,768,"light"
    c("Emulation.setDeviceMetricsOverride",width=width,height=height,deviceScaleFactor=1,mobile=False)
    js("window.mtSetTheme('light')")
    # Simulate a response from the planner without dispatching a real model.
    js("""window.planSample={
        name:'模型对照实验',state:'已暂停',revision:'fresh',reason:'核对计划',rows:[],
        deadline:Math.floor(Date.now()/1000)+3600,parallel:1,
        planning:{seat:'codex-1',files:['inputs/a.csv'],questions:[
            {channel:'q1',title:'基线',goal:'计算平方',inputs:['inputs/a.csv'],depends:[],output:'id,y',acceptance:'逐项复算'},
            {channel:'q2',title:'对照',goal:'检查平方',inputs:[],depends:['q1'],output:'id,z',acceptance:'反算验证'}]},
        judge:{seat:'codex-3',rounds:[],axes:['数学严谨性','创新与适用性','结果可信度','论文表达']}};
        window.fetch=async(url,opts)=>{
            if(url==='/api/contest')return new Response(JSON.stringify({plan:null}));
            if(url==='/api/series'){
                if(opts.method==='POST'){
                    window.planPayload=JSON.parse(opts.body);
                    window.planSample.planning.questions=window.planPayload.plan.questions;
                }
                return new Response(JSON.stringify(window.planSample));
            }
            return window.originalRequest(url,opts);
        };""")
    click('.race-entry')
    wait("!!document.querySelector('.race-plan[open]')")
    assert js("!!document.querySelector('#race-revise')")
    click('#race-revise')
    fill('.race-plan [data-field=acceptance]','补充复算依据')
    click('#race-save-plan')
    wait("window.planPayload?.action==='revise'")
    assert js("window.planPayload.revision==='fresh' && window.planPayload.plan.questions[0].acceptance==='补充复算依据'")
    wait("!document.querySelector('#race-save-plan')")
    js("""window.planSample.state='需处理';window.planSample.reason='独立评委未通过';
          window.planSample.judge.halted=true;
          window.planSample.judge.rounds=[{scores:[2,3,3,4],decision:'阻塞',total:12,
             evidence:{q1:'缺输入来源',q2:'无法复算 <test>'},fixes:{}}];
          document.querySelector('#race-room').close()""")
    click('.race-entry')
    wait("!!document.querySelector('.race-judge[open]')")
    assert js("document.querySelector('.race-judge').textContent.includes('12 / 20') && !document.querySelector('.race-judge test')")
    assert js("!document.querySelector('.race-actions').textContent.includes('继续推进')")
    js("document.querySelector('.race-plan').open=false")
    shot('judge','#race-room')
    js("document.querySelector('#race-room').close()")
    js("window.fetch=window.originalRequest;document.querySelector('#co-room').close()")
    # Exercise the real file endpoint with local, synthetic documents.
    click('#kb-open')
    wait("!!document.querySelector('#kb .kb-empty')")
    assert js("fetch('/api/knowledge').then(r=>r.status)") == 403
    js("""(() => {
        const f=document.querySelector('#kb-files'), dt=new DataTransfer();
        const sample='层次分析法通过成对比较确定指标权重。';
        for(const [name,text] of [['往年赛题.md',sample],['副本.txt',sample],['求解记录.txt','AHP 用于评价指标的权重分析。 @example'+String.fromCharCode(10)+'测试上下文。'.repeat(130)],['格式错误.pdf','broken']])
            dt.items.add(new File([text],name));
        f.files=dt.files;
        f.dispatchEvent(new Event('change'));
    })()""")
    wait("document.querySelectorAll('.kb-doc').length===2")
    assert js("document.querySelector('#kb-status').textContent.includes('跳过重复 1 份 · 失败 1 份')")
    fill('#kb-query','AHP')
    click('#kb form button')
    wait("document.querySelectorAll('.kb-result').length===2")
    assert js("document.querySelector('#kb mark').textContent==='AHP'")
    click('.kb-result button')
    wait("!!document.querySelector('.kb-result aside p')")
    click('.kb-result button')
    assert js("document.querySelector('#kb-access').getAttribute('aria-pressed')==='false'")
    click('#kb-access')
    click('#mt-confirm-cancel')
    assert js("document.querySelector('#kb-access').getAttribute('aria-pressed')==='false'")
    click('#kb-access')
    click('#mt-confirm-ok')
    wait("document.querySelector('#kb-access').getAttribute('aria-pressed')==='true' && !document.querySelector('#kb-access').disabled")
    click('#kb-access')
    wait("document.querySelector('#kb-access').getAttribute('aria-pressed')==='false' && !document.querySelector('#kb-access').disabled")
    shot('knowledge','#kb')
    js("document.querySelector('#kb-mode').value='problem';document.querySelector('#kb-mode').dispatchEvent(new Event('change'))")
    wait("!!document.querySelector('#kb .kb-method') && !document.querySelector('#kb-mode').disabled")
    assert js("document.querySelectorAll('.kb-result').length===2")
    fill('#kb-problem','如何为多个评价指标确定权重？请比较层次分析法的适用条件。')
    click('#kb form button')
    wait("!document.querySelector('#kb-mode').disabled && Array.from(document.querySelectorAll('.kb-method')).some(n=>n.textContent.includes('赛题'))")
    shot('matching','#kb')
    js("document.querySelector('#kb-mode').value='hybrid';document.querySelector('#kb-mode').dispatchEvent(new Event('change'))")
    wait("!!document.querySelector('.kb-draft') && !document.querySelector('#kb-query').disabled")
    js("document.querySelector('#input').value='原有草稿'")
    click('.kb-draft')
    assert js("document.querySelector('#input').value.startsWith('原有草稿') && document.querySelector('#input').value.includes('＠example')")
    click('#kb-open')
    wait("document.querySelectorAll('.kb-result').length===2 && !document.querySelector('#kb-query').disabled")
    fill('#kb-query','')
    wait("!!document.querySelector('.kb-doc')")
    click('#kb .kb-doc button:last-child')
    click('#mt-confirm-cancel')
    assert js("document.querySelectorAll('.kb-doc').length===2")
    click('#kb .kb-doc button:last-child')
    click('#mt-confirm-ok')
    wait("document.querySelectorAll('.kb-doc').length===1")
    click('#kb-close')
    click('#md-open')
    wait("document.querySelector('#md-room').open && !document.querySelector('#md-close').disabled")
    fill('#md-problem','如何确定指标权重 AHP')
    click('#md-kb')
    wait("!!document.querySelector('.kb-pin') && !document.querySelector('#kb-mode').disabled")
    click('.kb-pin')
    wait("document.querySelector('#kb-pins').textContent.includes('1') && !document.querySelector('#kb-mode').disabled")
    wait("!document.querySelector('.mt-toast:not([hidden])')")
    shot('linked','#kb')
    click('.kb-use')
    wait("!document.querySelector('#kb').open && document.querySelector('#md-reason').value.includes('文档#')")
    click('#md-close')
    click('#mt-confirm-ok')
    wait("!document.querySelector('#md-room').open")
    click('#pg-open')
    wait("document.querySelector('#pg').open && !document.querySelector('#pg-exit').disabled")
    click('#pg-kb')
    wait("document.querySelector('#kb').open && !document.querySelector('#kb-mode').disabled")
    if js("document.querySelector('#kb-pins').getAttribute('aria-pressed')!=='true'"):
        click('#kb-pins')
    wait("!!document.querySelector('.kb-use') && !document.querySelector('#kb-mode').disabled")
    click('.kb-use')
    wait("!document.querySelector('#kb').open && document.querySelector('#pg-goal').value.includes('文档#')")
    click('#pg-exit')
    click('#mt-confirm-ok')
    wait("!document.querySelector('#pg').open")
    click('#pw-open')
    wait("!document.querySelector('.pw-body').inert")
    click('#pw-nav [data-key=methods]')
    fill('#pw-input','原文')
    js("document.querySelector('#pw-input').setSelectionRange(1,1)")
    js("document.querySelector('#pw-question').value='q1';document.querySelector('#pw-question').dispatchEvent(new Event('change'))")
    click('#pw-kb')
    wait("document.querySelector('#kb').open && !document.querySelector('#kb-mode').disabled")
    if js("document.querySelector('#kb-pins').getAttribute('aria-pressed')!=='true'"):
        click('#kb-pins')
    wait("!!document.querySelector('.kb-use') && !document.querySelector('#kb-mode').disabled")
    click('.kb-use')
    wait("!document.querySelector('#kb').open && /^原\\[@kb\\d+p\\d+\\]文$/.test(document.querySelector('#pw-input').value)")
    click('#pw-nav [data-key=references]')
    assert js("document.querySelector('#pw-input').value.includes('待核对')")
    click('#pw-close')
    click('#mt-confirm-ok')
    wait("!document.querySelector('#pw').open")
    # A failed write should leave the button usable and show a visible error.
    js("""window.realFetch=window.fetch;
          window.fetch=()=>new Promise(resolve=>{window.failFetch=()=>resolve(new Response('',{status:503}))});
          const btn=document.createElement('button');btn.id='test-dismiss';btn.textContent='忽略';
          document.body.append(btn);void dismissDraft(123,btn)""")
    assert js("document.querySelector('#test-dismiss').disabled && document.querySelector('#test-dismiss').textContent==='处理中…'")
    js("window.failFetch();window.fetch=window.realFetch")
    wait("!!document.querySelector('.mt-toast-error') && !document.querySelector('#test-dismiss').disabled")
    assert js("document.querySelector('#test-dismiss').textContent==='忽略'")
    assert not errors, errors
    assert not failures, failures
    print("PASS: 62 screenshots, 390px channel touch targets at 125%, narrow start page, theme/zoom persistence and workbench interactions")


@contextmanager
def demo_room():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, ExitStack() as stack:
        base = Path(tmp)
        project = base/"demo"
        project.mkdir()
        data = model_room.prepare(project, base/"rooms")
        with ExitStack() as handles:
            sockets = [handles.enter_context(socket.socket()) for _ in range(3)]
            for sock in sockets:
                sock.bind(("127.0.0.1",0))
            port, http, sse = [str(sock.getsockname()[1]) for sock in sockets]
        env = dict(os.environ, AGENTCHATTR_MODEL_PROJECT=str(project), AGENTCHATTR_PROJECT_DIR=str(project),
                   AGENTCHATTR_MODEL_TEAM=json.dumps(team_roles.plan((3,0,0))[1]))
        server = subprocess.Popen([sys.executable,"run.py","--port",port,"--mcp-http-port",http,
                                   "--mcp-sse-port",sse,"--data-dir",str(data),"--upload-dir",str(data/"uploads")],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        stack.callback(stop,server)
        url = f"http://127.0.0.1:{port}/"
        wait_for(lambda: urllib.request.urlopen(url,timeout=2).read())
        yield base, project, url


def playwright_narrow(out, channel_only):
    cli = ROOT / ".venv" / "model-ui" / "node_modules" / "@playwright" / "test" / "cli.js"
    if not cli.is_file():
        raise SystemExit("Install the UI test dependencies as described in tests/workbench_browser.py.")
    specs = ["channel_touch.spec.cjs"]
    if not channel_only:
        specs.append("narrow_workbenches.spec.cjs")
    with demo_room() as (_, project, url):
        if not channel_only:
            (project/"inputs/series.csv").write_text("period,value\n"+"".join(f"{i},{i}\n" for i in range(60)))
            (project/"inputs/values.csv").write_text(
                "level,variant,cost,case\n"+"".join(
                    f"{level},{v},{i+.25+(i+1)*level*(v=='b')},{i}\n"
                    for level in (-1,1) for v in ("a","b") for i in range(12)))
            (project/"inputs/strategies.csv").write_text(
                "level,variant,outcome,case,policy,selected\n"+"".join(
                    f"{level},{variant},{int(policy=='slow' or variant=='b')},{case},{policy},{int(policy=='fast')}\n"
                    for level in (1,2,3) for variant in ("a","b") for case in range(4) for policy in ("fast","slow")))
            solver=ROOT/".venv/solver/Scripts/python.exe"
            if solver.is_file():
                workbook="""from datetime import date,timedelta
from openpyxl import Workbook
import sys
w=Workbook()
s=w.active
s.append([None,None,'Group label'])
s.append([None,'date','value'])
for i in reversed(range(60)):
    s.append([None,date(2022,1,1)+timedelta(days=i),i])
w.save(sys.argv[1])"""
                subprocess.run([str(solver),"-I","-c",workbook,str(project/"inputs/series.xlsx")],check=True)
                from datetime import date,timedelta
                dates=[(date(2022,1,1)+timedelta(days=i)).isoformat() for i in range(40)]
                raw="date,value\n"+"".join(f"{d},{10+i}\n" for i,d in enumerate(dates))
                data="origin,target,actual,prediction,lower,upper\n"+"".join(
                    f"{dates[i-2]},{dates[i]},{10+i},{9+i},{8+i},{10+i}\n" for i in range(20,40))
                definition=dict(source="inputs/z_forecast.csv",time="date",target="value",script="src/forecast_fixture.py",
                                backtest="results/forecast_fixture.csv",horizon=2,nominal=.95,
                                forecast=dict(origin=dates[-1],target="2022-02-11",point=50,lower=47,upper=53),
                                method="Browser fixture for fixed-horizon replay.")
                metadata=json.dumps(definition)
                (project/definition["source"]).write_bytes(raw.encode())
                (project/definition["backtest"]).write_bytes(data.encode())
                (project/"results/q1_forecast_evidence.json").write_bytes(metadata.encode())
                (project/definition["script"]).write_text(
                    "from pathlib import Path\n"
                    "Path('results/forecast_fixture.csv').write_bytes("+repr(data.encode())+")\n"
                    "Path('results/q1_forecast_evidence.json').write_bytes("+repr(metadata.encode())+")\n",encoding="utf8")
        # Browser tests share one room, including its writable draft and contest state.
        subprocess.run(["node", str(cli), "test", *specs, "--workers=1", "--reporter=list",
                        "--output", str(out.resolve())], cwd=ROOT / "tests" / "browser",
                       env=dict(os.environ, MODELTEAM_TEST_URL=url,
                                MODELTEAM_TEST_RESEARCH=str(int((ROOT/".venv/solver/Scripts/python.exe").is_file()))), check=True)


def main(out):
    out.mkdir(exist_ok=True, parents=True)
    browser = os.environ.get("CHROME_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    with demo_room() as (base, project, url), ExitStack() as stack:
        profile = base/"chrome"
        chrome = subprocess.Popen([browser,"--headless","--no-first-run","--disable-extensions",
                                   "--disable-background-networking","--user-data-dir="+str(profile),
                                   "--remote-debugging-port=0","about:blank"],stderr=subprocess.DEVNULL)
        stack.callback(stop,chrome)
        debug = wait_for(lambda: (profile/"DevToolsActivePort").read_text().splitlines()[0])
        pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{debug}/json", timeout=5))
        with connect(next(p["webSocketDebuggerUrl"] for p in pages if p["type"]=="page"),
                     proxy=None, max_size=10000000) as ws:
            exercise(ws,url,out,project)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--channel-touch", action="store_true")
    modes.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if args.narrow or args.channel_touch:
        playwright_narrow(args.out, channel_only=args.channel_touch)
    else:
        main(args.out)
