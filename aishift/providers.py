"""Text adapters. Never execute generated code or accept user-defined shell commands."""
import json
from functools import lru_cache
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


class Failure(Exception):
    def __init__(self, reason, delay=0):
        self.reason, self.delay = reason, delay
        super().__init__(reason)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def check_error(data, status=0, retry=0):
    """Only inspect the error envelope, never text from successful model output."""
    if not isinstance(data, dict):
        data = {}
    nested = data.get("data")
    if isinstance(nested, dict):
        data = {**data, **nested}
    # Transport status wins over any conflicting provider payload.
    status = str(status or data.get("statusCode") or data.get("status") or 0)
    if status == "403":
        raise Failure("denied")
    if status == "401":
        raise Failure("auth")
    ms = data.get("retryAfterMs")
    if type(ms) in (int, float) and 0 < ms < 10**12:
        retry = max(retry, ms / 1000)
    response = data.get("response")
    body = response.get("body") if isinstance(response, dict) else None
    if isinstance(body, str) and len(body) <= 32768:
        try:
            doc = json.loads(body)
        except (ValueError, RecursionError):
            doc = None
        if isinstance(doc, dict) and isinstance(doc.get("error"), dict):
            details = doc["error"]
            data = {**data, **{k:details[k] for k in ("code","reset_at","resets_at") if k in details}}
    code = str(data.get("code") or data.get("type") or data.get("name") or "").lower()
    kind = str(data.get("type", "")).lower()
    if kind == "provider.auth":
        raise Failure("auth")
    if kind == "provider.free-limit" and status=="429":
        raise Failure("free_limit",retry or 60)
    if kind == "provider.rate-limit":
        raise Failure("cooldown", retry or 60)
    if kind == "provider.quota" and status == "429" and code in ("provider.quota","monthly_quota_exceeded"):
        raise Failure("exhausted", retry)
    message = str(data.get("message", "")).lower()
    # Claude's tier cap is a structured 429. Its organization and workspace
    # spend limits are 400s. Do not promote arbitrary rate errors to exhaustion.
    details=data.get("details")
    if ((status=="429" and kind=="rate_limit_error" and isinstance(details,dict)
         and details.get("error_code")=="enforced_spend_limit_reached")
        or (status=="400" and kind=="invalid_request_error" and re.match(
            r"^you have reached your specified (?:workspace )?api usage limits\b",message))):
        raise Failure("exhausted")
    if code in {"insufficient_quota", "credit_balance_exhausted", "usage_limit_reached",
                "quota_exhausted", "subscription_limit_reached"} or re.search(
            r"you.ve hit your usage limit|subscription quota exhausted|weekly limit reached|"
            r"credit balance is too low|monthly usage limit reached", message):
        reset = data.get("resets_at") or data.get("reset_at")
        if isinstance(reset, (int, float)) and time.time() < reset < 10**10:
            retry = max(retry, reset - time.time())
        raise Failure("exhausted", retry)
    if status == "429" or code in {"rate_limit_error", "rate_limit_exceeded"}:
        raise Failure("cooldown", retry or 60)
    raise Failure("provider_error")


def request(url, body=None, headers=None, timeout=120):
    raw = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=raw, headers={"Content-Type":"application/json", **(headers or {})})
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(req, timeout=timeout) as res:
            return json.loads(res.read(4_000_000))
    except urllib.error.HTTPError as exc:
        delay = exc.headers.get("Retry-After", "")
        try:
            obj = json.loads(exc.read(32768))
        except ValueError:
            obj = {}
        check_error(obj.get("error", {}) if isinstance(obj, dict) else {},
                    exc.code, int(delay) if delay.isdigit() else 0)
    except (TimeoutError, ValueError):
        raise Failure("interrupted") from None
    except OSError as exc:
        if isinstance(getattr(exc,"reason",None),ConnectionRefusedError):
            raise Failure("connection") from None
        raise Failure("interrupted") from None


def local_models(ports=None):
    models = []
    if ports is None:
        ports = []
        # Read only the endpoint of existing loopback providers. Never copy keys.
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")
        try:
            cfg = json.loads((base/"opencode"/"opencode.json").read_text(encoding="utf-8-sig"))
            for provider in cfg.get("providers",{}).values():
                match = re.fullmatch(r"http://127\.0\.0\.1:(\d{1,5})/v1/?",
                                     provider.get("settings",{}).get("baseURL",""))
                if match:
                    ports.append(int(match[1]))
        except (AttributeError, TypeError, OSError, ValueError):
            pass
        ports.extend([11434,1234,8000])
    for port in dict.fromkeys(ports):
        if not 1 <= port <= 65535:
            continue
        try:
            response = request(f"http://127.0.0.1:{port}/v1/models", timeout=0.5)
            for item in response["data"][:50]:
                name = item["id"]
                if isinstance(item.get("status"),dict) and item["status"].get("value") not in ("loaded",None):
                    continue
                if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,159}",name):
                    models.append({"model":name,"port":port})
        except (Failure, AttributeError, TypeError, KeyError):
            continue
    return models


def discover():
    return {"cli": bool(cli_path()), "local": local_models(), "free": free_models()}


def cli_path():
    exe = shutil.which("opencode")
    paths = []
    if exe and Path(exe).suffix.lower() in (".bat", ".cmd"):
        # Prefer a sibling native binary for common Windows package installations.
        paths = [Path(exe).with_suffix(".exe")]
        for package in ("opencode-ai","@opencode/cli"):
            for name in ("opencode-windows-x64","opencode-windows-arm64"):
                paths += [Path(exe).parent/"node_modules"/package/"node_modules"/name/"bin"/"opencode.exe",
                          Path(exe).parent/"node_modules"/name/"bin"/"opencode.exe"]
    elif exe:
        return str(Path(exe).resolve())
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        desktop = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "ai.opencode.desktop"
        paths.extend([desktop/"opencode-cli.exe", desktop/"resources"/"opencode-cli.exe"])
    return next((str(p.resolve()) for p in paths if p.is_file()), None)


@lru_cache(maxsize=4)
def cli_major(exe):
    with tempfile.TemporaryDirectory(prefix="shift-version-") as cwd:
        version = subprocess.check_output([exe, "--version"], cwd=cwd, timeout=12,
                                          env=cli_env(), **hidden()).decode(errors="replace")
    match = re.search(r"(?i)\bv?([12])\.\d+\.\d+", version)
    if not match:
        raise Failure("check_cli")
    return int(match[1])


def free_models():
    exe = cli_path()
    if not exe:
        return []
    try:
        with tempfile.TemporaryDirectory(prefix="shift-catalog-") as folder:
            result = subprocess.run([exe,"models"],cwd=folder,env=cli_env(),capture_output=True,
                                    stdin=subprocess.DEVNULL,timeout=30,check=True,**hidden())
        return parse_catalog(result.stdout.decode(errors="replace"))
    except (OSError, subprocess.SubprocessError):
        return []


def parse_catalog(text):
    plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
    return list(dict.fromkeys(s.strip() for s in plain.splitlines()
           if re.fullmatch(r"opencode/[a-zA-Z0-9][a-zA-Z0-9._-]{0,130}-free",s.strip())))


def cli_env():
    return {k:v for k,v in os.environ.items() if not k.upper().endswith(
        ("_API_KEY", "_API_TOKEN", "_AUTH_TOKEN", "_BASE_URL", "_SECRET", "_PASSWORD",
         "_ACCESS_TOKEN", "_SECRET_ACCESS_KEY")) and not k.upper().startswith("AISHIFT_")
         and k.upper() not in {"GH_TOKEN","GITHUB_TOKEN","GITLAB_TOKEN","OPENAI_ORG_ID","AWS_SESSION_TOKEN"}}


def hidden():
    return {"creationflags":subprocess.CREATE_NO_WINDOW} if os.name=="nt" else {}


def worker_run(args, *, cwd, env):
    """Stop OpenCode's own retry before letting the persistent scheduler take over."""
    with subprocess.Popen(args,cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,**hidden()) as proc:
        timer = threading.Timer(240,proc.kill)
        timer.daemon = True
        timer.start()
        output = bytearray()
        try:
            for line in proc.stdout:
                if len(output)+len(line)>4_000_000:
                    raise Failure("invalid_response")
                output.extend(line)
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event,dict) and event.get("type") in ("retry","session.retry.scheduled"):
                    payload = event.get("data") or event
                    at = payload.get("nextRetryAt") or payload.get("at")
                    seconds = max(0,at/1000-time.time()) if type(at) in (float,int) else 0
                    check_error(payload.get("error"),retry=seconds)
            return subprocess.CompletedProcess(args,proc.wait(),bytes(output))
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def opencode(model, prompt):
    exe = cli_path()
    if not exe:
        raise Failure("missing_cli")
    # Do not hand API keys to a subscription subprocess.
    env = cli_env()
    with tempfile.TemporaryDirectory(prefix="ai-shift-") as folder:
        Path(folder, "brief.txt").write_text(prompt, encoding="utf-8")
        try:
            flags = []
            if cli_major(exe) == 2:
                # The plan prompt alone does not remove tools. Limit this worker
                # only, without changing the interactive project's permissions.
                flags = ["--standalone", "--title", "AI Shift worker"]
                config = {"model":model, "small_model":model, "warming":False, "share":"disabled",
                          "permissions":[{"action":"*", "resource":"*", "effect":"deny"}]}
                Path(folder, "opencode.json").write_text(json.dumps(config), encoding="utf-8")
            proc = worker_run([exe, "run", *flags, "--format", "json", "--agent", "plan",
                "--model", model, "--file", "brief.txt",
                "Read brief.txt and answer the task as text only. Do not modify files or run commands."],
                cwd=folder, env=env)
        except (OSError, subprocess.SubprocessError):
            raise Failure("interrupted") from None
    parts = []
    for raw in proc.stdout.splitlines():
        try:
            event = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind in ("error", "session.execution.failed", "session.step.failed"):
            payload = event.get("data") or event.get("properties") or {}
            check_error(event.get("error") or (payload.get("error") if isinstance(payload,dict) else {}))
        if kind in ("text", "session.text.ended"):
            part = event.get("part") or event.get("properties") or event
            if isinstance(part.get("text"), str):
                parts.append(part["text"])
    if proc.returncode or not parts:
        raise Failure("check_cli")
    return "\n".join(parts)


API_KEYS = {"openai": "AISHIFT_OPENAI_KEY", "claude": "AISHIFT_CLAUDE_KEY",
            "gemini": "AISHIFT_GEMINI_KEY"}


def complete(route, prompt, *, api_key=None):
    model, kind = route["model"], route["kind"]
    if kind == "free" and model not in free_models():
        raise Failure("catalog_changed")
    if kind in ("subscription","free"):
        return opencode(model, prompt)
    if kind == "local":
        url = f"http://127.0.0.1:{route['port']}/v1/chat/completions"
        headers = {}
    else:
        if "hold" in route:
            raise Failure("denied")
        if not route.get("confirmed") or min(route["expiry"],route.get("promo_until",1e11)) <= time.time():
            raise Failure("expired")
        key = api_key if api_key is not None else os.environ.get(API_KEYS[kind])
        if not key:
            raise Failure("auth")
        if kind == "claude":
            response = request("https://api.anthropic.com/v1/messages",
                {"model":model,"max_tokens":2048,"messages":[{"role":"user","content":prompt}]},
                {"x-api-key":key,"anthropic-version":"2023-06-01"})
            return "\n".join(p["text"] for p in response["content"] if p.get("type") == "text")
        if kind == "gemini":
            response = request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                {"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"maxOutputTokens":2048}},
                {"x-goog-api-key":key})
            return "\n".join(p["text"] for p in response["candidates"][0]["content"]["parts"]
                             if "text" in p and not p.get("thought"))
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization":"Bearer " + key}
    body = {"model":model, "messages":[{"role":"user","content":prompt}],
            "max_completion_tokens" if kind == "openai" else "max_tokens":2048}
    return request(url, body, headers)["choices"][0]["message"]["content"]


def demo(route, role):
    time.sleep(1.1)
    if route["model"] == "demo-A":
        raise Failure("exhausted", 60)
    samples = {
        "기획": "첫날은 준비물, 둘째 날은 실행, 마지막 날은 회고로 구성합니다.",
        "검토": "비가 오는 날을 대비해 실내 대체 활동과 예산 상한을 정해 두세요.",
        "종합": "첫날에 준비물과 예산을 확정하고 둘째 날에 활동합니다. 비가 오면 실내로 옮기고 마지막 날에는 비용과 개선점을 기록합니다."
    }
    return "[시뮬레이션] " + samples.get(role, "연결 및 결과 저장 확인")
