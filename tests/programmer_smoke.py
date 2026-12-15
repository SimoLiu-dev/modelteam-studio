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
