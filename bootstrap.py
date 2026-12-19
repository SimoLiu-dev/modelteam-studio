"""Windows setup and health checks. Uses only the standard library."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
CHAT=ROOT/".venv"
SOLVER=CHAT/"solver"
CHECKS={
    CHAT:("requirements.txt","import fastapi,uvicorn,mcp.server.fastmcp,win32api,websockets,docx,pypdf,latex2mathml,mathml2omml"),
    SOLVER:("solver-requirements.txt","import numpy,pandas,scipy,openpyxl,model_plot; model_plot.style()"),
}


def probe(env):
    exe=env/"Scripts/python.exe"
    if not exe.is_file():
        print("缺少环境",env)
        return False
    script="import sys; assert sys.version_info >= (3,12), 'Python 3.12+'; "+CHECKS[env][1]
    return subprocess.run([exe,"-X","utf8","-c",script],cwd=ROOT).returncode==0


def ensure(env,mode):
    exe=env/"Scripts/python.exe"
    if probe(env) and mode!="install":
        print("可用",exe)
        return True
    if mode=="check":
        return False
    if sys.version_info<(3,12):
        raise ValueError("请安装 64 位 Python 3.12 或更新版本，并启用 PATH 与 Tcl/Tk。")
    if env.resolve()!=env or env.is_symlink() or env.is_junction():
        raise ValueError("请使用本地虚拟环境目录。")
    if not exe.exists():
        subprocess.run([sys.executable,"-m","venv",env],check=True)
    if not (env/"pyvenv.cfg").is_file():
        raise ValueError("无法确认虚拟环境，已停止安装。")
    subprocess.run([exe,"-c","import sys; assert sys.prefix != sys.base_prefix and sys.version_info >= (3,12)"],check=True)
    if subprocess.run([exe,"-m","pip","--version"]).returncode:
        subprocess.run([exe,"-m","ensurepip","--upgrade"],check=True)
    subprocess.run([exe,"-m","pip","install","--disable-pip-version-check","-r",ROOT/CHECKS[env][0]],check=True)
    subprocess.run([exe,"-m","pip","check"],check=True)
    return probe(env)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=["install","check","repair","chat","menu","programmer","modeler","paper"])
    args=parser.parse_args()
    mode=args.mode
    environments=[CHAT] if mode=="chat" else [CHAT,SOLVER]
    ready=[ensure(env,mode) for env in environments]
    if mode!="chat":
        for name in ("codex","claude"):
            print(name,shutil.which(name) or "未找到，运行示例时可忽略")
        if ready[0]:
            ready.append(subprocess.run([CHAT/"Scripts/python.exe","-c","import tkinter,team_menu"],cwd=ROOT).returncode==0)
    if not all(ready):
        raise ValueError("环境不完整。请检查 Python 版本、网络及上方错误，然后运行环境检测与修复。")
    if mode in ("menu","programmer","modeler","paper"):
        extra=["--"+mode] if mode!="menu" else []
        subprocess.run([CHAT/"Scripts/python.exe","-X","utf8","team_menu.py",*extra],cwd=ROOT,check=True)
    print("ModelTeam Studio · 检查通过")


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,subprocess.CalledProcessError) as exc:
        sys.exit("ModelTeam Studio · "+str(exc))
