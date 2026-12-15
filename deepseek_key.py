"""Windows account-scoped credential storage for AgentChattr."""
import json
import os
from pathlib import Path
import tempfile
import urllib.error
import urllib.request

import win32crypt
import pywintypes
from config_loader import load_config

KEY_FILE = Path(__file__).resolve().parent / "data" / "deepseek.dpapi"


def get_key():
    if KEY_FILE.exists():
        try:
            return win32crypt.CryptUnprotectData(KEY_FILE.read_bytes(), None, None, None, 1)[1].decode()
        except (OSError, pywintypes.error):
            pass
    return os.getenv("DEEPSEEK_API_KEY", "").strip()


def verify_and_save(key):
    config = load_config()["agents"]["deepseek"]
    if config["base_url"] != "https://api.deepseek.com":
        raise ValueError("请检查 DeepSeek 官方 API 地址。")
    payload = {"model": config["model"], "messages": [{"role": "user", "content": "Reply OK."}],
               "thinking": {"type": "disabled"}, "max_tokens": 8}
    request = urllib.request.Request(config["base_url"] + "/chat/completions",
        data=json.dumps(payload).encode(), headers={"Authorization": "Bearer " + key,
                                                   "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if not json.load(response)["choices"][0]["message"]["content"].strip():
                raise ValueError("模型未返回内容。")
    except urllib.error.HTTPError as exc:
        errors = {401: "密钥无效", 402: "账户余额不足", 429: "请求过于频繁"}
        raise ValueError(errors.get(exc.code, f"DeepSeek 请求失败（HTTP {exc.code}）")) from None
    encrypted = win32crypt.CryptProtectData(key.encode(), "AgentChattr DeepSeek", None, None, None, 1)
    KEY_FILE.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=KEY_FILE.parent, delete=False) as tmp:
        tmp.write(encrypted)
    os.replace(tmp.name, KEY_FILE)
