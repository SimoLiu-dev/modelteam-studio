"""Exercise the installed local room + JS + trusted MCM1995A fixture without model calls."""
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import ExitStack
from unittest.mock import patch

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import team_menu
from solver import ENV, digest


def review_scenario(page,http,data):
    """Live local room, actual queue files and MCP/REST transports, scripted model outputs."""
    import asyncio
    import deep_review
    import room_io
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    def post(path,body,token=None):
        headers={"Content-Type":"application/json"}
        if token:
            headers["Authorization"]="Bearer "+token
        req=urllib.request.Request(page+"api/"+path,data=json.dumps(body).encode(),headers=headers)
        return json.load(urllib.request.urlopen(req,timeout=5))

    async def send(name,token,text):
        async with streamablehttp_client("http://127.0.0.1:"+http+"/mcp",
                headers={"Authorization":"Bearer "+token},timeout=5) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                result=await session.call_tool("chat_send",dict(sender=name,message=text,channel="q3",choices=[]))
                assert result.content[0].text.startswith("Sent"), result.content

    tokens={name:post("register",dict(base=name.split("-")[0]))["token"]
            for name in ("codex-1","codex-2","deepseek","claude")}
    ui=subprocess.Popen(["node","tests/modeler_ui.cjs",page+"#modeler","review"],cwd=ROOT)
    try:
        for i,name in enumerate(["codex-1","codex-2","deepseek","claude","codex-1",
                                 "codex-1","codex-2","deepseek","claude"]):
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
            prompt=deep_review.task(data,"q3",name,marker)
            assert prompt and "history.csv" not in prompt and "库存" not in prompt
            if i==4:
                assert "首窗" in prompt
                obj=dict(patch={"validation":"首窗至少七天，按时间滚动验证"})
            else:
                if i>4:
                    assert "首窗至少七天" in prompt
                obj=dict(decision="返工" if i in (2,3) else "通过",
                         evidence="首窗历史观测长度关系到滞后可用性",action="检查边界并说明验证首窗长度")
                if i==2:
                    obj["findings"]=[dict(field="validation",problem="首个预测窗口历史不足",accept="首窗至少包含七天的历史记录")]
                if i in (6,7):
                    assert "R1-1" in prompt
                    obj["checks"]={"R1-1":dict(ok=True,evidence="首窗明确要求七天，满足滞后量需要")}
            text=marker+json.dumps(obj,ensure_ascii=False)
            if name=="deepseek":
                post("send",dict(text=text,channel="q3"),tokens[name])
            else:
                asyncio.run(send(name,tokens[name],text))
            room_io.finish(queue,lines)
        assert ui.wait(timeout=15)==0
        print("OK: nine authenticated review turns via native queues, MCP and REST (scripted responses)")
    finally:
        if ui.poll() is None:
            ui.terminate()
            ui.wait(timeout=5)
        for name,token in tokens.items():
            post("deregister/"+name,{},token)


def main(source, project):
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
    proc = subprocess.Popen([sys.executable,"-X","utf8","run.py","--port",port,
        "--mcp-http-port",http,"--mcp-sse-port",sse,"--data-dir",str(data),
        "--upload-dir",str(data/"uploads")], cwd=ROOT,
        env=dict(os.environ, AGENTCHATTR_PROJECT_DIR=str(project), AGENTCHATTR_MODEL_PROJECT=str(project)),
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
        (data/"active.json").write_text(json.dumps({"port":int(port)}))
        with patch.object(team_menu.webbrowser,"open",return_value=True) as show:
            team_menu.start_team(project,(2,1,0),modeling=True,programmer=True)
            show.assert_called_once_with(page+"#programmer")
        url=show.call_args.args[0]
        if comparison:
            denied=urllib.request.Request(page+"api/modeler/q1",data=b'{"action":"load"}',
                                          headers={"Content-Type":"application/json"})
            try:
                urllib.request.urlopen(denied)
                raise AssertionError("modeler accepted a request without session token")
            except urllib.error.HTTPError as err:
                assert err.code in (401,403)
            with patch.object(team_menu.webbrowser,"open",return_value=True) as show:
                team_menu.start_team(project,(2,1,0),modeling=True,modeler=True)
                show.assert_called_once_with(page+"#modeler")
            review_scenario(page,http,data)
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
            print("OK: paired comparison dispatch, CLI, authentication and board",project)
            return
        subprocess.run([ENV,"-X","utf8",ROOT/"solver.py","q1","--input","inputs/cases.csv"],
                       cwd=project,check=True,timeout=60)
        board=urllib.request.Request(page+"api/model-board", headers={"X-Session-Token":token})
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
    main(None if sys.argv[1]=="--experiment" else Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
