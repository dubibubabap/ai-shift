"""Text adapters. Never execute generated code or accept user-defined shell commands."""
import json
import os
import re
import shutil
import subprocess
import tempfile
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
    status = str(data.get("statusCode", status))
    if status in ("401", "403"):
        raise Failure("auth")
    code = str(data.get("code") or data.get("type") or data.get("name") or "").lower()
    message = str(data.get("message", "")).lower()
    if code in {"insufficient_quota", "credit_balance_exhausted", "usage_limit_reached",
                "quota_exhausted", "subscription_limit_reached"} or re.search(
            r"you.ve hit your usage limit|subscription quota exhausted|weekly limit reached|"
            r"credit balance is too low|monthly usage limit reached", message):
        reset = data.get("resets_at") or data.get("reset_at")
        if isinstance(reset, (int, float)) and time.time() < reset < 10**10:
            retry = reset - time.time()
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


def local_models():
    models = []
    for port in (11434, 1234, 8000):
        try:
            response = request(f"http://127.0.0.1:{port}/v1/models", timeout=0.5)
            for item in response["data"][:50]:
                models.append({"model": str(item["id"])[:140], "port": port})
        except (Failure, TypeError, KeyError):
            continue
    return models


def discover():
    return {"cli": bool(cli_path()), "local": local_models(), "free": free_models()}


def cli_path():
    exe = shutil.which("opencode")
    if exe and Path(exe).suffix.lower() in (".bat", ".cmd"):
        # Prefer a sibling native binary for common Windows package installations.
        paths = [Path(exe).with_suffix(".exe")]
        for package in ("opencode-ai","@opencode/cli"):
            for name in ("opencode-windows-x64","opencode-windows-arm64"):
                paths += [Path(exe).parent/"node_modules"/package/"node_modules"/name/"bin"/"opencode.exe",
                          Path(exe).parent/"node_modules"/name/"bin"/"opencode.exe"]
        return next((str(p.resolve()) for p in paths if p.is_file()), None)
    if exe:
        return str(Path(exe).resolve())
    return None


def free_models():
    exe = cli_path()
    if not exe:
        return []
    try:
        with tempfile.TemporaryDirectory(prefix="shift-catalog-") as folder:
            result = subprocess.run([exe,"models"],cwd=folder,env=cli_env(),capture_output=True,
                                    stdin=subprocess.DEVNULL,timeout=30,check=True)
        return parse_catalog(result.stdout.decode(errors="replace"))
    except (OSError, subprocess.SubprocessError):
        return []


def parse_catalog(text):
    plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
    return list(dict.fromkeys(s.strip() for s in plain.splitlines()
           if re.fullmatch(r"opencode/[a-zA-Z0-9][a-zA-Z0-9._-]{0,130}-free",s.strip())))


def cli_env():
    return {k:v for k,v in os.environ.items() if not k.upper().endswith(
        ("_API_KEY", "_API_TOKEN", "_AUTH_TOKEN", "_BASE_URL")) and not k.startswith("AISHIFT_")}


def opencode(model, prompt):
    exe = cli_path()
    if not exe:
        raise Failure("missing_cli")
    # Do not hand API keys to a subscription subprocess.
    env = cli_env()
    with tempfile.TemporaryDirectory(prefix="ai-shift-") as folder:
        Path(folder, "brief.txt").write_text(prompt, encoding="utf-8")
        try:
            proc = subprocess.run([exe, "run", "--format", "json", "--agent", "plan",
                "--model", model, "--file", "brief.txt",
                "Read brief.txt and answer the task as text only. Do not modify files or run commands."],
                cwd=folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL, timeout=240, check=False)
        except (OSError, subprocess.TimeoutExpired):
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
            check_error(event.get("error") or event.get("properties", {}).get("error", {}))
        if kind in ("text", "session.text.ended"):
            part = event.get("part") or event.get("properties") or event
            if isinstance(part.get("text"), str):
                parts.append(part["text"])
    if proc.returncode or not parts:
        raise Failure("check_cli")
    return "\n".join(parts)


API_KEYS = {"openai": "AISHIFT_OPENAI_KEY", "claude": "AISHIFT_CLAUDE_KEY",
            "gemini": "AISHIFT_GEMINI_KEY"}


def complete(route, prompt):
    model, kind = route["model"], route["kind"]
    if kind == "free" and model not in free_models():
        raise Failure("catalog_changed")
    if kind in ("subscription","free"):
        return opencode(model, prompt)
    if kind == "local":
        url = f"http://127.0.0.1:{route['port']}/v1/chat/completions"
        headers = {}
    else:
        if not route.get("confirmed") or route["expiry"] <= time.time():
            raise Failure("expired")
        key = os.environ.get(API_KEYS[kind])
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
