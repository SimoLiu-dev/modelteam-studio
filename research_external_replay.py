"""Explicit, version-bound replay of a reviewed local forecasting script."""
import subprocess
import tempfile
from pathlib import Path
import time

import research
import research_external
import room_io

TIMEOUT=60


def path(board,q):
    return board.project/"review"/f"{q}_forecast_replay.json"


def base_record(info):
    return dict(schema=1,question=info["question"],version=info["version"],
                hashes=info["hashes"],timeout=TIMEOUT)


def current(board,q,info):
    if not info:
        return None
    p=path(board,q)
    if not p.is_file() or p.is_symlink() or p.parent.is_symlink() or p.parent.is_junction():
        return None
    try:
        record=room_io.read_snapshot(p)
        base=base_record(info)
        if record==dict(base,decision="一致",code=0,outputHashes={
                rel:info["hashes"][rel] for rel in (info["descriptor"],info["definition"]["backtest"])}):
            return record
    except (ValueError,OSError,TypeError):
        pass
    return None


def replay(board,q,body):
    from solver import ENV,checked_file,child_env
    info=research_external.current(board,q)
    research.require(info,"请先登记仍有效的独立预测证据")
    research.require(body.get("version")==info["version"] and body.get("confirmed") is True,
                     "请确认执行当前已审阅的预测程序")
    research.require(ENV.is_file(),"请先安装本机求解环境")
    dest=path(board,q)
    research.require(not dest.is_symlink() and not dest.parent.is_symlink() and not dest.parent.is_junction(),
                     "复跑回执路径异常")
    definition=info["definition"]
    source,script=(definition[k] for k in ("source","script"))
    output_names=(info["descriptor"],definition["backtest"])
    files=board.files()
    # Only the registered source and script enter the fresh directory; no old
    # output is copied. An ordinary Python process still has OS user permissions.
    with tempfile.TemporaryDirectory(prefix="modelteam-forecast-") as folder:
        root=Path(folder).resolve()
        for relative in (source,script,*output_names):
            (root/relative).parent.mkdir(parents=True,exist_ok=True)
        for name in (source,script):
            content=research.snapshot(files[name])
            research.require(research.digest(content)==info["hashes"][name],"复跑输入已变化，请重新登记")
            (root/name).write_bytes(content)
        tick=time.monotonic()
        try:
            result=subprocess.run([str(ENV),"-I","-B","-X","utf8",script],cwd=root,env=child_env(root,42),
                                  stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  timeout=TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("独立预测复跑超过 60 秒，尚未生成成功回执") from exc
        if result.returncode:
            raise ValueError(f"独立预测复跑退出码 {result.returncode}，请检查程序")
        actual={}
        for name in output_names:
            file=checked_file(root,name)
            actual[name]=research.digest(research.snapshot(file))
        for name in output_names:
            if actual[name]!=info["hashes"][name]:
                raise ValueError("复跑输出指纹不一致："+name+"，请核对随机性、依赖及模型")
        for name in (source,script):
            content=research.snapshot(checked_file(root,name))
            research.require(research.digest(content)==info["hashes"][name],"复跑程序修改了源表或自己的脚本")
    research.require(research_external.current(board,q)==info,"复跑期间已登记证据发生变化，请重新核对")
    result=dict(base_record(info),decision="一致",code=0,outputHashes=actual)
    room_io.atomic(dest,research.encode(result))
    return dict(result,seconds=round(time.monotonic()-tick,3))
