"""Headless browser regression, with a synthetic workbook and no real GPT requests."""
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model_board import Board
import code_workspace

PAGE = r"""<!doctype html><meta charset="utf-8">
<link rel="stylesheet" href="/static/style.css">
<link rel="stylesheet" href="/static/programmer.css">
<link rel="stylesheet" href="/static/ide.css">
<button id="mm-open"></button><textarea id="input"></textarea>
<script>
window.channelList=['q1','q2'];
window.onerror=msg=>document.title='ERROR '+msg;
window.onunhandledrejection=e=>document.title='ERROR '+e.reason;
</script>
<script src="/static/vendor/ace-1.43.3/ace.js"></script>
<script src="/static/ide.js"></script>
<script src="/static/programmer.js"></script>
<script>
(async()=>{
    const $=id=>document.getElementById('ide-'+id);
    const check=(test,msg)=>{if(!test)throw Error(msg);};
    async function until(test,msg) {
        for(let i=0;i<150;i++) {
            if(test()) return;
            await new Promise(done=>setTimeout(done,20));
        }
        throw Error(msg);
    }
    document.getElementById('pg-open').click();
    await until(()=>$('path').textContent.includes('solve.py'),'open file');
    const editor=ace.edit('ide-editor');
    await until(()=>editor.session.getMode().$id==='ace/mode/python','load Python');
    if(location.search==='?preview') {document.title='PREVIEW';return;}
    const key=(key,extra={})=>editor.textInput.getElement().dispatchEvent(new KeyboardEvent('keydown',
        {key,...extra,bubbles:true,cancelable:true}));
    editor.navigateFileEnd();
    editor.execCommand('insertstring','np.me');
    check(!$('hints').hidden,'missing suggestions');
    key('Tab');
    check(editor.getValue().endsWith('np.mean('),'Tab completion');
    key('s',{ctrlKey:true});
    await until(()=>$('state').textContent==='已保存','save');
    editor.insert('temporary');
    window.confirm=()=>true;
    $('reload').click();
    await until(()=>editor.getValue().endsWith('np.mean('),'reload');
    editor.navigateFileEnd();
    $('question').value='测试';
    $('send').click();
    await until(()=>!$('send').disabled,'chat');
    check($('feed').textContent.includes('<img') && !$('feed').querySelector('img'),'unsafe output');
    $('complete').click();
    await until(()=>!$('send').disabled,'GPT completion');
    document.querySelector('.ide-preview button').click();
    check(editor.getValue().endsWith('np.mean(values)'),'apply GPT');
    editor.undo();
    check(editor.getValue().endsWith('np.mean('),'undo');
    editor.selection.selectLine();
    $('recommend').click();
    await until(()=>!$('send').disabled,'GPT review');
    editor.insert('different');
    document.querySelector('.ide-preview button').click();
    check(editor.getValue().endsWith('different') && $('feed').textContent.includes('已变化'),'stale review');
    $('new').click();
    $('create').querySelector('input').value='trial.py';
    $('create').requestSubmit();
    editor.insert('x=1');
    $('save').click();
    await until(()=>$('state').textContent==='已保存','new file');
    document.querySelector('[data-file="inputs/sample.csv"]').click();
    await until(()=>editor.getReadOnly(),'read-only');
    check($('save').disabled && !$('context').checked,'unsafe data defaults');
    $('experiment').click();
    check(document.getElementById('ide').hidden,'experiment switch');
    $('code').click();
    check($('tabs').children.length===3,'lost buffers');
    document.title='PASS';
})().catch(e=>document.title='FAIL '+e);
</script>"""


def main():
    chrome = os.getenv("CHROME") or shutil.which("chromium") or r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, socket.socket() as sock:
        project = Path(tmp)
        (project / "src").mkdir()
        (project / "inputs").mkdir()
        (project / "inputs/sample.csv").write_text("day,value\n"+"".join(f"{n},{n*3}\n" for n in range(1,16)))
        (project / "src/q1_solve.py").write_text(
            '"""Q1 · 计算滚动预测误差并核对样本范围。"""\n'
            'from pathlib import Path\n\nimport numpy as np\nimport pandas as pd\n\n\n'
            'def rolling_mae(series, window=7):\n'
            '    """使用历史窗口，避免把当天观测值纳入预测。"""\n'
            '    forecast = series.shift(1).rolling(window).mean()\n'
            '    errors = (series - forecast).abs().dropna()\n'
            '    if errors.empty:\n'
            '        raise ValueError("样本不足，请调整窗口")\n'
            '    return float(np.mean(errors))\n\n\n'
            'if __name__ == "__main__":\n'
            '    source = Path("inputs/sample.csv")\n'
            '    data = pd.read_csv(source).sort_values("day")\n'
            '    score = rolling_mae(data["value"])\n'
            '    print(f"MAE = {score:.4f}")\n\n', encoding="utf8")
        app = FastAPI()
        app.mount("/static", StaticFiles(directory=ROOT / "static"))
        code_workspace.install(app, Board(project, project, None))

        @app.get("/")
        def page():
            return HTMLResponse(PAGE)

        @app.post("/api/programmer/q1")
        def config():
            return HTMLResponse('{"detail":"isolated fixture"}', status_code=409)

        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        for _ in range(50):
            if server.started:
                break
            time.sleep(.05)
        try:
            with patch.object(code_workspace, "suggest", return_value={"answer": "<img>", "code": "values)"}):
                preview = len(sys.argv) > 1
                output = ["--screenshot=" + str(Path(sys.argv[1]).resolve())] if preview else ["--dump-dom"]
                command = [chrome, "--headless", "--disable-background-networking", "--disable-extensions",
                           "--no-first-run", "--no-default-browser-check", "--user-data-dir=" + str(project/"profile"),
                           "--window-size=1440,900", "--virtual-time-budget=9000", *output,
                           f"http://127.0.0.1:{port}/" + ("?preview" if preview else "")]
                run = subprocess.run(command, capture_output=True, timeout=45,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if run.returncode:
                    raise RuntimeError(run.stderr.decode(errors="replace")[-500:])
                if not preview:
                    title = re.search(r"<title>(.*?)</title>", run.stdout.decode("utf8"))
                    assert title and title[1] == "PASS", title and title[1]
                    assert (project/"src/trial.py").read_text()=="x=1"
                    assert (project/"src/q1_solve.py").read_text(encoding="utf8").endswith("np.mean(")
                    print("OK: Chromium editor, local suggestions, GPT preview/undo, stale guard, tabs and save")
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    main()
