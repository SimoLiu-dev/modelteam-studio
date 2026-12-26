"""Release checks use only stdlib and never start a real agent."""
from pathlib import Path
import hashlib
import re
import subprocess
import zipfile

root=Path(__file__).resolve().parents[1]
release="modelteam-studio-"+(root/"VERSION").read_text().strip()
archive=root/(release+".zip")
assert hashlib.sha256(archive.read_bytes()).hexdigest()==Path(str(archive)+".sha256").read_text().split()[0]
tokens=re.compile(rb"sk-[A-Za-z0-9_-]{25,}|gh[pousr]_[a-zA-Z0-9]{30,}|-----BEGIN (?:RSA |OPENSSH )?PRIVATE KEY-----")
paths=subprocess.check_output(["git","ls-files","-z"],cwd=root).decode().split("\0")
for rel in filter(None,paths):
    p=root/rel
    assert not set(Path(rel).parts)&{".venv",".env","config.local.toml","data","uploads"},rel
    assert p.suffix not in (".dpapi",".pem",".key"),rel
    assert not tokens.search(p.read_bytes()),rel
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    files={n.removeprefix(release+"/") for n in z.namelist() if not n.endswith("/")}
    assert files<=set(paths),files-set(paths)
    for name in ["bootstrap.py","一键安装.bat","windows/bootstrap.bat","windows/menu.bat",
                 "modeler.py","deep_review.py","model_debate.py","parallel_trial.py","static/modeler.js","static/modeler.css","启动建模手模式.bat","docs/guides/建模手使用指南.md",
                 "static/index.html","static/studio.svg","cooperation.py","quality.py","contest.py","contest_schedule.py","static/contest.js","static/contest.css","static/cooperation.js","static/cooperation.css","static/model.css","static/model.js","docs/assets/modeler.png",
                 "model_plot.py","study.py","team_menu.py","solver.py","series_replay.py","summary_chart.py","paper_math.py","delivery_paths.py",
                 "series.py","series_review.py","series_agents.py","series_rerun.py","series_report.py","contest_intake.py","delivery.py","delivery_report.py","knowledge.py","knowledge_vectors.py","static/knowledge.js","static/knowledge.css","paper_workspace.py","mcm_report.py","team_roles.py","启动论文手模式.bat","static/paper.js","static/paper.css",
                 "docs/assets/paper-preview.png","docs/guides/论文手使用指南.md","docs/guides/整题自动交付.md",
                 "docs/assets/programmer-ide.png","code_workspace.py","static/ide.js","static/ide.css","static/vendor/ace-1.43.3/ace.js",
                 "static/vendor/ace-1.43.3/LICENSE","static/vendor/ace-1.43.3/mode-python.js",
                 "docs/assets/comparison-demo.png","static/programmer.js","docs/guides/建模室复核指南.md",
                 "docs/README.md","docs/README.upstream.md","docs/assets/workbench.png","LICENSE"]:
        assert name in files,name
    import tomllib
    clean=tomllib.loads(z.read(release+"/config.toml").decode())
    assert clean["defaults"]["deepseek"]["api_key_env"]=="DEEPSEEK_API_KEY"
    for name in files:
        assert z.read(release+"/"+name)==(root/name).read_bytes(),name
print("OK: release contents, checksum and basic sensitive-file checks",len(files))
