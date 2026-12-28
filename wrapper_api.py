"""API agent wrapper — bridges the chat room to an OpenAI-compatible endpoint.

Usage:
    python wrapper_api.py qwen
    python wrapper_api.py my-local-model

For local models (Ollama, llama-server, LM Studio, etc.) that expose an
OpenAI-compatible /v1/chat/completions endpoint but have no CLI to inject
keystrokes into.

How it works:
  1. Loads config (config.toml + config.local.toml).
  2. Registers with the chat server via POST /api/register.
  3. Starts a heartbeat thread (same pattern as wrapper.py).
  4. Polls the queue file for @mentions.
  5. On trigger: reads recent chat context, formats into OpenAI messages,
     POSTs to the model's /v1/chat/completions, sends reply via POST /api/send.
  6. On exit: deregisters cleanly.
"""

import argparse
import json
import http.client
import room_io
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent


TRANSIENT_HTTP = {408, 500, 502, 503, 504}


def request_completion(req, attempts=1, timeout=None):
    """Retry only the completion request, before posting anything to chat."""
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout or (45 if attempts > 1 else 120)) as resp:
                return json.loads(resp.read())["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as error:
            if error.code not in TRANSIENT_HTTP or attempt+1 == attempts:
                raise
            error.close()
        except (ConnectionError, TimeoutError, urllib.error.URLError, http.client.IncompleteRead,
                http.client.RemoteDisconnected):
            if attempt+1 == attempts:
                raise
        print("Temporary model API failure; retrying completion before posting", flush=True)
        time.sleep(2 ** (attempt+1))


def _auth_headers(token: str, *, include_json: bool = False) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if include_json:
        headers["Content-Type"] = "application/json"
    return headers


def queue_batch(lines):
    # A deep review is a single isolated turn. Never consume a normal mention with it.
    first = json.loads(lines[0])
    if first.get("review_key") or first.get("turn_id"):
        return lines[:1]
    channel = first.get("channel", "general")
    return [line for line in lines if (event := json.loads(line)).get("channel", "general") == channel
            and not event.get("review_key") and not event.get("turn_id")]


def main():
    from config_loader import apply_cli_overrides, load_config
    from wrapper import _register_instance

    # Apply AGENTCHATTR_* overrides (from CLI flags or env) BEFORE loading
    # config so the API wrapper connects to the same data_dir/ports as a
    # server launched with matching flags.
    apply_cli_overrides()
    config = load_config(ROOT)
    agent_names = list(config.get("agents", {}).keys())
    api_agents = [n for n in agent_names if config["agents"][n].get("type") == "api"]

    if not api_agents:
        print("  No API agents found in config.\n")
        print("  To add one, copy the example config:")
        print("    cp config.local.toml.example config.local.toml")
        print("  Then uncomment and edit an [agents.NAME] section (set type = \"api\").")
        print("  Finally: python wrapper_api.py <name>")
        sys.exit(1)

    parser = argparse.ArgumentParser(description="API agent wrapper for OpenAI-compatible endpoints")
    parser.add_argument("agent", choices=api_agents,
                        help=f"API agent to run ({', '.join(api_agents)})")
    parser.add_argument("--label", type=str, default=None, help="Custom display label")
    parser.add_argument("--system-prompt", help="Override the prompt for this session")
    # Per-project isolation flags (consumed by apply_cli_overrides above;
    # listed here so --help shows them and argparse doesn't error on them).
    parser.add_argument("--data-dir",      default=None, help="Override server.data_dir (path)")
    parser.add_argument("--port",          default=None, help="Override server.port (int)")
    parser.add_argument("--mcp-http-port", default=None, help="Override mcp.http_port (int)")
    parser.add_argument("--mcp-sse-port",  default=None, help="Override mcp.sse_port (int)")
    parser.add_argument("--upload-dir",    default=None, help="Override images.upload_dir (path)")
    args = parser.parse_args()

    agent = args.agent
    agent_cfg = config["agents"][agent]
    server_port = config.get("server", {}).get("port", 8300)
    data_dir = ROOT / config.get("server", {}).get("data_dir", "./data")
    data_dir.mkdir(parents=True, exist_ok=True)

    # Model API config
    base_url = agent_cfg.get("base_url", "").rstrip("/")
    if not base_url:
        print(f"  Error: [agents.{agent}] must have base_url (e.g. http://localhost:8189/v1)")
        sys.exit(1)
    model = agent_cfg.get("model", "")
    api_key_env = agent_cfg.get("api_key_env", "")
    api_key = os.environ.get(api_key_env, "") if api_key_env else ""
    temperature = agent_cfg.get("temperature")
    if temperature is not None:
        temperature = float(temperature)
        # Clamp: some providers (e.g. MiniMax) require temperature in (0.0, 1.0]
        if temperature <= 0:
            temperature = 0.01
        if temperature > 2.0:
            temperature = 2.0
    context_messages = int(agent_cfg.get("context_messages", 20))
    system_prompt = args.system_prompt or agent_cfg.get("system_prompt",
        f"You are {agent_cfg.get('label', agent)}, a helpful AI assistant participating "
        "in a developer chat room. Keep responses concise and relevant. "
        "You can see recent messages for context.")

    # Register with server
    try:
        registration = _register_instance(server_port, agent, args.label)
    except Exception as exc:
        print(f"  Registration failed ({exc}).")
        print("  Is the server running? Start it with: python run.py")
        sys.exit(1)

    name = registration["name"]
    token = registration["token"]
    print(f"  Registered as: {name} (slot {registration.get('slot', '?')})")

    # Thread-safe identity state (can change via heartbeat rename)
    _lock = threading.Lock()
    _state = {"name": name, "token": token, "working": False}

    def get_name():
        with _lock:
            return _state["name"]

    def get_token():
        with _lock:
            return _state["token"]

    def set_identity(new_name=None, new_token=None):
        with _lock:
            if new_name:
                _state["name"] = new_name
            if new_token:
                _state["token"] = new_token

    def set_working(val):
        with _lock:
            _state["working"] = val

    def is_working():
        with _lock:
            return _state["working"]

    # Heartbeat thread — same pattern as wrapper.py
    def _heartbeat():
        while True:
            try:
                n = get_name()
                t = get_token()
                req = urllib.request.Request(
                    f"http://127.0.0.1:{server_port}/api/heartbeat/{n}",
                    method="POST",
                    data=json.dumps({"active": is_working()}).encode(),
                    headers=_auth_headers(t, include_json=True),
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    resp_data = json.loads(resp.read())
                server_name = resp_data.get("name", n)
                if server_name != n:
                    set_identity(new_name=server_name)
                    print(f"  Identity updated: {n} -> {server_name}")
            except urllib.error.HTTPError as exc:
                if exc.code == 409:
                    try:
                        replacement = _register_instance(server_port, agent, args.label)
                        set_identity(replacement["name"], replacement["token"])
                        print(f"  Re-registered as: {replacement['name']}")
                    except Exception:
                        pass
            except Exception:
                pass
            time.sleep(5)

    threading.Thread(target=_heartbeat, daemon=True).start()

    # Get this agent's role from server status
    def get_my_role():
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{server_port}/api/status",
                headers=_auth_headers(get_token()),
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                status = json.loads(resp.read())
            my_name = get_name()
            info = status.get(my_name, {})
            return info.get("role", "") if isinstance(info, dict) else ""
        except Exception:
            return ""

    # Get online agents from server
    def get_online_agents():
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{server_port}/api/status",
                headers=_auth_headers(get_token()),
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                status = json.loads(resp.read())
            online = [n for n, info in status.items()
                      if isinstance(info, dict) and info.get("available")]
            return online
        except Exception:
            return []

    # Read recent messages from chat server
    def read_messages(channel="general", since_id=0, limit=20):
        params = f"limit={limit}&channel={channel}"
        if since_id:
            params = f"since_id={since_id}&{params}"
        req = urllib.request.Request(
            f"http://127.0.0.1:{server_port}/api/messages?{params}",
            headers=_auth_headers(get_token()),
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read())

    # Send message back to chat
    def send_message(text, channel="general", **extra):
        body = json.dumps({"text": text, "channel": channel, **extra}).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{server_port}/api/send",
            method="POST",
            data=body,
            headers=_auth_headers(get_token(), include_json=True),
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read())

    modeling = bool(os.environ.get("AGENTCHATTR_MODEL_PROJECT"))
    import team_roles
    import model_room
    team = team_roles.current() if modeling else None

    # Call OpenAI-compatible chat completions API
    def call_model(messages, review=False, managed_timeout=None):
        url = f"{base_url}/chat/completions"
        payload = {"messages": messages}
        if model:
            payload["model"] = model
        if temperature is not None:
            payload["temperature"] = temperature
        if modeling and args.agent == "deepseek":
            payload["max_tokens"] = 3200 if review else 1200
        body = json.dumps(payload).encode()

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        req = urllib.request.Request(url, method="POST", data=body, headers=headers)
        if managed_timeout:
            return request_completion(req, attempts=1, timeout=min(120,managed_timeout))
        return request_completion(req, attempts=3 if modeling else 1)

    # Format chat messages into OpenAI format
    def format_messages(chat_msgs):
        my_name = get_name()

        # Build dynamic system prompt with online status, role, and mention instructions
        online = get_online_agents()
        others = [n for n in online if n != my_name]
        parts = [system_prompt]
        if team:
            slot = int(my_name.rsplit("-",1)[-1]) if "-" in my_name else 1
            parts.append(model_room.instruction(agent,slot,team))
            if my_name == team["leader"]:
                parts.append("已有派工且回报尚未齐全，无需补充时只输出 <<WAIT>>。收到完整回报再汇总一次。")
        # Inject role if set
        my_role = get_my_role()
        if my_role:
            parts.append(f"role: {my_role}")
        if others:
            parts.append(f"Currently online: {', '.join(others)}.")
            parts.append("To mention another agent and trigger them to respond, "
                         "use @name (e.g. " + ", ".join(f"@{n}" for n in others[:3]) + ").")
        parts.append(f"Your name in this chat is {my_name}. Do not prefix your "
                     "messages with your own name.")

        messages = [{"role": "system", "content": " ".join(parts)}]
        for msg in chat_msgs:
            sender = msg.get("sender", "")
            text = msg.get("text", "")
            if sender == "system":
                continue
            role = "assistant" if sender == my_name else "user"
            messages.append({"role": role, "content": f"{sender}: {text}"})
        return messages

    # Handle a trigger — read context, call model, respond
    def handle_trigger(channel="general", delivery=None, marker=None):
        my_name = get_name()
        set_working(True)
        try:
            if delivery and delivery.sent():
                return
            if marker:
                import deep_review
                review = deep_review.task(data_dir, channel, my_name, marker)
                if not review:
                    return
                messages = [{"role": "system", "content": "独立审查数学模型。仅返回要求的 JSON。"},
                            {"role": "user", "content": review}]
            else:
                limit = max(context_messages,30) if team and my_name == team["leader"] else context_messages
                chat_msgs = read_messages(channel=channel, limit=limit)
                if not chat_msgs:
                    return "未获取到上下文"
                messages = format_messages(chat_msgs)
            print(f"  [{channel}] Calling model with {len(messages)} messages...")

            response = call_model(messages, review=bool(marker))
            response = response.strip()
            if not marker and team and my_name == team["leader"] and response == "<<WAIT>>":
                return
            if not response:
                return "模型未返回正文"

            # Strip self-prefix if the model echoes its own name
            prefixes = [f"{my_name}: ", f"{my_name}:"]
            for prefix in prefixes:
                if response.startswith(prefix):
                    response = response[len(prefix):]
                    break

            send_message((marker or "") + response, channel=channel)
            print(f"  [{channel}] Responded ({len(response)} chars)")
        except Exception as exc:
            if delivery and delivery.sent():
                return
            if getattr(exc,"code",0) in (402,429):
                return "余额或速率受限"
            return "API 调用失败 "+type(exc).__name__
        finally:
            set_working(False)

    def managed_reply(job, event):
        name=get_name()
        slot=int(name.rsplit("-",1)[-1]) if "-" in name else 1
        rules=(f"你是 {name}，只读评审或规划。仅按本轮材料答复，不读取文件、不执行代码、不派工。"
               if job.get("solo") else model_room.instruction(agent,slot,job["team"]))
        set_working(True)
        try:
            result=call_model([{"role":"system","content":rules},
                               {"role":"user","content":job["prompt"]}],
                              review=True,managed_timeout=job["seconds"]).strip()
            if result and result!="<<WAIT>>":
                send_message(result,job["channel"],turn_id=event["turn_id"])
        except urllib.error.HTTPError as exc:
            if exc.code in TRANSIENT_HTTP:
                return "临时服务错误"
            raise
        finally:
            set_working(False)

    # Queue watcher — polls queue file for @mentions
    print(f"\n  === {agent_cfg.get('label', agent)} API Wrapper ===")
    print(f"  Model endpoint: {base_url}/chat/completions")
    if model:
        print(f"  Model: {model}")
    print(f"  @{name} mentions trigger model calls")
    print(f"  Ctrl+C to stop\n")

    try:
        while True:
            try:
                # Update queue file path in case of rename
                current_name = get_name()
                qf = data_dir / f"{current_name}_queue.jsonl"

                lines=room_io.take(qf)
                if lines:
                    channel=json.loads(lines[0]).get("channel","general")
                    batch=queue_batch(lines)
                    first=json.loads(batch[0])
                    if first.get("turn_id"):
                        from cooperation import run_turn
                        run_turn(server_port,get_token(),first,lambda job: managed_reply(job,first))
                        room_io.finish(qf,batch)
                        continue
                    marker=first.get("review_key")
                    if modeling:
                        from cooperation import direct_quota
                        reason=direct_quota(server_port,get_token())
                        if reason:
                            room_io.finish(qf,batch,reason)
                            print(reason,flush=True)
                            continue
                    delivery = (room_io.Delivery(data_dir/"agentchattr_log.jsonl", current_name,
                                                 channel, [json.loads(line) for line in batch])
                                if modeling and not marker else None)
                    reason=handle_trigger(channel, delivery, marker)
                    room_io.finish(qf,batch,reason)
                    if reason:
                        print(reason,flush=True)
            except Exception as exc:
                print("Queue error",type(exc).__name__,flush=True)

            time.sleep(1)
    except KeyboardInterrupt:
        print("\n  Shutting down...")
    finally:
        try:
            n = get_name()
            t = get_token()
            req = urllib.request.Request(
                f"http://127.0.0.1:{server_port}/api/deregister/{n}",
                method="POST",
                data=b"",
                headers=_auth_headers(t),
            )
            urllib.request.urlopen(req, timeout=5)
            print(f"  Deregistered {n}")
        except Exception:
            pass

    print("  Wrapper stopped.")


if __name__ == "__main__":
    main()
