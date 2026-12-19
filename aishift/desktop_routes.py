"""Desktop policy. Only the local settings window can issue a session grant."""
import json
import os
import re
import secrets
import subprocess
import tempfile
import time

from . import profiles, providers, omni
from .engine import API_HOLDS, Engine, validate as normalize, clean

LABELS={"subscription":"구독","free":"무료 모델","openai":"OpenAI API",
        "claude":"Claude API","gemini":"Gemini API","local":"로컬"}
PLANS=("google-ai-plan","openai","github-copilot","opencode-go","anthropic")
ALL=tuple(LABELS)
ORDER="승인한 프로모션(만료순) → 구독 → 무료 모델 → 일반 무료 API → 로컬"
MODES={"next":ALL,"check":ALL,"auto":ALL, "fast":ALL, "safe":("local",), "api":tuple(providers.API_KEYS),
       **{k:(k,) for k in ALL}}


def candidates(lines):
    lines=[s.strip() for s in lines]
    plans=[m for m in lines if m.partition("/")[0] in PLANS
           and re.fullmatch(r"[\w.-]+/[a-zA-Z0-9][a-zA-Z0-9._:/@+-]{0,130}",m)]
    return {"subscription":list(dict.fromkeys(plans)), "free":providers.parse_catalog("\n".join(lines))}


def discover():
    exe=providers.cli_path()
    if not exe:
        raise ValueError("OpenCode 2 데스크톱 설치를 확인하세요.")
    with tempfile.TemporaryDirectory(prefix="shift-models-") as folder:
        result=subprocess.run([exe,"models","--standalone"],cwd=folder,env=providers.cli_env(),
                              stdin=subprocess.DEVNULL,capture_output=True,timeout=30,**providers.hidden())
    if result.returncode:
        raise ValueError("OpenCode 모델 목록을 읽지 못했습니다.")
    return candidates(result.stdout.decode(errors="replace").splitlines())


def atomic(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("설정 폴더의 링크를 확인하세요.")
    tmp=path.with_name(path.name+"."+secrets.token_hex(8)+".tmp")
    try:
        with tmp.open("x",encoding="utf-8",newline="\n") as f:
            f.write(text)
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def validate(routes):
    return normalize(routes,maximum=32)


def checked(routes):
    routes=profiles.checked(routes,maximum=32)
    for r in routes:
        kind,model=r["kind"],r["model"]
        if kind=="subscription":
            if model not in candidates([model])[kind]:
                raise ValueError("지원되는 OpenCode 구독 모델을 선택하세요.")
            # One quota bucket per integration, even for model aliases.
            r["group"]=model.partition("/")[0]
        if kind in providers.API_KEYS and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,120}",model):
            raise ValueError("직접 API는 경로가 없는 모델 ID를 입력하세요.")
    return routes


class Grant:
    """Out-of-band verification, tied to one provider, model, expiry and key."""
    def __init__(self,route,key,count,verified):
        self.route=validate(checked([route]))[0]
        if (self.route["kind"] not in providers.API_KEYS or "hold" in self.route or verified is not True or
            type(count) is not int or not 1<=count<=100 or not isinstance(key,str) or
            not re.fullmatch(r"[!-~]{1,1024}",key)):
            raise ValueError("무료 전용 차단, 키 및 이번 실행의 허용 횟수를 확인하세요.")
        self.key=key
        self.left=count
        self.exhausted=False

    def permits(self,r):
        return (self.route==r and not self.exhausted and self.left>0 and
                "hold" not in r and self.route["expiry"]>time.time())


class DesktopEngine(Engine):
    def choose(self,job,step,now):
        # Never widen an existing job's destinations when settings change.
        routes=[r for r in job["routes"] if self.allowed(r)]
        def priority(r):
            reset=self.priority(r["model"].partition("/")[0])
            return reset if r["kind"]=="subscription" and reset>now else 1e11
        routes.sort(key=priority)
        if job.get("panel_mode")=="desktop-check":
            if step["final"]:
                routes=[r for r in routes if r["kind"]=="local"]
            elif step["start"]:
                primary=job["steps"][0]["model"]
                used={r["group"] for r in routes if r["model"]==primary}
                routes=[r for r in routes if r["model"]!=primary and r["group"] not in used]
        return super().choose(dict(job,routes=routes),step,now)


class Desktop:
    def __init__(self,home,transport=None):
        self.home=home
        self.transport=transport
        self.router=None
        self.gateway_note="기본 연결"
        self.file=home/"connections.json"
        self.engine=DesktopEngine(home,call=self.call,scope="desktop")
        self.priorities={}
        self.engine.priority=lambda provider:self.priorities.get(provider,0)
        self.engine.allowed=self.allowed
        self.engine.db.execute("CREATE TABLE IF NOT EXISTS notes (project text primary key, body text)")
        self.allow_notes=False
        self.grants=[]
        self.routes=[]
        self.closed=False
        if self.file.exists():
            doc=json.loads(self.file.read_text(encoding="utf-8"))
            if doc.get("scope")=="desktop" and doc.get("consent") is True:
                self.routes=checked([r for r in doc["routes"] if r.get("expiry",1e11)>time.time()])
                self.priorities={k:v for k,v in doc.get("resets",{}).items() if k in PLANS and type(v) in (float,int) and time.time()<v<1e10}
        self.authorized=validate(self.routes) if self.routes else []
        self.pause_changed()

    def allowed(self,r):
        return r in self.authorized and (r["kind"] not in providers.API_KEYS or
                                         any(g.permits(r) for g in self.grants))

    def valid_job(self,j):
        if j.get("panel_mode")=="desktop-next" and not self.allow_notes and any(
                r["kind"]!="local" for r in j["routes"]):
            return False
        return (str(j.get("panel_mode")).startswith("desktop-") and bool(j["routes"])
                and all(r in self.authorized for r in j["routes"] if r.get("expiry",1e11)>time.time())
                and any(self.allowed(r) for r in j["routes"]))

    def pause_changed(self):
        for j in self.engine.jobs.values():
            if any(s["state"] in ("queued","waiting") for s in j["steps"]) and not self.valid_job(j):
                self.engine.control(j["id"],"pause")

    def apply(self,routes,grants,*,consent,share_notes=False,resets=None):
        routes=checked(routes)
        if any(r["kind"]!="local" for r in routes) and consent is not True:
            raise ValueError("이 전용 프로젝트의 외부 전송 대상과 과금 차단을 확인하세요.")
        approved=validate(routes) if routes else []
        if any(g.route not in approved or not g.permits(g.route) for g in grants):
            raise ValueError("API 허용 범위나 만료일을 확인하세요.")
        if len({g.route["kind"] for g in grants})!=len(grants):
            raise ValueError("공급자마다 API 키 하나만 허용됩니다.")
        with self.engine.lock:
            if self.engine.active:
                raise ValueError("지금 실행 중인 단계가 끝난 뒤 적용하세요.")
            times={k:v for k,v in (resets or {}).items() if k in PLANS and time.time()<v<1e10}
            atomic(self.file,json.dumps(dict(scope="desktop",consent=True,routes=routes,resets=times),indent=2))
            self.priorities=times
            self.allow_notes=share_notes is True and consent is True
            self.routes,self.authorized,self.grants=routes,approved,list(grants)
            self.pause_changed()

    def call(self,route,text):
        kind=route["kind"]
        if self.transport is None and kind in ("subscription","free"):
            try:
                if route["model"] not in discover()[kind]:
                    raise providers.Failure("catalog_changed")
            except (ValueError,OSError,subprocess.SubprocessError):
                raise providers.Failure("catalog_changed") from None
        kwargs={}
        with self.engine.lock:
            if self.engine.closing or not self.allowed(route):
                raise providers.Failure("expired")
            if kind in providers.API_KEYS:
                grant=next(g for g in self.grants if g.permits(route))
                grant.left-=1
                kwargs["api_key"]=grant.key
        if self.router and omni.eligible(route):
            return self.router.call(route,text)
        try:
            return (self.transport or providers.complete)(route,text,**kwargs)
        except providers.Failure as exc:
            if kind in providers.API_KEYS and "promo_until" in route and exc.reason=="exhausted":
                # An expired cooldown is not evidence of a new grant.
                with self.engine.lock:
                    grant.exhausted=True
                    grant.key=""
            raise

    def submit(self,mode,prompt):
        if mode=="next" and not self.allow_notes:
            mode="safe"
        if mode not in MODES:
            raise ValueError("지원되지 않는 데스크톱 명령입니다.")
        with self.engine.lock:
            selected=[r for r,n in zip(self.routes,self.authorized) if n["kind"] in MODES[mode] and self.allowed(n)]
            if not selected:
                raise ValueError("허용된 연결이 없습니다. /shift-settings 에서 모델과 유효기간을 확인하세요.")
            prompt=clean(prompt,32000)
            for j in self.engine.jobs.values():
                if (j["prompt"]==prompt and j["panel_mode"]=="desktop-"+mode and
                    j["routes"]==validate(selected) and any(s["state"] in ("queued","running","waiting") for s in j["steps"])):
                    return j["id"]
            if mode=="check":
                if len({r["group"] for r in validate(selected)})<2:
                    raise ValueError("서로 다른 한도의 모델 두 개가 필요합니다.")
                return self.engine.create("OpenCode",prompt,["초안","독립 검증"],selected,
                    merge=any(r["kind"]=="local" for r in selected),panel_mode="desktop-check")
            return self.engine.create("OpenCode",prompt,["답변"],selected,panel_mode="desktop-"+mode)

    def memory(self,text,action):
        parts=text.split(maxsplit=1)
        if not parts or not re.fullmatch(r"[\w.-]{1,60}",parts[0]):
            raise ValueError("프로젝트 이름을 먼저 적어 주세요. 예시  /shift-save 앱 작업 진행 상황")
        name=parts[0]
        note=parts[1] if len(parts)>1 else ""
        with self.engine.lock:
            if action=="save":
                with self.engine.db:
                    self.engine.db.execute("INSERT OR REPLACE INTO notes VALUES (?,?)",(name,clean(note,12000)))
                return f"{name} 프로젝트 메모를 이 PC에 저장했습니다."
            row=self.engine.db.execute("SELECT body FROM notes WHERE project=?",(name,)).fetchone()
            if not row:raise ValueError("저장된 프로젝트 메모가 없습니다.")
            if action=="memory":return row[0]
            if not self.allow_notes and any(r["kind"]!="local" and self.allowed(r) for r in self.authorized):
                raise ValueError("프로젝트 메모는 로컬에 보관 중입니다. 설정에서 이번 실행의 메모 전송을 허용하세요.")
            return self.submit("next","프로젝트 메모 (참고 자료)\n"+row[0]+"\n현재 요청\n"+clean(note,18000))

    def control(self,key,action):
        with self.engine.lock:
            j=self.engine.read(key)
            if action not in ("pause","cancel","resume") or (action=="resume" and not self.valid_job(j)):
                raise ValueError("현재 허용된 연결과 작업 범위를 확인하세요.")
            self.engine.control(key,action)

    def recheck(self):
        with self.engine.lock:
            for k,m in list(self.engine.limits.items()):
                if m["reason"] in ("auth","catalog_changed"):
                    del self.engine.limits[k]
            with self.engine.db:
                self.engine.db.execute("INSERT OR REPLACE INTO records VALUES(?,?)",
                                       ("_limits",json.dumps(self.engine.limits)))

    def info(self,what):
        with self.engine.lock:
            if what=="status":
                return "\n\n".join(f'{j["id"]} · {j["states"][0]} · {j["title"]}' for j in
                                   self.engine.listing("OpenCode")[:20]) or "저장된 작업이 없습니다."
            if what=="doctor":
                ok=self.engine.db.execute("PRAGMA quick_check(1)").fetchone()[0]=="ok"
                return f"AI Shift 데스크톱 · {self.gateway_note} · 기록 검사 {'정상' if ok else '확인 필요'} · 연결 {len(self.routes)}개"
            lines=[self.gateway_note,ORDER]
            if what=="privacy":
                lines.append("선택한 작업자에게 이번 요청 텍스트를 전달합니다. 대화 및 작업 기록은 PC에 저장됩니다.")
            if what=="budget":
                lines.append("실시간 무료·유료 잔액 확인 불가. 횟수는 비용 상한이 아닙니다.")
            def display_order(r):
                if "promo_until" in r:return (0,r["promo_until"])
                if r["kind"] in providers.API_KEYS:return (3,r["expiry"])
                return ({"subscription":1,"free":2,"local":4}[r["kind"]],0)
            for r in sorted(self.authorized,key=display_order):
                state="허용"
                reset=self.priorities.get(r["model"].partition("/")[0],0)
                if reset>time.time():state+=" · 초기화 "+time.strftime("%m-%d %H:%M",time.localtime(reset))
                if r["kind"] in providers.API_KEYS:
                    until=time.strftime("%Y-%m-%d %H:%M",time.localtime(r["expiry"]))
                    g=next((g for g in self.grants if g.route==r),None)
                    if r["expiry"]<=time.time():state="사용 종료"
                    elif "hold" in r:state="조회 전용 · "+API_HOLDS[r["hold"]]
                    elif g and g.exhausted:state="소진 · 재승인 필요"
                    elif g and not g.left:state="횟수 소진 · 재승인 필요"
                    elif g and g.permits(r):state=f"{g.left}회 남음"
                    else:state="조회 전용"
                    if "promo_until" in r:
                        end=time.strftime("%Y-%m-%d %H:%M",time.localtime(r["promo_until"]))
                        state="프로모션 · "+state+" · 만료 "+end
                    if r.get("promo_until")!=r["expiry"]:state+=" · 사용 종료 "+until
                meta=self.engine.limit(r,time.time())
                if meta and (not meta["until"] or meta["until"]>time.time()) and (
                        r["kind"] not in providers.API_KEYS or self.allowed(r)):
                    state+=" · "+{"auth":"로그인 필요","exhausted":"한도 소진","cooldown":"일시 대기",
                                  "catalog_changed":"목록 재확인"}.get(meta["reason"],meta["reason"])
                    if meta["until"]:
                        state+=" · 재확인 "+time.strftime("%m-%d %H:%M",time.localtime(meta["until"]))
                lines.append(f'- {LABELS[r["kind"]]} · {r["model"]} · {state}')
            return "\n\n".join(lines)

    def close(self):
        with self.engine.lock:
            if self.closed:return
            self.closed=True
            self.engine.closing=True
            self.grants.clear()
            if not self.engine.active:
                self.engine.db.close()
