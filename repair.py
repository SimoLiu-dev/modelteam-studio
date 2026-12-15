"""Conservative syntax repairs for explicitly requested trusted project runs."""
import contextlib
from pathlib import Path
import re
import uuid

# Only rewrite an invalid token at the exact position reported by the parser.
PUNCT = str.maketrans("，：（）［］＝；＋－＊／％｛｝　",",:()[]=;+-*/%{} ")


def corrected(raw, name):
    current=raw
    changes=[]
    for _ in range(17):
        try:
            compile(current,name,"exec",dont_inherit=True)
            return current, changes
        except SyntaxError as exc:
            if not exc.offset or not exc.lineno or not exc.msg.startswith(("invalid character","invalid non-printable character")):
                return raw,[]
            try:
                source=current.decode("utf-8-sig")
                lines=source.splitlines(keepends=True)
                line=lines[exc.lineno-1]
                i=exc.offset-1
                char=line[i]
            except (UnicodeError,IndexError):
                return raw,[]
            if ord(char) not in PUNCT:
                return raw,[]
            lines[exc.lineno-1]=line[:i]+char.translate(PUNCT)+line[i+1:]
            current="".join(lines).encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf8")
            changes.append((exc.lineno,i+1))
    return raw,[]


def replace(path, data):
    tmp=path.with_name("."+uuid.uuid4().hex+".tmp")
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


@contextlib.contextmanager
def attempt(names,enabled):
    """Back up before a syntax-only patch. Roll back our changes if verification fails."""
    if not enabled:
        yield
        return
    from solver import checked_file
    root=Path.cwd().resolve()
    backup=root/"review"
    patched=[]
    try:
        for name in names:
            if not re.fullmatch(r"src/q[1-9][0-9]{0,2}_(?:solve|check|score|algo_[a-z][a-z0-9_]{0,19})\.py",name):
                raise ValueError("只允许修复本问的指定 Python 脚本")
            path=checked_file(root,name)
            if path.stat().st_size>1024*1024:
                continue
            original=path.read_bytes()
            new, changes=corrected(original,name)
            if not changes:
                continue
            if backup.resolve()!=backup or backup.is_symlink() or backup.is_junction():
                raise ValueError("review 必须为项目内普通目录")
            backup.mkdir(exist_ok=True)
            prefix=backup/(path.stem+"_"+uuid.uuid4().hex[:12])
            before=prefix.with_suffix(".py.bak")
            with before.open("xb") as f:
                f.write(original)
            if checked_file(root,name).read_bytes()!=original:
                raise ValueError("修复前脚本已改变，停止写入")
            replace(path,new)
            patched.append((name,original,new,prefix))
            print(f"已修复 {name} 的全角标点 {changes}，备份 {before.name}")
        yield
    except BaseException:
        for name,original,new,prefix in reversed(patched):
            path=checked_file(root,name)
            if path.read_bytes()==new:
                replace(path,original)
                print("运行未通过，已还原 "+name)
        raise
