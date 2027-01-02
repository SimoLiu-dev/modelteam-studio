#!/usr/bin/env python3
"""Build a portable ModelTeam Studio source bundle and SHA-256 checksum."""

import hashlib
import subprocess
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent
VERSION = (ROOT / "VERSION").read_text().strip()
OUT_NAME = f"modelteam-studio-{VERSION}"

# Files and dirs to include (relative to repo root)
INCLUDE_FILES = [
    "research.py","research_lab.py","research_diagnostics.py","research_excel.py","research_external.py","research_external_replay.py","research_code.py","research_history.py","research_team.py","research_artifacts.py","research_replay.py",
    "series.py","series_review.py","series_agents.py","series_rerun.py","series_report.py","series_replay.py","contest_intake.py","delivery.py","delivery_report.py","delivery_paths.py","knowledge.py","knowledge_vectors.py", "paper_workspace.py","paper_research.py","mcm_report.py","启动论文手模式.bat",
    "code_workspace.py","modeler.py","deep_review.py","model_debate.py","parallel_trial.py","启动建模手模式.bat",
    "bootstrap.py","一键安装.bat","启动聊天室.bat","启动编程手模式.bat","启动团队菜单.bat",
    "环境检测与修复.bat","创建桌面快捷方式.bat",
    "app.py", "archive.py", "room_io.py", "cooperation.py", "quality.py", "contest.py","contest_schedule.py", "model_board.py", "model_plot.py",
    "team_menu.py", "team_roles.py", "start_pair.py", "deepseek_key.py", "model_room.py",
    "solver.py", "programmer.py", "solver-requirements.txt", "model_task.md","plot_example.py","summary_chart.py","paper_math.py",
    "experiments.py", "experiment_plot.py", "repair.py", "demo_experiment.py", "starter.py", "study.py",
    "agents.py",
    "config_loader.py",
    "jobs.py",
    "mcp_bridge.py",
    "mcp_proxy.py",
    "registry.py",
    "router.py",
    "rules.py",
    "run.py",
    "session_engine.py",
    "session_store.py",
    "store.py",
    "schedules.py",
    "summaries.py",
    "wrapper.py",
    "wrapper_api.py",
    "wrapper_unix.py",
    "wrapper_windows.py",
    "open_chat.html",
    "config.toml",
    "config.local.toml.example",
    "requirements.txt",
    "README.md",
    "LICENSE",
    "VERSION",
]

INCLUDE_DIRS = [
    "static",
    "windows",
    "macos-linux",
    "session_templates",
    "docs",
]


def build():
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / OUT_NAME
        dest.mkdir()

        for f in INCLUDE_FILES:
            src = ROOT / f
            shutil.copy2(src, dest / f)

        # Only copy tracked assets. A local config, private upload or stray
        # test fixture in these folders must never enter the release archive.
        if (ROOT/".git").exists():
            listed=subprocess.check_output(["git","ls-files","-z","--",*INCLUDE_DIRS],cwd=ROOT)
            assets=[ROOT/p for p in listed.decode("utf8").split("\0") if p]
        else:
            assets=[p for d in INCLUDE_DIRS for p in (ROOT/d).rglob("*") if p.is_file()]
        for src in assets:
            if (src.resolve()!=src.absolute() or src.suffix.lower() in {".dpapi",".log",".pem",".key",".pyc"}
                    or src.name.startswith(".env") or src.name=="config.local.toml"):
                raise ValueError("Unsafe release file: "+src.name)
            target=dest/src.relative_to(ROOT)
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,target)

        out_path = ROOT / OUT_NAME
        shutil.make_archive(str(out_path), "zip", tmp, OUT_NAME)

    archive=Path(str(out_path)+".zip")
    checksum=hashlib.sha256(archive.read_bytes()).hexdigest()
    Path(str(archive)+".sha256").write_text(f"{checksum}  {archive.name}\n",encoding="ascii")
    print(f"Built {out_path}.zip")
    return f"{out_path}.zip"


if __name__ == "__main__":
    build()
