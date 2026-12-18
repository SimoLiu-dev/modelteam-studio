"""Windows team picker for the local AgentChattr installation."""
import ctypes
import json
import re
import socket
import tempfile
import urllib.request
import deepseek_key
import model_room
import team_roles
import os
import shutil
import subprocess
import sys
import time
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

from start_pair import PYTHON, ROOM, ROOT, ensure_room, locate_codex
from contextlib import ExitStack


PROVIDERS = ("codex", "claude", "deepseek")
LABELS = ("GPT · Codex", "Claude Code", "DeepSeek")
PRESETS = {
    "双 Codex": (2, 0, 0),
    "Codex + Claude": (1, 1, 0),
    "Codex + DeepSeek": (1, 0, 1),
    "Claude + DeepSeek": (0, 1, 1),
    "Codex + Claude + DeepSeek": (1, 1, 1),
    "双 Codex + Claude + DeepSeek": (2, 1, 1),
}
DEFAULT_PROJECT = ROOT.parent / "AgentChattr-workspace"
INK, MUTED, TEAL = "#172b35", "#546973", "#006c60"
LIGHT, TINT = "#eff3f5", "#daf2eb"


def detect_tools():
    try:
        locate_codex()
    except (OSError, subprocess.SubprocessError, RuntimeError):
        pass
    paths = [
        Path.home() / "AppData/Roaming/npm",
        Path.home() / ".local/bin",
    ]
    for folder in paths:
        if folder.is_dir() and str(folder) not in os.environ["PATH"].split(os.pathsep):
            os.environ["PATH"] += os.pathsep + str(folder)
    return [bool(shutil.which("codex")), bool(shutil.which("claude")), bool(deepseek_key.get_key())]


def start_team(project, counts, automatic=True, test=False, modeling=False, programmer=False, modeler=False, paper=False, team=None):
    modeling = modeling and not test
    fragment = ("#paper" if paper else "#modeler" if modeler else "#programmer" if programmer else "") if modeling else ""
    if modeling and team is None and tuple(counts) not in ((2,1,0),(2,1,1)):
        counts, team = team_roles.plan(counts)
    if project in (DEFAULT_PROJECT, model_room.DEFAULT):
        project.mkdir(exist_ok=True)
    if not project.is_dir():
        raise ValueError("项目文件夹不存在，请重新选择。")
    key = deepseek_key.get_key() if counts[2] else ""
    if counts[2] and not key:
        raise ValueError("请先设置 DeepSeek 密钥。")
    flags = []
    room = ROOM
    if test or modeling:
        if modeling:
            run = model_room.prepare(project)
            active = run / "active.json"
            if active.exists():
                previous = json.loads(active.read_text("utf8"))
                port = previous["port"]
                old = f"http://127.0.0.1:{int(port)}/"
                try:
                    with urllib.request.urlopen(old, timeout=1) as response:
                        page = response.read().decode()
                except OSError:
                    pass
                else:
                    if f'data-model-room="{run.name}"' in page:
                        if team is not None and (previous.get("team") != team or "window.__MODEL_TEAM__" not in page):
                            raise RuntimeError("该项目已开启其他队伍配置。请先关闭当前房间及其智能体终端，稿件和历史会保留。")
                        if "knowledge.js?v=3" not in page or "contest.js?v=5" not in page or "contest.css?v=3" not in page or fragment and ("programmer.js?v=19" not in page or "modeler.js?v=12" not in page or
                                         (paper and "paper.js?v=10" not in page)):
                            raise RuntimeError("项目仍在运行旧版服务，请结束该房间及对应终端后重新启动。")
                        if not webbrowser.open(old + fragment):
                            raise RuntimeError(f"请打开 {old + fragment}")
                        return
            if team is None and tuple(counts) == (2, 1, 0):
                counts, team = team_roles.plan(counts)
        else:
            check = ROOT / "data" / "checks"
            check.mkdir(parents=True, exist_ok=True)
            run = Path(tempfile.mkdtemp(dir=check))
            # The private tempfile ACL would make sandbox-created files unreadable to the desktop user.
            project = ROOT.parent / "AgentChattr-checks" / run.name
            project.mkdir(parents=True)
        with ExitStack() as stack:
            sockets = [stack.enter_context(socket.socket()) for _ in range(3)]
            for sock in sockets:
                sock.bind(("127.0.0.1", 0))
            port, http_port, sse_port = [sock.getsockname()[1] for sock in sockets]
        room = f"http://127.0.0.1:{port}/"
        flags = ["--port", str(port), "--mcp-http-port", str(http_port), "--mcp-sse-port", str(sse_port),
                 "--data-dir", str(run), "--upload-dir", str(run / "uploads")]
        server_env = dict(os.environ,AGENTCHATTR_PROJECT_DIR=str(project))
        if modeling:
            server_env["AGENTCHATTR_MODEL_PROJECT"] = str(project)
            if team is not None:
                server_env[team_roles.ENV] = json.dumps(team)
        server = subprocess.Popen(PYTHON + ["run.py", *flags], cwd=ROOT, env=server_env, creationflags=subprocess.CREATE_NEW_CONSOLE)
        for _ in range(40):
            if server.poll() is not None:
                raise RuntimeError("房间启动失败，请检查端口和服务器窗口。")
            try:
                with urllib.request.urlopen(room, timeout=1) as response:
                    html = response.read().decode()
                if "ModelTeam Studio" in html and (not modeling or f'data-model-room="{run.name}"' in html):
                    break
            except OSError:
                time.sleep(.5)
        else:
            raise RuntimeError("房间启动超时。")
        time.sleep(.6)
        if server.poll() is not None:
            raise RuntimeError("请检查之前的房间。")
    else:
        ensure_room()
    started = []
    for name, count in zip(PROVIDERS, counts):
        for _ in range(count):
            env = dict(os.environ, AGENTCHATTR_PROJECT_DIR=str(project))
            if name == "codex":
                # Standalone CLI runs outside the desktop app's provisioning session.
                for key_name in ("CODEX_WINDOWS_REGISTERED_CORE", "CODEX_WINDOWS_SANDBOX_PACKAGE_FAMILY",
                                 "CODEX_APP_RUNTIME_CLI_PATH"):
                    env.pop(key_name, None)
            if modeling:
                env["AGENTCHATTR_MODEL_PROJECT"] = str(project)
                if team is not None:
                    env[team_roles.ENV] = json.dumps(team)
            if test:
                env["AGENTCHATTR_TEST"] = "1"
            args = ["wrapper.py", name, "--no-restart"]
            if automatic or modeling:
                args.append("--on-mention")
            if name == "deepseek":
                env["DEEPSEEK_API_KEY"] = key
                args = ["wrapper_api.py", name]
                if modeling:
                    args += ["--system-prompt", model_room.instruction("deepseek", 1)]
            try:
                child = subprocess.Popen(
                    PYTHON + args + flags,
                    env=env, cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE,
                )
                time.sleep(1.5)
                if child.poll() is not None:
                    raise RuntimeError("终端提前退出，请检查对应 CLI 的登录和配置。")
            except (OSError, RuntimeError) as error:
                raise RuntimeError(f"{name} 启动失败：{error}\n已启动 {len(started)} 个，请只补开缺少的智能体。") from error
            started.append(child)
    if test or modeling:
        token = re.search(r'window.__SESSION_TOKEN__="([a-f0-9]+)"', html).group(1)
        expected = team_roles.seats(counts)
        for _ in range(30):
            request = urllib.request.Request(room + "api/status", headers={"X-Session-Token": token})
            with urllib.request.urlopen(request, timeout=3) as response:
                online = json.load(response)
            if all(online.get(n, {}).get("available") for n in expected):
                break
            time.sleep(.5)
        else:
            raise RuntimeError("所选成员未全部在线，请检查终端。")
        if modeling:
            active.write_text(json.dumps({"port": port,"team":team}), encoding="utf8")
    if test:
        from websockets.sync.client import connect
        # The launcher supplies only the user request. All later traffic is native.
        message = ("@claude 请用 chat_who 确认成员，给另三名在线成员各分配一道题，自选分工。"
                   "A 是 43+28，B 是 79-32，C 是 13×6。用一条群消息分别点名派工，"
                   "请成员只计算自己那题，完成后各自用一条消息提及你，报告题号和答案。"
                   "等收到三人实际回报后复核，列出成员、题号、结果和总和。不要代答。")
        if test == "coding":
            message = (
                "@claude 请自主分工，组织团队在当前空项目开发零依赖 Node.js 记账工具。"
                "node cli.cjs 文件名 读取 UTF8 JSON 数组，每项有 category 非空字符串和 amount 有符号十进制字符串（最多两位小数）。"
                "输出 JSON {total,byCategory}，所有金额为两位小数字符串，用整数分精确计算，允许退款，空数组有效。"
                "错误输入须写 stderr 且非零退出。你决定模块接口、两个 Codex 各自负责的代码和测试，双方都必须写文件并执行测试。"
                "指定一人等两个模块就绪后运行 node --test 全套含端到端测试，回报命令、通过数和失败数。"
                "DeepSeek 只能在群内提供边界验收用例和预期值，请集成者查看并核验。"
                "一次群消息派工（400字内），DeepSeek 给6条关键用例。每人仅完成后提及你一次，不要提及其他人以免重复唤醒。收到三人回报再汇总贡献、实际测试和遗留问题。"
            )
        with connect(f"ws://127.0.0.1:{port}/ws?token={token}", proxy=None) as ws:
            ws.send(json.dumps({"type":"message", "channel":"general", "text":message}))
    if not webbrowser.open(room + fragment):
        raise RuntimeError(f"已启动终端，请手动打开 {room + fragment}")


def button(parent, text, command, **options):
    return tk.Button(parent, text=text, command=command, font=("Microsoft YaHei UI", 10),
                     bg=LIGHT, fg=INK, relief="flat", bd=0, cursor="hand2",
                     activebackground=TINT, activeforeground=TEAL, **options)


class Menu:
    def __init__(self, root, project):
        self.root = root
        self.modeling = tk.BooleanVar(value=True)
        self.entry = tk.StringVar(value="数学建模室")
        self.project = tk.StringVar(value=str(model_room.DEFAULT if project == DEFAULT_PROJECT else project))
        self.counts = [2, 1, int(bool(deepseek_key.get_key()))]
        self.seat_total = tk.IntVar(value=max(2,sum(n>0 for n in self.counts)))
        self.assignment = {}
        self.pool = ThreadPoolExecutor(max_workers=1)
        root.title("ModelTeam Studio  ·  数模协作工坊")
        root.configure(bg="white")
        root.option_add("*Label.Background", "white")
        root.option_add("*Label.Foreground", INK)
        root.option_add("*Font", ("Microsoft YaHei UI", 10))
        self.icon = tk.PhotoImage(file=str(ROOT / "static/logo.png"))
        root.iconphoto(True, self.icon)
        panel = tk.Frame(root, bg="white", padx=24, pady=18)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.columnconfigure(1, weight=1)
        self.heading = tk.Label(panel, text="数学建模协作", font=("Microsoft YaHei UI", 16, "bold"))
        self.heading.grid(row=0, column=0, sticky="w")
        button(panel, "重新检测", self.refresh, padx=12, pady=4).grid(row=0, column=1, sticky="e")
        tk.Checkbutton(panel, text="数学建模模式 · 按项目分房", bg="white", variable=self.modeling, command=self.switch_mode).grid(row=1, column=1, sticky="e")
        tk.Label(panel, text="项目文件夹", fg=MUTED).grid(row=1, column=0, sticky="w", pady=(11, 4))
        path = tk.Frame(panel, bg=LIGHT)
        path.grid(row=2, column=0, columnspan=2, sticky="ew")
        field = tk.Entry(path, textvariable=self.project, relief="flat", bg=LIGHT, fg=INK, width=53)
        field.pack(side="left", fill="x", expand=True, padx=8, pady=7)
        field.xview_moveto(1)
        button(path, "浏览…", self.browse, padx=10).pack(side="right")
        self.inputs = button(path, "打开题目目录", self.open_inputs, padx=8)
        self.inputs.pack(side="right")
        options = tk.Frame(panel,bg="white")
        options.grid(row=3,column=0,sticky="w",pady=(10,3))
        tk.Label(options,text="常用组合",fg=MUTED).pack(side="left")
        self.demo = button(options,"新建对比示例",self.create_demo,padx=8,pady=2)
        self.demo.pack(side="left",padx=12)
        self.assist = tk.OptionMenu(panel, self.entry, "数学建模室", "建模手辅助模式", "编程手辅助模式", "论文手辅助模式",
                                    command=lambda _: self.render())
        self.assist.configure(bg="white",relief="flat",width=19)
        self.assist.grid(row=3, column=1, sticky="e", pady=(10, 0))
        self.choices = {}
        for index, (title, counts) in enumerate(PRESETS.items()):
            item = button(panel, title, lambda c=counts: self.choose(c), pady=6, width=26)
            item.grid(row=4 + index // 2, column=index % 2, sticky="ew", pady=3,
                      padx=(0, 4) if index % 2 == 0 else (4, 0))
            self.choices[counts] = item

        tk.Label(panel, text="模型与席位分配", fg=MUTED).grid(row=7, column=0, sticky="w", pady=(14, 3))
        self.rows = []
        for index, label in enumerate(LABELS):
            row = tk.Frame(panel, bg="white")
            row.grid(row=8 + index, column=0, columnspan=2, sticky="ew", pady=3)
            tk.Label(row, text=label, width=21, anchor="w").pack(side="left")
            status = tk.Label(row)
            status.pack(side="left")
            if index == 2:
                button(row, "设置密钥", self.configure_key, padx=8).pack(side="left", padx=8)
            plus = button(row, "+", lambda i=index: self.adjust(i, 1), width=4)
            plus.pack(side="right")
            number = tk.Label(row, width=5, font=("Segoe UI", 11, "bold"))
            number.pack(side="right")
            minus = button(row, "−", lambda i=index: self.adjust(i, -1), width=4)
            minus.pack(side="right")
            self.rows.append((status, minus, number, plus))

        self.hint = tk.Label(panel, fg=MUTED, anchor="w")
        self.hint.grid(row=11, column=0, columnspan=2, sticky="ew", pady=(12, 9))
        self.launch = button(panel, "", self.start, pady=9)
        self.launch.configure(bg=TEAL, fg="white", disabledforeground="#cdd9d7")
        self.launch.grid(row=12, column=0, columnspan=2, sticky="ew")
        self.auto = tk.BooleanVar(value=True)
        self.wake = tk.Checkbutton(panel, text="提及自动唤醒（Codex 可写项目）", variable=self.auto, bg="white")
        self.wake.grid(row=13, column=0, sticky="w", pady=(8,0))
        self.test = button(panel, "四人原生协作测试", lambda: self.start(test=True), pady=5)
        self.test.grid(row=13, column=1, sticky="ew", pady=(8,0))
        self.coding = button(panel, "四人编程测试（独立目录）", lambda: self.start(test="coding"), pady=5)
        self.coding.grid(row=14, column=0, columnspan=2, sticky="ew", pady=(6,0))
        team_panel = tk.Frame(panel,bg="white")
        team_panel.grid(row=15,column=0,columnspan=2,sticky="ew",pady=(12,0))
        tk.Label(team_panel,text="队伍人数",fg=MUTED).pack(side="left")
        self.seat_picker = tk.OptionMenu(team_panel,self.seat_total,2,3,4,command=lambda _:self.render())
        self.seat_picker.pack(side="left",padx=(4,10))
        self.single = tk.StringVar(value="单模型…")
        options = {"仅 GPT":(1,0,0),"仅 Claude":(0,1,0),"仅 DeepSeek":(0,0,1)}
        def single_provider(selection):
            self.choose(options[selection],keep_size=True)
            self.single.set("单模型…")
        tk.OptionMenu(team_panel,self.single,*options,command=single_provider).pack(side="left",padx=6)
        self.assign_button = button(team_panel,"自定义分工…",self.assign_roles,padx=9)
        self.assign_button.pack(side="right")
        root.bind("<Escape>", lambda event: root.destroy())
        self.refresh()

    def create_demo(self):
        import demo_experiment
        project = ROOT.parent / ("建模对比示例-" + time.strftime("%Y%m%d-%H%M%S"))
        self.root.attributes("-disabled", True)
        self.hint.configure(text="正在新目录运行合成示例，4 个方案 × 5 组，不调用模型…")
        future = self.pool.submit(demo_experiment.run_example,project,model_room.STATE)
        self.root.after(250,self.check_demo,future,project)

    def check_demo(self,future,project):
        if not future.done():
            self.root.after(250,self.check_demo,future,project)
            return
        self.root.attributes("-disabled",False)
        if future.exception():
            self.render()
            messagebox.showerror("示例未完成",f"{future.exception()}\n项目位置 {project}",parent=self.root)
            return
        self.project.set(str(project))
        self.entry.set("编程手辅助模式")
        self.render()
        messagebox.showinfo("对比示例已完成",
            f"已选中新项目，第 1 问可查看排行榜。启动聊天室后无需再次派工。\n\n本机报告\n{project / 'results/q1_comparison.md'}",
            parent=self.root)

    def configure_key(self):
        key = simpledialog.askstring("DeepSeek 官方 API", "输入 API Key。确认后会发送一次简短测试请求，成功后加密保存。", show="*", parent=self.root)
        if not key or not key.strip():
            return
        self.root.attributes("-disabled", True)
        self.hint.configure(text="正在验证 DeepSeek API…")
        future = self.pool.submit(deepseek_key.verify_and_save, key.strip())
        self.root.after(150, self.check_key, future)

    def check_key(self, future):
        if not future.done():
            self.root.after(150, self.check_key, future)
            return
        self.root.attributes("-disabled", False)
        self.refresh()
        error = future.exception()
        if error:
            reason = str(error) if type(error) is ValueError else "请检查密钥、网络连接及本机加密权限。"
            messagebox.showerror("验证失败", reason, parent=self.root)
        else:
            messagebox.showinfo("DeepSeek", "模型已回复，密钥已加密保存。", parent=self.root)

    def open_inputs(self):
        try:
            path = Path(self.project.get().strip().strip('"'))
            if path == model_room.DEFAULT:
                path.mkdir(exist_ok=True)
            if not path.is_absolute() or not path.is_dir():
                raise ValueError("请先选择一个已有的项目文件夹。")
            model_room.prepare(path)
            os.startfile(str(path / "inputs"))
        except (OSError, ValueError) as error:
            messagebox.showerror("题目目录", str(error), parent=self.root)

    def switch_mode(self):
        if self.project.get() in (str(model_room.DEFAULT), str(DEFAULT_PROJECT)):
            self.project.set(str(model_room.DEFAULT if self.modeling.get() else DEFAULT_PROJECT))
        self.render()

    def browse(self):
        chosen = filedialog.askdirectory(parent=self.root, initialdir=self.project.get(), mustexist=True)
        if chosen:
            self.project.set(chosen)

    def refresh(self):
        self.available = detect_tools()
        if not any(self.counts[i] and self.available[i] for i in range(len(PROVIDERS))):
            self.counts = [int(ready) for ready in self.available]
        else:
            self.counts = [count if ready else 0 for count,ready in zip(self.counts,self.available)]
        self.coding.configure(state="normal" if all(self.available) and shutil.which("node") else "disabled")
        self.test.configure(state="normal" if all(self.available) else "disabled")
        self.render()

    def choose(self, counts, keep_size=False):
        self.counts = list(counts)
        if not keep_size:
            self.seat_total.set(max(2,sum(counts)))
        self.render()

    def adjust(self, index, delta):
        self.counts[index] += delta
        self.render()

    def plan(self):
        counts, defaults = team_roles.plan(self.counts,self.seat_total.get())
        choices = {key:name for key,name in self.assignment.items() if name in defaults["members"]}
        return team_roles.plan(counts,overrides=choices)

    def assign_roles(self):
        _, defaults = self.plan()
        window = tk.Toplevel(self.root)
        window.title("团队分工")
        window.transient(self.root)
        variables = {}
        for row,(key,label) in enumerate(team_roles.LABELS.items()):
            tk.Label(window,text=label).grid(row=row,column=0,padx=12,pady=4,sticky="w")
            options = defaults["members"]
            value = self.assignment.get(key)
            var = variables[key] = tk.StringVar(window,value=value if value in options else "自动")
            tk.OptionMenu(window,var,"自动",*options).grid(row=row,column=1,padx=12,pady=4,sticky="ew")
        tk.Label(window,text="自动总控优先 Claude、GPT（Codex）、DeepSeek。").grid(
            row=4,columnspan=2,padx=12,pady=4)
        tk.Label(window,text="编程手选 DeepSeek 时，请在本机手动运行实验。").grid(
            row=5,columnspan=2,padx=12)
        def save():
            self.assignment = {key:var.get() for key,var in variables.items() if var.get() != "自动"}
            window.destroy()
            self.render()
        button(window,"应用分工",save,padx=10).grid(row=6,columnspan=2,pady=8)
        window.grab_set()

    def render(self):
        for counts, item in self.choices.items():
            selected = counts == tuple(self.counts)
            item.configure(bg=TINT if selected else LIGHT, fg=TEAL if selected else INK)
        missing = []
        total = sum(self.counts)
        for index, (status, minus, number, plus) in enumerate(self.rows):
            count = self.counts[index]
            ready = self.available[index]
            if count and not ready:
                missing.append(("codex", "claude", "DeepSeek 密钥")[index])
            status.configure(text="已检测到" if ready else "未检测到", fg=TEAL if ready else "#a35317")
            number.configure(text=str(count))
            minus.configure(state="normal" if count else "disabled")
            plus.configure(state="normal" if not self.modeling.get() or total < 4 else "disabled")
        note = "提及 @deepseek 时，最近 12 条频道消息会作为上下文发给 DeepSeek。"
        if missing == ["DeepSeek 密钥"]:
            note = "请点击「设置密钥」，验证 DeepSeek 官方 API。"
        elif missing:
            note = "缺少 " + "、".join(missing) + "，安装后点「重新检测」或更换组合。"
        elif not total:
            note = "请至少选择一个智能体。"
        modeling = self.modeling.get()
        self.assist.configure(state="normal" if modeling else "disabled")
        self.demo.configure(state="normal" if modeling else "disabled")
        title = self.entry.get()
        self.heading.configure(text=title if modeling else "ModelTeam Studio")
        if modeling:
            self.auto.set(True)
        self.inputs.configure(state="normal" if modeling else "disabled")
        self.wake.configure(state="disabled" if modeling else "normal")
        valid = not modeling or total <= 4
        size = self.seat_total.get()
        providers = sum(count>0 for count in self.counts)
        valid = valid and (not modeling or providers <= size)
        self.seat_picker.configure(state="normal" if modeling else "disabled")
        self.assign_button.configure(state="normal" if modeling and total and valid else "disabled")
        if not valid:
            note = ("模型种类数超过席位数，请减少模型或增加队伍人数。"
                    if providers > size else "建模房间最多四个席位，请减少所选数量。")
        elif modeling and total and not missing:
            effective, team = self.plan()
            allocation = " / ".join(f"{label} × {n}" for label,n in zip(LABELS,effective) if n)
            note = f"总控 {team['leader']}  ·  {allocation}"
            if not team_roles.can_code(team["programmer"]):
                note += "  ·  本地实验需手动运行"
        self.hint.configure(text=note)
        self.launch.configure(text=f"打开{title} · {size} 席" if modeling else f"启动 {total} 个智能体并打开聊天室",
                              state="normal" if total and not missing and valid else "disabled")

    def start(self, test=False):
        value = self.project.get().strip().strip('"')
        if not value or not Path(value).is_absolute():
            messagebox.showerror("项目文件夹", "请选择一个项目文件夹或填写完整路径。")
            return
        self.root.attributes("-disabled", True)
        self.launch.configure(text="正在启动聊天室和智能体…")
        counts = (2, 1, 1) if test else tuple(self.counts)
        team = None
        if self.modeling.get() and not test:
            counts, team = self.plan()
        future = self.pool.submit(start_team, DEFAULT_PROJECT if test else Path(value).resolve(), counts,
                                  test or self.auto.get(), test, self.modeling.get(),
                                  self.entry.get()=="编程手辅助模式", self.entry.get()=="建模手辅助模式",
                                  self.entry.get()=="论文手辅助模式",team)
        self.root.after(150, self.check_launch, future)

    def check_launch(self, future):
        if not future.done():
            self.root.after(150, self.check_launch, future)
            return
        self.root.attributes("-disabled", False)
        if future.exception():
            messagebox.showerror("AgentChattr", str(future.exception()), parent=self.root)
            self.refresh()
        else:
            self.root.destroy()


if __name__ == "__main__":
    ctypes.windll.user32.SetProcessDPIAware()
    os.chdir(ROOT)
    window = tk.Tk()
    window.withdraw()
    entry = {"--programmer":"编程手辅助模式","--modeler":"建模手辅助模式","--paper":"论文手辅助模式"}.get(sys.argv[1]) if len(sys.argv)==2 else None
    if entry:
        sys.argv.pop()
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and not Path(sys.argv[1]).is_dir()):
        messagebox.showerror("AgentChattr", "请拖入一个项目文件夹，或直接双击启动。")
        sys.exit(1)
    menu = Menu(window, Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else DEFAULT_PROJECT)
    if entry:
        menu.entry.set(entry)
        menu.render()
    window.update_idletasks()
    window.resizable(False, False)
    window.deiconify()
    window.mainloop()
