"""Trusted local setup. The assistant can select routes but never authorize new ones."""
from datetime import datetime
import getpass
import json
import os
from pathlib import Path
import re
import sys
import time

from . import providers
from .engine import validate

PROFILE = "panel-profile.json"
TYPES = ("subscription", "free", *providers.API_KEYS, "local")


def select(candidates, raw):
    if not candidates:
        raise ValueError("무료 표시 모델이 없습니다. setup으로 다른 연결을 등록하세요.")
    if raw.strip().lower() == "all":
        return candidates[:12]
    numbers = raw.replace(",", " ").split()
    if not numbers or not all(n.isdecimal() and 1 <= int(n) <= len(candidates) for n in numbers):
        raise ValueError("표시된 모델 번호를 입력하세요.")
    models = list(dict.fromkeys(candidates[int(n)-1] for n in numbers))
    if len(models) > 12:
        raise ValueError("최대 12개까지 선택하세요.")
    return models


def free_routes(models):
    return [dict(kind="free", model=m, confirmed=True) for m in models]


def checked(routes, *, maximum=12):
    """Retain only public route descriptors, never credential fields."""
    if not isinstance(routes, list):
        raise ValueError("모델 목록 형식 오류")
    if not routes:
        return []
    cleaned = []
    for route in routes:
        if not isinstance(route, dict):
            raise ValueError("모델 설정 오류")
        model = route.get("model")
        if not isinstance(model, str) or re.search(r"(^|/)(sk-|AIza|ghp_|ya29\.|Bearer )", model):
            raise ValueError("모델 이름만 입력하세요. 키를 입력하면 안 됩니다.")
        item = {k:route[k] for k in ("kind","model","confirmed","expiry","port") if k in route}
        if item["kind"] in providers.API_KEYS:
            item.update({k:route[k] for k in ("promo_until","hold") if k in route})
        if item["kind"]=="subscription" and route.get("group"):
            if not re.fullmatch(r"[\w.-]{1,64}",route["group"]):
                raise ValueError("공유 한도 이름을 확인하세요.")
            item["group"] = route["group"]
        cleaned.append(item)
    validate(cleaned, maximum=maximum)
    return cleaned


def available(route, now=None):
    kind = route["kind"]
    if kind in providers.API_KEYS:
        if route["expiry"] <= (time.time() if now is None else now):
            return "expired"
        if not os.environ.get(providers.API_KEYS[kind]):
            return "key_missing"
    return "ready"


def save(home, routes, bridge):
    data = {"routes": checked(routes), "bridge": str(bridge) if bridge else ""}
    tmp = home / (PROFILE+".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(home/PROFILE)


def load(home, candidates):
    path = home / PROFILE
    if not path.is_file():
        return [], None
    doc = json.loads(path.read_text(encoding="utf-8"))
    routes = []
    for r in doc["routes"]:
        if r["kind"] == "free" and r["model"] not in candidates:
            print("현재 무료 목록에서 제외됨", r["model"])
            continue
        if r["kind"] in providers.API_KEYS and float(r["expiry"]) <= time.time():
            print("크레딧 설정 만료",r["kind"])
            continue
        routes.append(r)
    bridge = Path(doc["bridge"]) if doc.get("bridge") else None
    return checked(routes), bridge


def add_route(routes, cmd):
    if cmd == "sub":
        print("OpenCode에 로그인한 구독 전용 모델만 입력하세요. 추가 과금 차단을 직접 확인하세요.")
        names = input("모델 ID (provider/model, 여러 개는 공백으로 구분) > ").split()
        if input("구독 적용과 추가 과금 차단을 확인했으면 yes > ").strip().lower() != "yes":
            return routes
        extra = [dict(kind="subscription",model=m,confirmed=True) for m in names]
    elif cmd == "local":
        found = providers.local_models()
        for i, item in enumerate(found,1):
            print(i, item["model"], "포트", item["port"])
        raw = input("검색된 번호 또는 포트와 모델 ID (예: 11434 my-model) > ").strip()
        if raw.isdecimal() and 1 <= int(raw) <= len(found):
            extra = [dict(kind="local",**found[int(raw)-1])]
        else:
            port, name = raw.split(maxsplit=1)
            extra = [dict(kind="local",model=name,port=int(port))]
    elif cmd in providers.API_KEYS:
        name = input("API 모델 ID (키 입력 금지) > ").strip()
        date = input("사용 종료 시각 (PC 현지 시간, YYYY-MM-DD HH:MM) > ").strip()
        expiry = datetime.strptime(date,"%Y-%m-%d %H:%M").timestamp()
        print("무료 잔액이나 초과 과금 차단을 자동 확인할 수 없습니다.")
        print("자동 인계에서 제외됩니다. 직접 요청도 매번 별도 승인 창에서 확인해야 합니다.")
        if input("잔여 크레딧과 제공자 측 추가 과금 차단을 확인했으면 yes > ").strip().lower() != "yes":
            return routes
        extra = [dict(kind=cmd,model=name,expiry=expiry,confirmed=True)]
    else:
        raise ValueError("목록에서 연결 방식을 선택하세요.")
    return checked(routes+extra)


def show(routes):
    for index,r in enumerate(routes,1):
        until = datetime.fromtimestamp(r["expiry"]).strftime("%Y-%m-%d %H:%M") if "expiry" in r else ""
        print(index, r["kind"], r["model"], r.get("port",""), until, available(r))


def setup(home, candidates, routes, bridge):
    while True:
        print("\n--- AI Shift 연결 설정 ---")
        show(routes)
        print("Gemini 웹", "파일 교환 활성" if bridge else "복사 · 붙여넣기")
        print("free 무료 | sub 구독 | group 한도 묶기 | openai, claude, gemini API | local 로컬 | web 동기화 폴더")
        cmd = input("연결 추가, del 번호, clear 초기화, Enter 저장 및 시작 > ").strip().lower()
        try:
            if not cmd:
                save(home, routes, bridge)
                return routes, bridge
            if cmd == "clear":
                routes, bridge = [], None
            elif cmd.startswith("del "):
                index = int(cmd.split()[1])
                if not 1 <= index <= len(routes):
                    raise ValueError
                routes = routes[:index-1]+routes[index:]
            elif cmd == "group":
                name = input("공급자에서 공유를 확인한 한도 이름 (빈칸은 묶음 해제) > ").strip()
                indexes = {int(n)-1 for n in input("구독 번호를 공백으로 구분 > ").split()}
                if not indexes or any(i<0 or i>=len(routes) or routes[i]["kind"]!="subscription" for i in indexes):
                    raise ValueError
                routes = checked([dict(r,group=name) if i in indexes else r for i,r in enumerate(routes)])
            elif cmd == "free":
                raw = input("무료 모델 번호 (예: 1 3 또는 all) > ")
                extra = free_routes(select(candidates,raw))
                routes = checked([r for r in routes if r["kind"]!="free"]+extra)
            elif cmd == "web":
                print("기존 동기화 폴더 아래 AI_SHIFT_WEB에 /shift-web 요청이 저장됩니다.")
                raw = input("전용으로 쓸 상위 폴더 경로 (빈칸은 파일 교환 해제) > ").strip().strip('"')
                if raw:
                    base = Path(raw).expanduser().resolve()
                    if not base.is_dir() or (base/"AI_SHIFT_WEB").is_symlink():
                        raise ValueError("기존 폴더를 지정하세요.")
                    target = base / "AI_SHIFT_WEB"
                    target.mkdir(mode=0o700,exist_ok=True)
                    bridge = target
                else:
                    bridge = None
            else:
                routes = add_route(routes,cmd)
        except (ValueError, OSError, OverflowError, IndexError):
            print("등록할 수 없습니다. 중복, 번호, 포트, 모델 ID와 유효기간을 확인하세요.")


def configure(home, candidates):
    try:
        routes, bridge = load(home,candidates)
    except (OSError,ValueError,TypeError,KeyError,OverflowError):
        print("저장된 설정을 불러올 수 없습니다. setup으로 다시 등록하세요.")
        routes, bridge = [], None
    print("AI Shift · OpenCode\n현재 무료 표시 후보")
    for i, model in enumerate(candidates,1):
        print(i,model)
    print("저장한 연결")
    show(routes)
    print("요금과 데이터 정책을 확인하세요. 선택한 모델에 요청과 초안을 전송합니다.")
    print("기본 채팅 모델에도 명령과 결과가 전달됩니다. 웹 파일 교환", "켜짐" if bridge else "꺼짐")
    while True:
        choice = input("setup 연결 설정 | Enter 저장한 설정 | 번호 또는 all 이번만 무료 | default 기본 채팅+웹 > ").strip().lower()
        if choice=="setup":
            routes,bridge = setup(home,candidates,routes,bridge)
            break
        if choice=="default":
            return [],None
        if not choice and (home/PROFILE).exists():
            break
        try:
            return free_routes(select(candidates,choice)),None
        except ValueError as exc:
            print(exc)
    for kind,env in providers.API_KEYS.items():
        if any(r["kind"]==kind for r in routes) and not os.environ.get(env):
            if sys.stdin.isatty():
                key = getpass.getpass(f"{env} 없음 · 이번 실행용 키 입력 (빈칸은 사용 안 함) > ").strip()
                if key:
                    os.environ[env] = key
    return routes,bridge


def chat_model(routes):
    # Raw API/local worker IDs are never valid OpenCode TUI routing instructions here.
    for kind in ("free","subscription"):
        for r in routes:
            if r["kind"]==kind:
                return r["model"]
    return None
