"""Launch two interactive Codex sessions and their local chat room on Windows."""
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ROOM = "http://127.0.0.1:8300/"
PYTHON = [str(Path(sys.executable).with_name("python.exe")), "-X", "utf8"]


def locate_codex():
    # Desktop-bundled Codex needs its parent app's provisioning service.
    standalone = (Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
                  / "AgentChattr/cli/node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin")
    if (standalone / "codex.exe").is_file() and (standalone.parents[5] / "package-lock.json").is_file():
        if os.environ["PATH"].split(os.pathsep)[0] != str(standalone):
            os.environ["PATH"] = str(standalone) + os.pathsep + os.environ["PATH"]
        return
    if shutil.which("codex"):
        return
    # The desktop app's bundled CLI may only be on PATH inside Codex.
    bundled = Path(r"C:\Program Files\WindowsApps\OpenAI.Codex_26.1209.5187.0_x64__2p2nqsd0c76g0\app\resources\codex.exe")
    if not bundled.is_file():
        result = subprocess.check_output([
            "powershell.exe", "-NoProfile", "-Command",
            "(Get-AppxPackage -Name OpenAI.Codex).InstallLocation"
        ], text=True, creationflags=subprocess.CREATE_NO_WINDOW).strip()
        if not result:
            raise RuntimeError("找不到 Codex，请检查桌面应用或 Codex CLI。")
        bundled = Path(result) / "app" / "resources" / "codex.exe"
    if not bundled.is_file():
        raise FileNotFoundError(bundled)
    os.environ["PATH"] = str(bundled.parent) + os.pathsep + os.environ["PATH"]


def room_ready():
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with client.open(ROOM, timeout=1) as response:
            page = response.read(8192)
            if b"<title>agentchattr</title>" not in page and b'<meta name="application-name" content="agentchattr">' not in page:
                raise RuntimeError("8300 端口已被其他应用占用。")
        return True
    except OSError:
        return False


def ensure_room():
    if room_ready():
        return
    server = subprocess.Popen(PYTHON + ["run.py"], creationflags=subprocess.CREATE_NEW_CONSOLE)
    for _ in range(60):
        if room_ready():
            return
        if server.poll() is not None:
            break
        time.sleep(0.5)
    raise RuntimeError("聊天室启动失败，请检查 8200、8201 和 8300 端口。")


def main():
    locate_codex()
    project = ROOT.parent / "AgentChattr-workspace"
    if len(sys.argv) == 1:
        project.mkdir(exist_ok=True)
    elif len(sys.argv) == 2 and Path(sys.argv[1]).is_dir():
        project = Path(sys.argv[1]).resolve()
    else:
        raise ValueError("请拖入一个项目文件夹，或直接双击启动。")
    os.chdir(ROOT)
    ensure_room()
    command = PYTHON + ["wrapper.py", "codex", "--no-restart", "-C", str(project)]
    for _ in range(2):
        agent = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE)
        time.sleep(1.5)
        if agent.poll() is not None:
            raise RuntimeError("Codex 提前退出，请在终端检查 codex login status。")
    webbrowser.open(ROOM)


if __name__ == "__main__":
    main()
