"""Local durable writes and per-agent wake mailboxes. No network or model calls."""
import contextlib
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import time
import uuid

log = logging.getLogger(__name__)


def atomic(path, text, encoding="utf-8"):
    path = Path(path)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix="."+path.name+"-")
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(6):
            try:
                os.replace(name, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.025 * (attempt+1))
    finally:
        Path(name).unlink(missing_ok=True)


def quarantine(path):
    target = path.with_name(path.name+".corrupt-"+uuid.uuid4().hex)
    path.replace(target)
    log.error("Preserved unreadable state at %s", target)


def read_snapshot(path):
    """Windows may briefly deny a competing open during atomic replacement."""
    for attempt in range(6):
        try:
            return json.loads(path.read_text("utf8"))
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(.025 * (attempt+1))


def write_config(path, obj):
    if path.exists():
        old = path.read_text("utf-8")
        if not isinstance(json.loads(old), dict):
            raise ValueError("Invalid settings object")
        atomic(path.with_name(path.name+".bak"), old)
    atomic(path, json.dumps(obj, indent=2)+"\n")


@contextlib.contextmanager
def locked(path):
    # The OS releases this lock on process exit. Never lock the file being replaced.
    with open(str(path)+".lock", "a+b") as f:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        yield


def enqueue(path, entry):
    with locked(path):
        with path.open("a", encoding="utf8") as f:
            f.write(json.dumps(entry)+"\n")
            f.flush()
            os.fsync(f.fileno())


def take(path):
    """Move a batch to durable in-flight state. One consumer per registered slot."""
    pending = path.with_suffix(".pending")
    if not pending.exists() and not path.exists():
        return []
    with locked(path):
        if not pending.exists():
            if not path.exists() or not path.stat().st_size:
                return []
            path.replace(pending)
        try:
            rows = pending.read_text("utf8").splitlines(True)
            for line in rows:
                obj = json.loads(line)
                if (not isinstance(obj,dict) or not isinstance(obj.get("channel","general"),str)
                    or not isinstance(obj.get("prompt",""),str) or not isinstance(obj.get("job_id",0),int)) :
                    raise ValueError("bad wake")
            return rows
        except ValueError:
            quarantine(pending)
            return []


def finish(path, lines, reason=""):
    pending = path.with_suffix(".pending")
    with locked(path):
        rows = pending.read_text("utf8").splitlines(True)
        for line in lines:
            rows.remove(line)
        if reason:
            item = dict(time=time.time(), reason=reason, lines=lines,
                        channel=json.loads(lines[0]).get("channel","general"))
            atomic(path.with_suffix("."+uuid.uuid4().hex+".failed"),json.dumps(item))
        if rows:
            atomic(pending, "".join(rows))
        else:
            pending.unlink()


def failures(data):
    out=[]
    for path in sorted(data.glob("*_queue.*.failed"),key=lambda p:p.name):
        try:
            event=json.loads(path.read_text("utf8"))
            out.append(dict(id=path.name, agent=path.name.split("_queue.")[0],
                            channel=event["channel"],reason=event["reason"],time=event["time"]))
        except (OSError,ValueError,KeyError,TypeError):
            log.warning("Unable to read failure %s",path)
    return sorted(out,key=lambda r:r["time"],reverse=True)


def retry(data, key, discard=False):
    item=next((i for i in failures(data) if i["id"]==key),None)
    if not item:
        raise ValueError("已处理或找不到任务")
    path=data/key
    queue=data/(item["agent"]+"_queue.jsonl")
    with locked(queue):
        event=json.loads(path.read_text("utf8"))
        if not discard:
            previous=queue.read_text("utf8") if queue.exists() else ""
            atomic(queue,previous+"".join(event["lines"]))
        path.unlink()


def leader_model():
    import re
    try:
        settings = json.loads((Path.home()/".claude/settings.json").read_text("utf8"))
        name = os.getenv("ANTHROPIC_MODEL") or settings.get("model") or settings.get("env",{}).get("ANTHROPIC_MODEL")
        if isinstance(name,str) and not name.lower().startswith(("sk-","key-","token-")) and re.fullmatch(r"[a-zA-Z0-9_./:\[\]-]{1,80}",name):
            return name
    except (OSError,ValueError,AttributeError):
        pass
    return "未指定"

def local_path(value, config):
    if not isinstance(value,str) or value.startswith(("//",chr(92)*2)):
        return None
    try:
        root=Path(os.environ.get("AGENTCHATTR_MODEL_PROJECT") or os.environ.get("AGENTCHATTR_PROJECT_DIR") or Path.cwd()).resolve()
        upload=Path((config or {}).get("images",{}).get("upload_dir","./uploads")).resolve()
        p=(root/value).resolve()
        return p if p.is_relative_to(root) or p.is_relative_to(upload) else None
    except (OSError,ValueError,RuntimeError):
        return None


def peer_report_ready(path, channel, leader, peer, messages):
    """Identify a fresh reply to the only delegated seat in the current channel task."""
    wake_ids = {event.get("message_id") for event in messages if type(event.get("message_id")) is int}
    if not wake_ids:
        return False
    mentions_leader = re.compile(r"@"+re.escape(leader)+r"(?![\w-])",re.I)
    mentions_peer = re.compile(r"@"+re.escape(peer)+r"(?![\w-])",re.I)
    active = delegated = False
    report_id = None
    try:
        with path.open("rb") as stream:
            start = max(0,os.fstat(stream.fileno()).st_size-512*1024)
            stream.seek(start)
            if start:
                stream.readline()
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                try:
                    row = json.loads(line)
                except (ValueError,UnicodeError):
                    continue
                if (not isinstance(row,dict) or row.get("channel") != channel
                        or row.get("type") != "chat"
                        or (row.get("metadata") or {}).get("review_agent")):
                    continue
                sender, text = row.get("sender"), row.get("text","")
                if not isinstance(text,str) or sender == "system":
                    continue
                if sender == leader:
                    if text.lstrip().startswith("【阶段汇总】"):
                        active = delegated = False
                        report_id = None
                    elif active and mentions_peer.search(text):
                        delegated = True
                        report_id = None
                elif sender == peer:
                    if delegated and mentions_leader.search(text):
                        report_id = row.get("id")
                else:
                    active = bool(mentions_leader.search(text))
                    delegated = False
                    report_id = None
    except OSError:
        return False
    return report_id in wake_ids


class Delivery:
    """Observe the local durable log before retrying a single channel turn."""

    def __init__(self, path, sender, channel, messages, required_prefix=None):
        self.path = path
        self.sender = sender
        self.channel = channel
        self.review_key = messages[0].get("review_key") if messages else None
        self.turn_id = messages[0].get("turn_id") if messages else None
        self.required_prefix = required_prefix
        ids = [row.get("message_id") for row in messages]
        self.after_id = max(ids) if ids and all(type(i) is int for i in ids) else None
        self.started = time.time()
        self.position = 0
        self.file_id = None
        self.confirmed = False

    def sent(self):
        if self.confirmed:
            return True
        try:
            with self.path.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                file_id = stat.st_dev, stat.st_ino
                if file_id != self.file_id or stat.st_size < self.position:
                    self.position, self.file_id = 0, file_id
                stream.seek(self.position)
                while line := stream.readline():
                    if not line.endswith(b"\n"):
                        break
                    self.position = stream.tell()
                    try:
                        row = json.loads(line)
                        if row["sender"] != self.sender or row["channel"] != self.channel:
                            continue
                        if row["type"] not in ("chat", "decision"):
                            continue
                        if self.turn_id:
                            if (row.get("metadata") or {}).get("turn_id") != self.turn_id:
                                continue
                            self.confirmed = True
                            return True
                        if self.review_key:
                            if not row.get("text", "").startswith(self.review_key):
                                continue
                        elif (row.get("metadata") or {}).get("review_agent"):
                            continue
                        if self.required_prefix and not row.get("text","").lstrip().startswith(self.required_prefix):
                            continue
                        if (row["id"] > self.after_id if self.after_id is not None
                                else row["timestamp"] >= self.started):
                            self.confirmed = True
                            break
                    except (KeyError, ValueError, TypeError):
                        continue
        except FileNotFoundError:
            pass
        return self.confirmed
