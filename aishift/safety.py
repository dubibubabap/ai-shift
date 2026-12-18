"""Private OpenCode v2 profile and local, out-of-band approval UI."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

from . import providers

_guard = threading.Lock()


def isolated_env(root):
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        "SYSTEMROOT","WINDIR","PATH","TEMP","TMP","TMPDIR","COMSPEC","PATHEXT",
        "PROGRAMFILES","SYSTEMDRIVE","NUMBER_OF_PROCESSORS","PROCESSOR_ARCHITECTURE",
        "TERM","COLORTERM","LANG","LC_ALL","LC_CTYPE","TERM_PROGRAM","TZ"}}
    # No inherited API keys, OpenCode overrides, credential directories or proxy.
    for key in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","XDG_DATA_HOME",
                "XDG_CONFIG_HOME","XDG_CACHE_HOME","XDG_STATE_HOME"):
        folder = root / ("profile" if key in ("USERPROFILE","HOME") else key)
        folder.mkdir(parents=True,exist_ok=True)
        env[key] = str(folder)
    env.update(OPENCODE_DISABLE_MODELS_FETCH="1",OPENCODE_DISABLE_AUTOUPDATE="1",
               OPENCODE_DISABLE_EXTERNAL_SKILLS="1",OPENCODE_DISABLE_CLAUDE_CODE="1",
               OPENCODE_DISABLE_WATCHER="1",OPENCODE_DISABLE_SHARE="1")
    return env


def local_route(port=None, model=None):
    found = providers.local_models()
    if port is None and model is None:
        if len(found) > 1:
            for i,r in enumerate(found,1):
                print(i, r["model"], "127.0.0.1", r["port"])
            choice = input("사용할 로컬 모델 번호 > ").strip()
            if not choice.isdecimal() or not 1 <= int(choice) <= len(found):
                raise SystemExit("목록에서 번호를 선택하세요.")
            return dict(found[int(choice)-1],kind="local")
        if found:
            return dict(found[0],kind="local")
    elif port and model and any(x["model"] == model for x in providers.local_models([port])):
        return dict(kind="local",port=port,model=model)
    raise SystemExit("실행 중인 로컬 모델을 확인할 수 없습니다. 원격 모델로 전환하지 않습니다.")


def local_config(route):
    name, port = route["model"], route["port"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,159}",name) or not 1 <= port <= 65535:
        raise ValueError("로컬 모델 ID와 포트를 확인하세요.")
    model = "shift-local/"+name
    return dict(model=model,small_model=model,enabled_providers=["shift-local"],
                update="disable",warming=False,share="disabled",snapshots=False,
                permissions=[dict(action="*",resource="*",effect="deny"),
                             dict(action="aishift_*",resource="*",effect="allow")],
                providers={"shift-local":dict(name="AI Shift Local",
                    package="@ai-sdk/openai-compatible",
                    settings=dict(baseURL=f"http://127.0.0.1:{port}/v1",apiKey="local"),
                    models={name:dict(capabilities=dict(tools=True,input=["text"],output=["text"]))})})


def approve(destination, text, warning):
    """Approval is never an MCP argument. No GUI, refusal or timeout -> no send."""
    message = json.dumps([destination,text,warning],ensure_ascii=False).encode()
    with _guard:
        try:
            p = subprocess.run([sys.executable,"-I",str(Path(__file__).with_name("confirm.py"))],
                input=message,timeout=95,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                env=providers.cli_env())
            return p.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
