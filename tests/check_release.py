"""Release checks use only stdlib and never start a real agent."""
from pathlib import Path
import hashlib
import importlib.util
import re
import subprocess
import zipfile

root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("build_release",root/"build_release.py")
build_release=importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_release)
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
    required=[*build_release.INCLUDE_FILES,
              "windows/bootstrap.bat","windows/menu.bat",
              "static/index.html","static/studio.svg","static/modeler.js","static/modeler.css",
              "static/contest.js","static/contest.css","static/cooperation.js","static/cooperation.css",
              "static/model.css","static/model.js","static/knowledge.js","static/knowledge.css",
              "static/paper.js","static/paper.css","static/ide.js","static/ide.css","static/programmer.js",
              "static/vendor/ace-1.43.3/ace.js","static/vendor/ace-1.43.3/LICENSE",
              "static/vendor/ace-1.43.3/mode-python.js",
              "docs/README.md","docs/README.upstream.md","docs/assets/workbench.png",
              "docs/assets/modeler.png","docs/assets/paper-preview.png","docs/assets/programmer-ide.png",
              "docs/assets/comparison-demo.png","docs/guides/建模手使用指南.md",
              "docs/guides/论文手使用指南.md","docs/guides/整题自动交付.md","docs/guides/建模室复核指南.md"]
    for name in required:
        assert name in files,name
    import tomllib
    clean=tomllib.loads(z.read(release+"/config.toml").decode())
    assert clean["defaults"]["deepseek"]["api_key_env"]=="DEEPSEEK_API_KEY"
    for name in files:
        assert z.read(release+"/"+name)==(root/name).read_bytes(),name
print("OK: release contents, checksum and basic sensitive-file checks",len(files))
