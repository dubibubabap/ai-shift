"""Run the actual OpenCode TUI with a project-scoped AI Shift MCP bridge."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
from contextlib import nullcontext
import threading
import time
import urllib.request
import urllib.error

from . import providers, profiles, gemini_web, safety, policy
from .profiles import select
from .commands import COMMANDS, PANEL_TOOLS, SAFE_COMMANDS
from .engine import clean, parse_document, validate
from .web import Server, Engine, lock_home


def write_config(folder, home, major, models, existing=False, local=None):
    directory = folder / ".opencode"
    commands = directory / "commands"
    config_path = directory / "opencode.json" if existing else folder / "opencode.json"
    if existing:
        # Never overwrite an existing project config, command, or symlink target.
        paths = [base / name for base in (folder,directory) for name in ("opencode.json","opencode.jsonc")]
        paths += [directory / d / (key+".md") for d in ("commands","command") for key in COMMANDS]
        if directory.is_symlink() or commands.is_symlink() or any(
                p.exists() or p.is_symlink() for p in paths):
            raise SystemExit("기존 OpenCode 설정 또는 동명 명령이 있습니다. 전용 작업창에서 실행하세요.")
    commands.mkdir(exist_ok=True, parents=True)
    entry = {"type":"local","command":[sys.executable, str(Path(__file__).resolve().parents[1]/"start.py"),
             "--home",str(home),"--panel-client"]}
    servers = {"aishift":entry}
    config = {"mcp":{"servers":servers} if major>=2 else servers}
    if models:
        config["model"] = models[0]
    if local:
        config.update(safety.local_config(local))
        entry["command"].append("--safe")
    contents = {commands/(name+".md"):body+"\n" for name,body in COMMANDS.items()
                if (name in SAFE_COMMANDS if local else name != "shift-safe")}
    contents[config_path] = json.dumps(config,indent=2)
    if directory.is_symlink() or commands.is_symlink() or any(p.is_symlink() for p in contents):
        raise SystemExit("설정 폴더와 파일에 연결된 링크를 확인하세요.")
    written = []
    try:
        for path, text in contents.items():
            with path.open("x" if existing else "w",encoding="utf-8") as f:
                f.write(text)
            written.append((path,text))
    except OSError:
        if existing:
            remove_generated(written)
        raise
    return list(contents.items())


def call_panel(home, name, args):
    cfg = json.loads((home/"panel-session.json").read_text(encoding="utf-8"))
    port = int(cfg["port"])
    origin = f"http://127.0.0.1:{port}"
    req = urllib.request.Request(origin+"/panel", data=json.dumps({"name":name,"args":args},ensure_ascii=False).encode(),
          headers={"Origin":origin, "Content-Type":"application/json","X-Panel":cfg["key"]})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), providers.NoRedirect())
    try:
        with opener.open(req,timeout=105) as res:
            return json.load(res)
    except urllib.error.HTTPError as exc:
        error = json.loads(exc.read(2048)).get("error","패널 연결을 확인하세요.")
        raise ValueError(error) from None


def registry(server):
    with server.engine.lock:
        records = []
        for number,r in enumerate(server.routes,1):
            desc = {k:r[k] for k in ("model","kind","port","expiry") if k in r}
            if "expiry" in desc:
                desc["expiry"] = time.strftime("%Y-%m-%d %H:%M %Z",time.localtime(desc["expiry"]))
            check = validate([r])[0] if profiles.available(r)=="ready" else None
            limit = server.engine.limits.get(check["group"]) if check else None
            records.append(dict(number=number,**desc,status=profiles.available(r),limit=limit,
                                group=check.get("group") if check else None,
                                auto=not policy.direct(r)))
        return {"routes":records,"web":"차단" if getattr(server,"local_only",False) else ("file + paste" if server.bridge else "paste"),
                "setup":"Start.cmd 또는 python start.py 실행 후 setup",
                "note":"등록 상태이며 실제 잔액은 공급자에서 확인하세요."}


def choose_routes(routes, mode):
    if not isinstance(mode,str):
        raise ValueError("경로가 필요합니다.")
    if mode.isascii() and mode.isdecimal() and len(mode)<=2 and 1<=int(mode)<=len(routes):
        picked = [routes[int(mode)-1]]
    elif mode in ("api","auto","fast","safe",*profiles.TYPES):
        allowed = (("subscription","free","local") if mode in ("auto","fast") else
                   ["local"] if mode=="safe" else
                   providers.API_KEYS if mode=="api" else [mode])
        picked = [r for r in routes if r["kind"] in allowed]
    else:
        raise ValueError("알 수 없는 경로입니다. /shift-models에서 번호를 확인하세요.")
    enabled = [r for r in picked if profiles.available(r)=="ready"]
    if not enabled:
        raise ValueError("사용 가능한 연결이 없습니다. /shift-models에서 등록, 키, 만료 시각을 확인하세요.")
    return enabled


def permitted(job, routes):
    if job["project"]!="OpenCode" or job["external"]:
        return False
    approved = [validate([r])[0] for r in routes if profiles.available(r)=="ready"]
    # The engine ignores expired API routes. Their expiry must not block other tiers.
    active = [r for r in job["routes"] if "expiry" not in r or r["expiry"]>time.time()]
    if job.get("panel_mode") in ("auto","fast") and any(policy.direct(r) for r in active):
        return False
    return bool(active) and all(r in approved for r in active)


def submit(server, mode, prompt):
    engine = server.engine
    prompt = clean(prompt,32000)
    web = mode=="web"
    restricted = getattr(server,"local_only",False)
    if (mode=="safe" and not restricted) or (restricted and mode not in ("local","auto","fast","safe")):
        raise ValueError("로컬 전용 실행기와 사용 가능한 명령을 확인하세요.")
    routes = [] if web else choose_routes(server.routes,mode)
    if restricted and any(r["kind"]!="local" for r in routes):
        raise ValueError("로컬 전용 모드에서 원격 연결은 차단됩니다.")
    normalized = [] if web else validate(routes)
    with engine.lock:
        for job in engine.jobs.values():
            if (job["project"]=="OpenCode" and job["prompt"]==prompt and
                    (job.get("panel_mode") or "free")==mode and job["routes"]==normalized and any(
                    s["state"] in ("queued","waiting","running","external") for s in job["steps"])):
                return {"id":job["id"],"existing":True}
        roles = ["답변"] if mode in ("fast","safe") or any(policy.direct(r) for r in routes) else ["설계","독립 검토"]
        key = engine.create("OpenCode",prompt,roles,routes,external=web,panel_mode=mode)
        return {"id":key}


def dispatch(server, name, args):
    engine = server.engine
    if not isinstance(args,dict) or name not in PANEL_TOOLS or set(args)!=set(PANEL_TOOLS[name][1]):
        raise ValueError("명령과 인수를 확인하세요.")
    if getattr(server,"local_only",False) and name.startswith("web_"):
        raise ValueError("로컬 전용 모드에서는 웹 연결이 차단됩니다.")
    if name in ("budget","privacy","doctor"):
        return policy.report(server,name)
    if name=="routes":
        return registry(server)
    if name=="submit_task":
        if args["mode"]=="web":
            raise ValueError("Gemini 웹은 /shift-web을 사용하세요.")
        return submit(server,args["mode"],args["prompt"])
    if name=="web_task":
        if server.bridge:
            if not safety.approve("Gemini 웹 · 동기화 폴더에 작업 저장",clean(args["prompt"],32000),
                                  str(server.bridge)+"\n동기화되면 외부로 전송될 수 있습니다. 취소해도 이미 쓴 파일은 남습니다."):
                raise ValueError("동기화 폴더 쓰기를 취소했습니다.")
        created = submit(server,"web",args["prompt"])
        if created.get("existing"):
            return {**created,"packet":engine.packet(created["id"])}
        return gemini_web.issue(engine,created["id"],server.bridge)
    if name=="web_import":
        data = parse_document(args["text"])
        key = data.get("task_id")
    else:
        key = args["id"]
    if not isinstance(key,str) or not re.fullmatch("[a-f0-9]{16}",key):
        raise ValueError("작업 ID를 확인하세요.")
    job = engine.read(key)
    if job["project"]!="OpenCode":
        raise ValueError("OpenCode 작업 ID를 확인하세요.")
    if name=="web_import":
        engine.ingest(key,args["text"])
        return {"id":key,"state":"done"}
    if name=="web_packet":
        return {"id":key,"packet":engine.packet(key)}
    if name in ("resume_task","pause_task","cancel_task"):
        action = name.split("_")[0]
        with engine.lock:
            job = engine.jobs[key]
            if action=="resume":
                if not any(s["state"] in ("paused","review","waiting") for s in job["steps"]):
                    raise ValueError("재개할 수 있는 상태가 아닙니다.")
                if not permitted(job,server.routes):
                    raise ValueError("기존 경로 또는 유효기간이 바뀌었습니다. 설정을 확인하고 새 작업으로 요청하세요.")
                for route in job["routes"]:
                    meta = engine.limits.get(route["group"])
                    if meta and meta["reason"] in ("auth","missing_cli","catalog_changed"):
                        engine.limits.pop(route["group"],None)
            elif action=="pause" and job["external"]:
                raise ValueError("외부 작업은 직접 중지하세요.")
            engine.control(key,action)
            return {"id":key, "states":[s["state"] for s in job["steps"]], "note":job["log"][-1][1]}
    if name=="wait_task":
        note = ""
        if job["external"] and job["steps"][0]["state"]=="external":
            note = gemini_web.collect(engine,key,server.bridge)
        end = time.monotonic()+8
        while True:
            job = engine.read(key)
            states = [s["state"] for s in job["steps"]]
            if any(s in ("waiting","review","paused","cancelled","external") for s in states) or (
                    all(s=="done" for s in states) or time.monotonic()>=end):
                result = job["steps"][-1]["result"]
                return {"id":key, "mode":job.get("panel_mode") or "free", "note":note,
                        "steps":[{k:s[k] for k in ("role","state","model","reason","wake")}
                                 for s in job["steps"]],
                        "result":result[:24000],"truncated":len(result)>24000}
            time.sleep(.15)
    raise ValueError("알 수 없는 요청입니다.")


def remove_generated(files):
    for path, original in files:
        try:
            if not path.is_symlink() and path.read_text(encoding="utf-8")==original:
                path.unlink()
        except (OSError,UnicodeError):
            pass


def workspace_home(home, workspace):
    """Keep profiles, pending work, Drive destinations and MCP reads together."""
    if workspace is None:
        return home
    canonical = os.path.normcase(str(workspace.expanduser().resolve(strict=True)))
    return home / "workspaces" / hashlib.sha256(os.fsencode(canonical)).hexdigest()


def launch_panel(home, workspace=None, *, safe=False, port=None, model=None):
    lock_root = home
    exe = providers.cli_path()
    if not exe:
        raise SystemExit("OpenCode 실행 파일을 PATH에서 찾지 못했습니다. https://opencode.ai/docs/cli/\n"
                         "계정 없는 데모는 python start.py --dashboard 로 실행하세요.")
    if workspace is not None:
        workspace = workspace.expanduser().resolve()
        if not workspace.is_dir():
            raise SystemExit("프로젝트 경로를 확인하세요.")
        home = workspace_home(home, workspace)
        print("폴더별 독립 설정과 작업 기록을 사용합니다. 이전 공용 기록은 자동 이전하지 않습니다.")
    if safe:
        home = home / "local-only"
    private = tempfile.TemporaryDirectory(prefix="ai-shift-safe-") if safe else nullcontext()
    with lock_home(lock_root), private as scratch:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            major = providers.cli_major(exe)
        except (OSError, subprocess.SubprocessError, providers.Failure):
            raise SystemExit("OpenCode 버전을 확인하세요. v1 또는 v2가 필요합니다.") from None
        if safe:
            if major != 2:
                raise SystemExit("로컬 전용은 OpenCode v2가 필요합니다.")
            local = safety.local_route(port,model)
            routes, bridge = [local], None
            chat = safety.local_config(local)["model"]
            env = safety.isolated_env(Path(scratch))
            print("로컬 전용 · 원격 작업자, 웹, 파일 도구 차단 · /shift-safe 또는 /shift-fast")
        else:
            local = None
            routes, bridge = profiles.configure(home,providers.free_models())
            chat = profiles.chat_model(routes)
            env = providers.cli_env()
        if chat:
            print("채팅 모델:", chat, "· /shift-local도 이 모델에 요청과 결과가 전달됩니다.")
        if not chat:
            print("채팅은 기존 OpenCode 기본 모델을 사용합니다. 요금과 데이터 정책을 확인하세요.")
            if input("기본 모델로 계속하려면 yes > ").strip().lower()!="yes":
                raise SystemExit("실행을 취소했습니다.")
        models = [chat] if chat else []
        folder = Path(scratch)/"chat" if safe else (workspace or home/"opencode-panel")
        if safe or workspace is None:
            folder.mkdir(exist_ok=True)
        elif not folder.is_dir():
            raise SystemExit("프로젝트 경로를 확인하세요.")
        engine = Engine(home,scope="panel")
        policy.install_gate(engine)
        # A new approval list must also constrain pending jobs from a previous run.
        for job in engine.jobs.values():
            if (any(s["state"] in ("queued","waiting") for s in job["steps"])
                    and not permitted(job,routes)):
                engine.control(job["id"],"pause")
        with Server(engine) as server:
            files = write_config(folder,home,major,models,workspace is not None and not safe,local)
            server.routes, server.bridge = routes, bridge
            server.local_only, server.chat, server.major = safe, chat, major
            server.panel_key = secrets.token_urlsafe(32)
            info = home/"panel-session.json"
            info.write_text(json.dumps(dict(port=server.server_port,key=server.panel_key)),encoding="utf-8")
            worker = threading.Thread(target=server.serve_forever,args=(.2,),daemon=True)
            worker.start()
            try:
                print("OpenCode · /shift-privacy · /shift-doctor · /shift-fast 요청 · /shift-result ID",flush=True)
                # In v2 the TUI reads 'model' from the generated config.
                cmd = [exe, "--standalone"] if major == 2 else ([exe,"--model",chat] if chat else [exe])
                return subprocess.call(cmd,cwd=folder,env=env)
            finally:
                with engine.lock:
                    engine.closing = True
                server.shutdown()
                info.unlink(missing_ok=True)
                if workspace is not None:
                    remove_generated(files)
                with engine.lock:
                    if not engine.active:
                        engine.db.close()
