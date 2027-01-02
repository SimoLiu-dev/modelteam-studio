"""Read one visible, values-only worksheet into an explicit immutable project snapshot."""
import csv
from datetime import date, datetime, time
import io
import json
from pathlib import Path
import subprocess
import sys
import zipfile


def read_sheet(raw, name, header=0, sort_dates=True):
    import openpyxl
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.infolist())>1500 or sum(f.file_size for f in archive.infolist())>24*1024*1024:
            raise ValueError("工作簿解压后过大，请拆分工作表")
    book=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,keep_links=False,data_only=False)
    try:
        visible=[s.title for s in book.worksheets if s.sheet_state=="visible"]
        if not visible:
            raise ValueError("工作簿没有可见工作表")
        if name is None:
            return dict(sheets=visible)
        if name not in visible:
            raise ValueError("请重新选择可见工作表")
        sheet=book[name]
        if (sheet.max_row or 0)>20001 or (sheet.max_column or 0)>64:
            raise ValueError("工作表上限为 2 万行数据、64 列")
        require_header=type(header) is int and 0<=header<=30
        if not require_header or type(sort_dates) is not bool:
            raise ValueError("表头行须为自动识别或 1–30，排序设置须为布尔值")
        values=[]
        sheet.reset_dimensions()
        width=0
        for i,row in enumerate(sheet.iter_rows()):
            width=max(width,len(row))
            if width>64 or i>=20030 or width*(i+1)>400000:
                raise ValueError("工作表数据超出规模限制")
            cells=[]
            for cell in row:
                if cell.data_type in ("f","e"):
                    raise ValueError(f"第 {i+1} 行含公式或错误，请先另存为数值表")
                v=cell.value
                if isinstance(v,datetime) and v.time()==time.min:
                    v=v.date()
                cells.append(v)
            values.append(cells)
        values=[row+[None]*(width-len(row)) for row in values]
        def empty(v):
            return v is None or isinstance(v,str) and not v.strip()
        def candidate(i):
            if not 0<=i<len(values)-1:
                return None
            data=values[i+1:]
            active=[j for j in range(width) if not empty(values[i][j]) or any(not empty(row[j]) for row in data)]
            if not 2<=len(active)<=64:
                return None
            names=[values[i][j] for j in active]
            if not all(isinstance(n,str) and n.strip() and len(n.strip())<=80 for n in names):
                return None
            names=[n.strip() for n in names]
            if len(set(names))!=len(names):
                return None
            return active,names
        index=header-1 if header else 0
        if header:
            selected=candidate(index)
        else:
            selected=candidate(0)
            if selected is None:
                # A skipped title row must have only sparse text. Stop before any numerical data.
                for index in range(1,min(30,len(values))):
                    preceding=values[index-1]
                    used=[v for v in preceding if not empty(v)]
                    if any(not isinstance(v,str) for v in used) or len(used)>2:
                        break
                    selected=candidate(index)
                    if selected is not None:
                        break
        if selected is None:
            raise ValueError("无法识别唯一完整表头，请手动指定表头行，或整理多级合并表头")
        active,names=selected
        rows=[[row[j] for j in active] for row in values[index+1:]]
        dropped=sum(all(empty(v) for v in row) for row in rows)
        rows=[row for row in rows if any(not empty(v) for v in row)]
        if not rows or len(rows)>20000:
            raise ValueError("工作表没有数据或超过 2 万行")
        columns=[j for j in range(len(names)) if all(type(row[j]) is date for row in rows)]
        sorted_by=None
        if sort_dates and len(columns)==1:
            j=columns[0]
            if all(left[j]>right[j] for left,right in zip(rows,rows[1:])) and len(rows)>1:
                rows.reverse()
                sorted_by=names[j]
        output=io.StringIO(newline="")
        writer=csv.writer(output,lineterminator="\r\n")
        writer.writerow(names)
        for row in rows:
            writer.writerow(row)
            if output.tell()>4*1024*1024:
                raise ValueError("转换结果超过 4 MiB")
        return dict(csv=output.getvalue(), layout=dict(headerRow=index+1, droppedColumns=width-len(active),
                    droppedBlankRows=dropped, sortedBy=sorted_by, originalColumns=active))
    finally:
        book.close()


def handle(board,body):
    from solver import ENV
    import research
    from research_lab import profile
    source=body.get("source")
    files=board.files()
    research.require(isinstance(source,str) and source.startswith("inputs/") and source in files and
                     source.lower().endswith(".xlsx"),"请从 inputs 选择 XLSX 文件")
    research.require(ENV.is_file(),"请先安装本机求解环境")
    raw=research.snapshot(files[source])
    name=body.get("sheet") if body["action"]!="sheets" else None
    if body["action"]!="sheets":
        research.require(isinstance(name,str) and 1<=len(name)<=64,"请选择一张工作表")
    header=body.get("headerRow",0)
    sort_dates=body.get("sortDates",True)
    research.require(type(header) is int and 0<=header<=30 and type(sort_dates) is bool,"表头或排序设置无效")
    try:
        child=subprocess.run([str(ENV),"-I","-X","utf8",str(Path(__file__).resolve()),json.dumps([name,header,sort_dates])],
                             input=raw,capture_output=True,timeout=18,check=True)
        payload=json.loads(child.stdout)
    except (subprocess.SubprocessError,ValueError) as exc:
        raise ValueError("工作簿读取失败，请核对求解环境或拆分文件") from exc
    research.require("error" not in payload,payload.get("error","工作簿异常"))
    if name is None:
        return payload
    data=payload["csv"].encode("utf8")
    research.require(len(data)<=research.LIMIT,"转换结果超过 4 MiB")
    headers,rows=research.table(data)
    # Keep the portable artifact as plain CSV; never use workbook names as paths.
    sha=research.digest(raw)
    token=research.digest([source,sha,name,header,sort_dates,payload["layout"],research.digest(data)])
    rel="inputs/sheet_"+token[:16]+".csv"
    if body["action"]=="sheet-preview":
        return dict(source=source,sheet=name,sha256=sha,token=token,target=rel,rows=len(rows),layout=payload["layout"],
                    **profile(headers,rows))
    research.require(body.get("token")==token and board.files().get(source)==files[source]
                     and research.snapshot(files[source])==raw,"工作表已变化，请重新预览")
    dest=board.project/rel
    research.require(not dest.parent.is_symlink() and not dest.parent.is_junction() and
                     dest.parent.resolve()==files[source].parent.resolve(),"输入目录异常")
    try:
        with dest.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        research.require(board.files().get(rel)==dest and research.snapshot(dest)==data,"同名快照已变化，未覆盖")
    import room_io
    metadata=dict(schema=1,source=source,sourceHash=sha,sheet=name,header=header,sortDates=sort_dates,
                  target=rel,targetHash=research.digest(data),layout=payload["layout"])
    audit=board.project/"review"/(Path(rel).stem+"_import.json")
    research.require(not audit.parent.is_symlink() and not audit.parent.is_junction(),"导入回执目录异常")
    audit.parent.mkdir(exist_ok=True)
    if audit.parent.is_dir():
        research.require(not audit.is_symlink(),"导入回执路径异常")
        if audit.exists():
            research.require(room_io.read_snapshot(audit)==metadata,"导入回执已变化，请核对")
        else:
            room_io.atomic(audit,research.encode(metadata))
    return dict(source=rel,sha256=metadata["targetHash"],layout=payload["layout"])


if __name__=="__main__":
    try:
        answer=read_sheet(sys.stdin.buffer.read(),*json.loads(sys.argv[1]))
    except ValueError as exc:
        answer=dict(error=str(exc)[:120])
    except Exception:
        answer=dict(error="无法解析工作簿，请检查文件与 openpyxl 环境")
    print(json.dumps(answer,ensure_ascii=False))
