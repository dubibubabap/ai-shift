"""Server-side policy. No model-supplied arguments grant billing permission."""
import os
import time
import shutil
from . import providers, safety, __version__


def direct(route):
    return route["kind"] in providers.API_KEYS


def install_gate(engine):
    # Bind the running session to the exact credentials present at start.
    # Never persist a key or fingerprint. Require fresh, out-of-band consent.
    bound = {k:os.environ.get(v) for k,v in providers.API_KEYS.items()}

    def confirm(route, prompt):
        kind = route["kind"]
        def valid():
            return (bound[kind] and bound[kind] == os.environ.get(providers.API_KEYS[kind])
                    and route.get("confirmed") is True and time.time() < route.get("expiry",0))
        if not valid():
            return False
        return safety.approve(
            f"직접 API · {kind} / {route['model']}",
            prompt,
            "자동 사용 제외 · 실제 잔액과 청구 조직은 미확인입니다. 현재 키의 조직, 남은 무료분과 "
            "유료 잔액·후불·자동 충전 차단을 공급자에서 모두 확인한 경우에만 승인하세요. "
            "이번 요청은 최대 출력 2,048 토큰이며 비용 상한이 아닙니다. 불확실하면 취소하세요."
        ) and bool(valid())

    engine.approve_api = confirm


def report(server, name):
    local_only = getattr(server,"local_only",False)
    routes = server.routes
    chat = getattr(server,"chat",None) or "OpenCode 기본 모델 · 직접 확인 필요"
    if name == "privacy":
        return {
            "모드":"로컬 전용" if local_only else "일반",
            "채팅 수신자":chat,
            "작업자 후보":[r["kind"]+"/"+r["model"] for r in routes],
            "동기화 폴더":bool(server.bridge),
            "설명":"요청과 단계 결과는 이 작업 공간의 로컬 SQLite에 평문 저장합니다. "
                  "자동 전환은 등록된 역할만 지원합니다. " +
                  ("로컬 서버의 자체 통신은 서버 설정을 확인하세요." if local_only else
                   "채팅 모델은 명령과 반환값을 받습니다. /shift-local도 동일합니다. "
                   "작업자에게는 요청과 종합용 초안이 전달될 수 있습니다.")}
    if name == "budget":
        with server.engine.lock:
            attempts = sum(s["attempt"] for j in server.engine.jobs.values() for s in j["steps"])
        return {"실시간 무료 잔액":"조회 불가", "유료 잔액":"미확인", "직접 API 자동 사용":False,
                "포함 혜택 안내":["https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions",
                        "https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans",
                        "https://aistudio.google.com/docs/google-ai-plans"],
                "직접 API":[{"공급자":r["kind"],"모델":r["model"],
                    "키 있음":bool(os.environ.get(providers.API_KEYS[r["kind"]])),
                    "종료 시각":time.strftime("%Y-%m-%d %H:%M %Z",time.localtime(r["expiry"])),
                    "만료":time.time() >= r["expiry"],
                    "유료 전환 차단":"자동 검증 불가 · 매 요청 로컬 승인 필요"}
                    for r in routes if direct(r)],
                "참고":"작업자 호출 수에는 채팅·제목·공급자 내부 재시도가 포함되지 않습니다.",
                "작업자 시도 누계":attempts}
    local = []
    for route in routes:
        if route["kind"] == "local":
            ready = any(m["model"] == route["model"] for m in providers.local_models([route["port"]]))
            local.append({"모델":route["model"], "목록 응답":ready})
    with server.engine.lock:
        ok = server.engine.db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
    return {"버전":__version__,"OpenCode 주 버전":getattr(server,"major",None),
            "현재 채팅":chat,"등록 경로 수":len(routes),"로컬 서버":local,"기록 DB 정상":ok,
            "여유 MB":shutil.disk_usage(server.engine.home).free//1048576,
            "MCP":"연결됨","인증과 요금":"모델 생성 및 잔액 추측 없이 확인 가능한 항목만 표시",
            "조치":"로컬 서버를 실행하고 설정을 확인하세요." if any(not x["목록 응답"] for x in local) else
                   "연결 변경은 일반 모드 setup에서 진행하세요."}
