"""Optional multilingual E5 on CPU. No network calls except explicit --install."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import threading

HOME = Path(__file__).resolve().parent / ".venv" / "kb-e5"
REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
FILES = {
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    "onnx/model_quantized.onnx": "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
}
VERSION = REVISION + "-mean-v1"
_lock = threading.Lock()
_instance = None


def verified(path, expected):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def install():
    from urllib.request import urlopen
    import shutil
    HOME.mkdir(exist_ok=True, parents=True)
    if not (HOME/"lib"/"onnxruntime").exists():
        subprocess.run([sys.executable, "-m", "pip", "install", "--only-binary=:all:",
                        "--target", str(HOME/"lib"), "onnxruntime==1.24.4",
                        "tokenizers==0.22.2", "numpy>=2.3,<3"], check=True)
    for name, digest in FILES.items():
        target = HOME/Path(name).name
        if verified(target, digest):
            continue
        tmp = target.with_suffix(".download")
        url = f"https://huggingface.co/Xenova/multilingual-e5-small/resolve/{REVISION}/{name}"
        with urlopen(url, timeout=120) as source, tmp.open("wb") as out:
            shutil.copyfileobj(source, out)
        if not verified(tmp, digest):
            raise ValueError("下载文件指纹不匹配，请重试")
        os.replace(tmp, target)
    print("本地 E5 向量维度", len(encoder().encode(["query: 测试"])[0]))


def available():
    return (HOME/"lib"/"onnxruntime").is_dir() and all((HOME/Path(n).name).is_file() for n in FILES)


def encoder():
    global _instance
    with _lock:
        if _instance is None:
            _instance = Encoder()
        return _instance


class Encoder:
    def __init__(self):
        if not all(verified(HOME/Path(n).name, digest) for n,digest in FILES.items()):
            raise ValueError("模型校验失败")
        # Append so the optional packages cannot override the server's dependencies.
        if str(HOME/"lib") not in sys.path:
            sys.path.append(str(HOME/"lib"))
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.np = np
        self.tokenizer = Tokenizer.from_file(str(HOME/"tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512, stride=48)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(HOME/"model_quantized.onnx"), opts,
                                             providers=["CPUExecutionProvider"])
        self.lock = threading.Lock()

    def encode(self, texts):
        np = self.np
        vectors = []
        with self.lock:
            for item in self.tokenizer.encode_batch(texts):
                windows = []
                for part in [item,*item.overflowing]:
                    ids = np.array([part.ids],dtype=np.int64)
                    mask = np.array([part.attention_mask],dtype=np.int64)
                    args = {"input_ids":ids,"attention_mask":mask,"token_type_ids":np.zeros_like(ids)}
                    hidden = self.session.run(None,{k.name:args[k.name] for k in self.session.get_inputs()})[0]
                    windows.append(hidden[0,mask[0].astype(bool)].mean(axis=0))
                vec = np.mean(windows,axis=0)
                vectors.append(vec/max(np.linalg.norm(vec),1e-9))
        return np.stack(vectors)


if __name__ == "__main__" and sys.argv[1:] == ["--install"]:
    install()
