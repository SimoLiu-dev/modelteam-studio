"""Exercise the installed local room + JS + trusted MCM1995A fixture without model calls."""
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from contextlib import ExitStack
from unittest.mock import patch

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import team_menu
import team_roles
from solver import ENV, digest


def review_scenario(page,http,data,project=None,tokens=None,team=None):
    """Live local room, actual queue files and MCP/REST transports, scripted model outputs."""
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    import deep_review
    import room_io
    import experiments
    import model_debate
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    def post(path,body,token=None):
        headers={"Content-Type":"application/json"}
        if token:
            headers["Authorization"]="Bearer "+token
        req=urllib.request.Request(page+"api/"+path,data=json.dumps(body).encode(),headers=headers)
        return json.load(urllib.request.urlopen(req,timeout=5))

    question="q1" if project else "q3"

    async def send(name,token,text):
        async with streamablehttp_client("http://127.0.0.1:"+http+"/mcp",
                headers={"Authorization":"Bearer "+token},timeout=5) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                result=await session.call_tool("chat_send",dict(sender=name,message=text,channel=question,choices=[]))
                assert result.content[0].text.startswith("Sent"), result.content

    team = team or team_roles.LEGACY
    roster = team_roles.review_config(team)
    members = team["members"]
    if tokens is None:
        tokens={name:post("register",dict(base=team_roles.provider(name)))["token"] for name in members}
    # Simulate the wrapper's presence during multi-second solver runs, too.
    stop=threading.Event()
    def heartbeat():
        for agent,token in tokens.items():
            post("heartbeat/"+agent,{},token)
    def maintain_presence():
        while not stop.wait(4):
            heartbeat()
    heartbeat()
    parallel=bool(project and len(members)>=3)
    mode="parallel" if parallel else "debate" if project else "review"
    ui=subprocess.Popen(["node","tests/modeler_ui.cjs",page+"#modeler",mode],cwd=ROOT)
    presence=threading.Thread(target=maintain_presence,daemon=True)
    presence.start()
    try:
        review_team=[*roster["reviewers"],roster["leader"]]
        count=len(members)
        issue_at=len(review_team)-2
        turns=members*2+[team["programmer"]] if project else review_team+[roster["reviser"],*review_team]
        if parallel:
            routes=[n for n in members if team_roles.can_code(n) and n!=team["programmer"]][:2]
            turns.extend([*routes,team["programmer"]])
        methods=dict(zip(members,["seasonal","moving","trend","ridge"]))
        for i,name in enumerate(turns):
            queue=data/(name+"_queue.jsonl")
            for _ in range(200):
                lines=room_io.take(queue)
                if lines:
                    break
                assert ui.poll() is None, "review browser exited"
                time.sleep(.05)
            else:
                raise TimeoutError((i,name))
            assert len(lines)==1
            event=json.loads(lines[0])
            marker=event["review_key"]
            prompt=deep_review.task(data,question,name,marker)
            assert prompt and ("history.csv" not in prompt or project and i>=2*count) and "库存" not in prompt
            if project:
                debate=room_io.read_snapshot(data/"modeler-q1.json")["debate"]
                if i<count:
                    obj=dict(method=methods[name],title="模型 "+methods[name],equation=f"y_t=x_{{t-{i+1}}}",
                             approach=f"建模路线 {i+1}",assumption="历史预测条件一致",
                             validation="固定滚动窗口",risk="趋势变化会影响外推")
                elif i<2*count:
                    obj={"ratings":{k:dict(scores=[5 if author==members[0] else 4 if author==members[1] else 2]*5,
                                      reason="使用统一滚动窗口与误差指标",veto=False)
                                    for k,author in debate["authors"].items() if author!=name}}
                else:
                    job=debate["job"]
                    root=model_debate.execution_dir(data,question,name,marker,project)
                    methods_expected=["last","seasonal","moving"] if parallel else ["last","seasonal"]
                    assert job["config"]["experiment"]["methods"]==methods_expected
                    if parallel and job["stage"]!="paired":
                        def solve(seat):
                            run=next(r for r in job["runs"] if r["seat"]==seat and r["state"]=="待回报")
                            work=model_debate.execution_dir(data,question,seat,debate["pending"][seat],project)
                            if job["stage"]=="baseline":
                                shutil.copyfile(project/"src/q1_score.py",work/"src/q1_check.py")
                            shutil.copyfile(project/f"src/q1_algo_{run['method']}.py",work/"src/q1_solve.py")
                            subprocess.run([ENV,ROOT/"solver.py","q1","--input","inputs/history.csv"],
                                           cwd=work,check=True,timeout=60)
                        if job["stage"]=="baseline":
                            solve(name)
                        elif name==routes[0]:
                            assert set(debate["pending"])==set(routes)
                            with ThreadPoolExecutor(max_workers=2) as pool:
                                list(pool.map(solve,routes))
                        else:
                            assert (root/"results/q1_run.json").is_file()
                    else:
                        if not parallel:
                            for script in experiments.scripts(question,job["config"]["experiment"]):
                                shutil.copyfile(project/script,root/script)
                        subprocess.run([ENV,"-X","utf8",ROOT/"experiments.py",*experiments.arguments(question,job["config"])],
                                       cwd=root,check=True,timeout=120,
                                       env=dict(os.environ,MPLCONFIGDIR=str(ROOT/".venv/mpl")))
                    obj=dict(status="done",note="配对实验已运行，查看实际指标与复跑记录")
            elif i==len(review_team):
                assert "首窗" in prompt
                obj=dict(patch={"validation":"首窗至少七天，按时间滚动验证"})
            else:
                if i>len(review_team):
                    assert "首窗至少七天" in prompt
                obj=dict(decision="返工" if i in (issue_at,issue_at+1) else "通过",
                         evidence="首窗历史观测长度关系到滞后可用性",action="检查边界并说明验证首窗长度")
                if i==issue_at:
                    obj["findings"]=[dict(field="validation",problem="首个预测窗口历史不足",accept="首窗至少包含七天的历史记录")]
                if i>len(review_team) and name in roster["verifiers"]:
                    assert "R1-1" in prompt
                    obj["checks"]={"R1-1":dict(ok=True,evidence="首窗明确要求七天，满足滞后量需要")}
            text=marker+json.dumps(obj,ensure_ascii=False)
            if team_roles.provider(name)=="deepseek":
                post("send",dict(text=text,channel=question),tokens[name])
            else:
                asyncio.run(send(name,tokens[name],text))
            room_io.finish(queue,lines)
        assert ui.wait(timeout=15)==0
        print(f"OK: {len(turns)} authenticated turns via native queues and chat transport",
              "(scripted responses, real paired experiment)" if project else "(scripted review)")
        return tokens
    finally:
        stop.set()
        presence.join(6)
        if ui.poll() is None:
            ui.terminate()
            ui.wait(timeout=5)
        if not project:
            for name,token in tokens.items():
                post("deregister/"+name,{},token)


def complete_solver_turns(page, data, team, http):
    """A second managed task may start only after the solver team has reported."""
    import room_io
    def post(route, payload, token=None):
        headers={"Content-Type":"application/json"}
        if token:
            headers["Authorization"]="Bearer "+token
        req=urllib.request.Request(page+"api/"+route, data=json.dumps(payload).encode(),headers=headers)
        return json.load(urllib.request.urlopen(req, timeout=10))

    tokens={name:post("register",dict(base=team_roles.provider(name)))["token"] for name in team["members"]}
    # Exercise the exact quota handshake used for unmanaged chat and review wakes.
    import cooperation
    assert not cooperation.direct_quota(urllib.parse.urlsplit(page).port,tokens[team["leader"]])
    import knowledge
    import asyncio
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    library=knowledge.Library(data)
    library.ingest("方法参考.txt","检验根数与求解结果，独立复算 13 组输入。".encode())
    async def lookup():
        async with streamablehttp_client("http://127.0.0.1:"+http+"/mcp",
                headers={"Authorization":"Bearer "+tokens[team["leader"]]},timeout=10) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                result=await session.call_tool("chat_knowledge",dict(sender="someone-else",query="根数"))
                return json.loads(result.content[0].text)
    assert not asyncio.run(lookup())["enabled"]
    library.enable(True)
    assert asyncio.run(lookup())["sources"][0]["name"]=="方法参考.txt"
    assert library.status()["recent"][0]["seat"]==team["leader"]
    leader=team["leader"]
    peers=[name for name in team["members"] if name!=leader]
    reviewer=team["reviewer"] if team["reviewer"] in peers else peers[-1]
    order=[leader,*peers]+([reviewer] if len(peers)>1 else [])+[leader]
    for i,name in enumerate(order):
        queue=data/(name+"_queue.jsonl")
        lines=room_io.take(queue)
        turn=json.loads(lines[0])["turn_id"]
        job=post("cooperation/turn",dict(action="claim",turn_id=turn),tokens[name])
        assert job["channel"]=="q1" and "求解" in job["prompt"]
        assert "方法参考.txt" in job["prompt"] and "文档#" in job["prompt"]
        text=" ".join("@"+n+" 检查结果" for n in peers) if i==0 else "测试回报，已运行 13 个算例。"
        post("send",dict(channel="q1",turn_id=turn,text=text),tokens[name])
        room_io.finish(queue,lines[:1])
    library.enable(False)
    assert not asyncio.run(lookup())["enabled"]
    print("OK: MCP authorization, managed lookup and revocation",order)


def main(source, project, gpt_seats=None):
    comparison=source is None
    if comparison:
        import demo_experiment
        demo_experiment.create(project)
    else:
        project.mkdir()
    data = team_menu.model_room.prepare(project)
    files = [] if comparison else ["inputs/cases.csv", "src/q1_solve.py", "src/q1_check.py","src/q1_plot.py"]
    for name in files:
        shutil.copyfile(source/name, project/name)
    with ExitStack() as stack:
        socks=[stack.enter_context(socket.socket()) for i in range(3)]
        for sock in socks:
            sock.bind(("127.0.0.1",0))
        port, http, sse = [str(sock.getsockname()[1]) for sock in socks]
    page="http://127.0.0.1:"+port+"/"
    counts, team = team_roles.plan((1,0,0), seat_count=gpt_seats) if gpt_seats else ((2,1,0),None)
    env = dict(os.environ, AGENTCHATTR_PROJECT_DIR=str(project), AGENTCHATTR_MODEL_PROJECT=str(project))
    if team:
        env[team_roles.ENV] = json.dumps(team)
    proc = subprocess.Popen([sys.executable,"-X","utf8","run.py","--port",port,
        "--mcp-http-port",http,"--mcp-sse-port",sse,"--data-dir",str(data),
        "--upload-dir",str(data/"uploads")], cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(80):
            if proc.poll() is not None:
                raise RuntimeError("server stopped")
            try:
                html = urllib.request.urlopen(page,timeout=1).read().decode()
                break
            except OSError:
                time.sleep(.2)
        else:
            raise TimeoutError("startup")
        token = re.search(r'window.__SESSION_TOKEN__="([a-f0-9]+)"',html)[1]
        (data/"active.json").write_text(json.dumps({"port":int(port),"team":team}))
        with patch.object(team_menu.webbrowser,"open",return_value=True) as show:
            team_menu.start_team(project,counts,modeling=True,programmer=True,team=team)
            show.assert_called_once_with(page+"#programmer")
        url=show.call_args.args[0]
        assert "/static/ide.js?" in html and "/static/vendor/ace-1.43.3/ace.js" in html
        request=urllib.request.Request(page+"api/code/files",data=b'{"action":"list"}',
                                       headers={"Content-Type":"application/json"})
        try:
            urllib.request.urlopen(request)
            raise AssertionError("editor accepted a request without session token")
        except urllib.error.HTTPError as err:
            assert err.code in (401,403)
        request.add_header("X-Session-Token",token)
        assert any(name.startswith("src/") for name in json.load(urllib.request.urlopen(request))["files"])
        if comparison:
            denied=urllib.request.Request(page+"api/modeler/q1",data=b'{"action":"load"}',
                                          headers={"Content-Type":"application/json"})
            try:
                urllib.request.urlopen(denied)
                raise AssertionError("modeler accepted a request without session token")
            except urllib.error.HTTPError as err:
                assert err.code in (401,403)
            with patch.object(team_menu.webbrowser,"open",return_value=True) as show:
                team_menu.start_team(project,counts,modeling=True,modeler=True,team=team)
                show.assert_called_once_with(page+"#modeler")
            tokens=review_scenario(page,http,data,project,team=team)
            review_scenario(page,http,data,tokens=tokens,team=team)
        req=urllib.request.Request(page+"api/programmer/q1",data=b'{"action":"load"}',
                                   headers={"Content-Type":"application/json"})
        try:
            urllib.request.urlopen(req)
            raise AssertionError("missing session token accepted")
        except urllib.error.HTTPError as err:
            assert err.code in (401,403)
        cmd=["node","tests/programmer_ui.cjs",url]
        launch=[*cmd,"experiment"] if comparison else cmd
        task=json.loads(subprocess.check_output(launch,cwd=ROOT,encoding="utf8"))["draft"]
        with connect(page.replace("http:","ws:")+"ws?token="+token,proxy=None) as ws:
            ws.send(json.dumps({"type":"message","channel":"q1","text":task}))
            for _ in range(40):
                time.sleep(.1)
                if (data/"agentchattr_log.jsonl").exists():
                    break
        if comparison:
            import experiments
            req.add_header("X-Session-Token",token)
            probe=json.load(urllib.request.urlopen(req))
            args=experiments.arguments("q1",probe["config"])
            assert "【实验参数】"+experiments.quote(args)+" --fix" in task
            subprocess.run([ENV,"-X","utf8",ROOT/"experiments.py",*args,"--fix"],cwd=project,check=True,
                           timeout=180,env=dict(os.environ,MPLCONFIGDIR=str(ROOT/".venv/mpl")))
            bench=json.load(urllib.request.urlopen(req))["comparison"]
            assert bench["summary"]["ok"],bench["summary"]
            subprocess.run([*cmd,"ranking"],cwd=ROOT,check=True)
            board=urllib.request.Request(page+"api/model-board",headers={"X-Session-Token":token})
            actual=json.load(urllib.request.urlopen(board))["rows"][0]
            assert actual["experiment_id"]==bench["id"] and actual["comparison"]["ok"]
            assert actual["comparison"]["scores"][0]["method"]=="seasonal"
            cockpit=urllib.request.Request(page+"api/cooperation",headers={"X-Session-Token":token})
            stages=json.load(urllib.request.urlopen(cockpit))["stages"]
            stage=next(r for r in stages if r["uid"]==actual["uid"])
            assert stage["status"]==actual["status"] and stage["stage"]=="对比实验"
            subprocess.run(["node","tests/paper_ui.cjs",page+"#paper"],cwd=ROOT,check=True)
            print("OK: paired comparison dispatch, CLI, authentication and board",project)
            return
        subprocess.run([ENV,"-X","utf8",ROOT/"solver.py","q1","--input","inputs/cases.csv"],
                       cwd=project,check=True,timeout=60)
        board=urllib.request.Request(page+"api/model-board", headers={"X-Session-Token":token})
        complete_solver_turns(page, data, team or team_roles.LEGACY, http)
        plot=json.loads(subprocess.check_output([*cmd,"plot"],cwd=ROOT,encoding="utf8"))["draft"]
        with connect(page.replace("http:","ws:")+"ws?token="+token,proxy=None) as ws:
            ws.send(json.dumps({"type":"message","channel":"q1","text":plot}))
            for _ in range(40):
                time.sleep(.1)
                if json.load(urllib.request.urlopen(board))["rows"][0]["stage"]=="绘图":
                    break
            else:
                raise TimeoutError("plot dispatch")
        subprocess.run([ENV,"-X","utf8","src/q1_plot.py"],cwd=project,check=True,timeout=100,
                       env=dict(os.environ,MPLCONFIGDIR=str(ROOT/".venv/mpl")))
        req.add_header("X-Session-Token",token)
        result=json.load(urllib.request.urlopen(req))
        assert result["receipt"]["current"],result["receipt"]
        assert result["charts"][0]["tone"]=="ok",result["charts"]
        plot_row,row=json.load(urllib.request.urlopen(board))["rows"]
        assert plot_row["plot_hash"]==result["receipt"]["result_sha256"]
        assert plot_row["charts"][0]["audit"]=="ok"
        assert row["task_id"]==result["task_id"] and row["solver"]["ok"]
        assert row["run_args"]=="q1 --seed 42 --timeout 300 --input 'inputs/cases.csv'"
        subprocess.run([*cmd,"verify"],check=True,cwd=ROOT)
        assert all(digest(source/f)==digest(project/f) for f in files)
        print("OK: authenticated API, launcher reuse, question tag, unchanged originals",project)
    finally:
        proc.terminate()
        proc.wait(timeout=12)


if __name__=="__main__":
    main(None if sys.argv[1]=="--experiment" else Path(sys.argv[1]).resolve(),
         Path(sys.argv[2]).resolve(), int(sys.argv[3]) if len(sys.argv)>3 else None)
