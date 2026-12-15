"""Manual room smoke test. --live also sends one synthetic task to the configured models."""
from pathlib import Path
import json
import re
import subprocess
import sys
import time
import urllib.request
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import team_menu as menu
from websockets.sync.client import connect

def main():
    solver = "--solver" in sys.argv
    live = "--live" in sys.argv or solver
    assert all(menu.detect_tools()), "missing local providers"
    project = menu.ROOT.parent / "AgentChattr-checks" / ("math-" + str(time.time_ns()))
    project.mkdir(parents=True)
    data = menu.model_room.room_dir(project)
    print("project", project, flush=True)
    print("data", data.name, flush=True)
    children = []
    popen = subprocess.Popen

    def hidden(*args, **kwargs):
        if kwargs.get("creationflags") == subprocess.CREATE_NEW_CONSOLE:
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            kwargs["stdout"] = kwargs["stderr"] = subprocess.DEVNULL
            proc = popen(*args, **kwargs)
            children.append(proc)
            return proc
        return popen(*args, **kwargs)

    try:
        with patch.object(subprocess, "Popen", hidden), patch.object(menu.webbrowser, "open", return_value=True) as opened:
            menu.start_team(project, (2,1,1), modeling=True)
            url = opened.call_args.args[0]
            menu.start_team(project, (2,1,1), modeling=True)
            assert len(children)==5 and opened.call_args.args[0]==url and opened.call_count==2
            html = urllib.request.urlopen(url, timeout=4).read().decode()
            assert "model.js" in html and "katex.min.js" in html and "cdn.jsdelivr" not in html
            token = re.search(r'window.__SESSION_TOKEN__="([a-f0-9]+)"',html).group(1)
            def api(endpoint):
                request=urllib.request.Request(url+"api/"+endpoint,headers={"X-Session-Token":token})
                return json.load(urllib.request.urlopen(request,timeout=4))
            roles=api("roles")
            print("roles",roles,flush=True)
            for name, label in (("codex-1","建模与推导"),("codex-2","求解与复现"),("claude","队长 · 统筹"),("deepseek","独立审题")):
                assert roles[name]==label
            assert api("model-inventory")["inputs"]==0
            if solver:
                (project/"inputs"/"items.csv").write_text("id,weight,value\nA,2,3\nB,3,5\nC,4,6\nD,5,9\nE,6,11\n",encoding="utf8")
            else:
                (project/"inputs"/"example.txt").write_text("x=2, y=3",encoding="utf8")
            assert api("model-inventory")["inputs"]==1
            print("OK: room startup, four roles, inventory and reuse",flush=True)
            if not live:
                return
            with connect(url.replace("http:","ws:")+"ws?token="+token,proxy=None) as ws:
                ws.send(json.dumps({"type":"message","channel":"q1","text":
                    "@claude 【第 1 问 · 求解】【Python复现】合成验收：0-1 背包容量 10 kg，物品 A至E 的(重量kg,收益元)为 (2,3),(3,5),(4,6),(5,9),(6,11)，每件最多一次，最大化收益并找出所有并列最优组合。请一条群消息分配三人：编程手用 Python 读取 inputs/items.csv，按已安装的外部工具 solver.py 约定（勿在项目里创建它）完成最小样例、正式求解和独立校验，CSV 每个最优解一行，列 items,weight,value，items 为字母升序连接。建模手独立推导，DeepSeek 群内复核边界。仅此数值测试，无需论文与图。各自单次回报，你收齐后以【阶段汇总】开头汇总，均在 q1。"
                    if solver else "@claude 【第1问 · 建模】请用一条消息给三名在线队员分工，题意完整转述。仅用下列合成题，不需要读文件：非负整数 x 和 y 满足 2x+y≤7，x+2y≤8，最大化 3x+4y。请建模手推导，编程手用简短脚本枚举验证，独立审题员核对约束与整数性。每人只回报一次并提及你，收齐后你汇总。全程只在 q1，每条限200字。最终汇总请以【阶段汇总】开头。"}))
            log = data / "agentchattr_log.jsonl"
            seen=0
            for _ in range(510):
                time.sleep(1)
                msgs=[json.loads(line) for line in log.read_text("utf8").splitlines() if line]
                if len(msgs)>seen:
                    print([(m["channel"],m["sender"]) for m in msgs[seen:]],flush=True)
                    seen=len(msgs)
                if seen>=6 and msgs[-1]["sender"]=="claude" and msgs[-1]["text"].lstrip().startswith("【阶段汇总】"):
                    assert set(roles).issubset({m["sender"] for m in msgs})
                    assert all(m["channel"]=="q1" for m in msgs)
                    print(msgs[-1]["text"],flush=True)
                    row = api("model-board")["rows"][0]
                    assert row["channel"]=="q1" and row["status"]=="待复核", row["status"]
                    if solver:
                        print("Solver", row["solver"], flush=True)
                        assert row["solver"]["ok"]
                        import csv, itertools
                        with (project/"results/q1_results.csv").open(encoding="utf-8-sig") as f:
                            actual = list(csv.DictReader(f))
                        with (project/"inputs/items.csv").open(encoding="utf8") as f:
                            items = list(csv.DictReader(f))
                        candidates = [("".join(x["id"] for x in choice),sum(int(x["weight"]) for x in choice),
                                       sum(int(x["value"]) for x in choice)) for n in range(6)
                                      for choice in itertools.combinations(items,n)]
                        best = max(v for _,w,v in candidates if w<=10)
                        expected = {r for r in candidates if r[1]<=10 and r[2]==best}
                        assert len(expected)==2 and len(actual)==len(expected) and {(r["items"],float(r["weight"]),float(r["value"])) for r in actual}==expected
                        print("OK: independent result",sorted(expected),flush=True)
                    body = {k:row[k] for k in ("uid","summary","revision")}
                    body.update(decision="返工",note="自动化测试专用，核验返工状态",files=[])
                    req=urllib.request.Request(url+"api/model-board",data=json.dumps(body).encode(),
                        headers={"Content-Type":"application/json","X-Session-Token":token})
                    with urllib.request.urlopen(req,timeout=4) as response:
                        assert json.load(response)["ok"]
                    assert api("model-board")["rows"][0]["status"]=="待返工"
                    print("OK: report detected and feedback saved",flush=True)
                    time.sleep(5)
                    return
            raise TimeoutError("no final report")
    finally:
        for p in reversed(children):
            if p.poll() is None:
                subprocess.run(["taskkill.exe","/PID",str(p.pid),"/T","/F"],capture_output=True)

if __name__=="__main__":
    main()
