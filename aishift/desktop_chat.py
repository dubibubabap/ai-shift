"""OpenCode 2 text-only desktop bridge. No tool execution, API keys or grant creation in chat."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import secrets
import time

from .desktop_routes import MODES, atomic
from .engine import parse_document

DESCRIPTIONS={
    "check":"두 모델의 독립 답변 검증 · 로컬이 있으면 종합",
    "save":"프로젝트명 진행 상황 · 로컬 메모 저장", "memory":"프로젝트명 · 저장된 메모 보기",
    "next":"프로젝트명 요청 · 메모를 포함해 이어서 작업",
    "web":"Gemini 웹용 작업 만들기", "packet":"작업 ID · Gemini 전달문 다시 보기",
    "import":"Gemini 웹 결과 JSON 가져오기",
    "settings":"연결 설정 창 열기", "models":"활성 연결과 상태", "budget":"무료 API 허용 횟수와 만료 시각",
    "auto":"승인한 프로모션 → 구독 → 무료 모델 → 일반 무료 API → 로컬", "fast":"한 번 요청하고 한도 소진 시 인계",
    "sub":"구독만", "free":"무료 모델만", "api":"승인된 무료 API만", "safe":"이 요청은 로컬에서만 처리",
    "openai":"OpenAI 무료 API만","claude":"Claude 무료 API만","gemini":"Gemini 무료 API만",
    "local":"로컬만","status":"작업 ID 목록","result":"저장된 결과","pause":"작업 일시정지",
    "resume":"중단 작업 재개","cancel":"남은 작업 취소","doctor":"기록 검사","privacy":"전송 범위"}


def project(root,chat):
    config=dict(model="ai-shift/auto",small_model="ai-shift/title",enabled_providers=["ai-shift"],
                update="disable",warming=False,share="disabled",snapshots=False,
                permissions=[dict(action="*",resource="*",effect="deny")],
                providers={"ai-shift":dict(name="AI Shift",package="@ai-sdk/openai-compatible",
                    settings=dict(baseURL=chat.base,apiKey=chat.token),
                    models={m:dict(name=name,capabilities=dict(tools=False,input=["text"],output=["text"]))
                            for m,name in (("auto","AI Shift Auto"),("title","AI Shift · 제목 전용"))})})
    for cmd,desc in DESCRIPTIONS.items():
        text=f"---\ndescription: {desc}\n---\n/shift-{cmd} $ARGUMENTS\n"
        atomic(root/"AI Shift"/".opencode"/"commands"/f"shift-{cmd}.md",text)
    # Credentials for the loopback endpoint stay outside the project.
    global_cfg=json.loads(json.dumps(config))
    global_cfg["model"]="ai-shift/title"
    del global_cfg["providers"]["ai-shift"]["models"]["auto"]
    atomic(root/"profile"/"XDG_CONFIG_HOME"/"opencode"/"opencode.json",json.dumps(global_cfg,indent=2))
    # The auto model is only available inside the dedicated AI Shift project.
    local_cfg=json.loads(json.dumps(config))
    del local_cfg["providers"]["ai-shift"]["settings"]
    atomic(root/"AI Shift"/"opencode.json",json.dumps(local_cfg,indent=2))
    return config


def current_text(messages):
    if not isinstance(messages,list) or not messages or messages[-1].get("role")!="user":
        raise ValueError("마지막 요청 텍스트를 확인하세요.")
    value=messages[-1]["content"]
    if isinstance(value,list):
        if len(value)!=1 or value[0].get("type")!="text":
            raise ValueError("첨부를 제외하고 텍스트 하나만 입력하세요.")
        value=value[0]["text"]
    if not isinstance(value,str) or not value.strip():
        raise ValueError("요청을 입력하세요.")
    return value.strip()


class Chat(ThreadingHTTPServer):
    def __init__(self,desktop,settings):
        super().__init__(("127.0.0.1",0),Handler)
        self.desktop=desktop
        self.settings=settings
        self.host=f"127.0.0.1:{self.server_port}"
        self.base="http://"+self.host+"/v1"
        self.token=secrets.token_urlsafe(32)

    def service_actions(self):
        self.desktop.engine.schedule()

    def handle_error(self,request,client_address):
        # Do not log a request or its headers.
        pass

    def answer(self,doc):
        if doc.get("model")=="title":
            return "AI Shift · "+time.strftime("%m/%d %H:%M")
        if doc.get("model")!="auto":
            raise ValueError("AI Shift Auto 모델을 선택하세요.")
        text=current_text(doc["messages"])
        cmd="auto"
        if text.startswith("/"):
            parts=text.split(maxsplit=1)
            cmd=parts[0].removeprefix("/shift-")
            if not parts[0].startswith("/shift-") or cmd not in DESCRIPTIONS:
                return "명령을 확인하세요. /shift-settings 에서 연결을 설정할 수 있습니다."
            text=parts[1].strip() if len(parts)>1 else ""
        d=self.desktop
        if cmd=="settings":
            self.settings.set()
            return "AI Shift 연결 설정 창을 열었습니다. 키는 채팅에 입력하지 마세요."
        if cmd in {"status","models","budget","doctor","privacy"}:
            return d.info(cmd)
        mode="subscription" if cmd=="sub" else cmd
        if cmd in ("save","memory"):return d.memory(text,cmd)
        if cmd in ("web","packet"):
            key=d.engine.create("OpenCode",text,["Gemini 웹"],[],external=True,panel_mode="desktop-web") if cmd=="web" else text
            return ("[Gemini 웹 열기](https://gemini.google.com/app) · 아래 요청을 직접 제출하거나 예약하세요. "
                    "완료된 JSON은 /shift-import 뒤에 붙여넣으세요.\n\n"+d.engine.packet(key))
        if cmd=="import":
            key=parse_document(text).get("task_id")
            if not isinstance(key,str):raise ValueError("Gemini 작업 ID를 확인하세요.")
            d.engine.ingest(key,text)
            return "결과 저장 완료 · /shift-result "+key
        if cmd=="next":
            key=d.memory(text,"next")
        elif mode in MODES:
            key=d.submit(mode,text)
        else:
            key=text
            if len(key)!=16 or not all(c in "0123456789abcdef" for c in key):
                raise ValueError("/shift-status 에서 작업 ID를 확인하세요.")
            if cmd!="result":
                d.control(key,cmd)
        end=time.monotonic()+(24 if mode in MODES else 0)
        while True:
            job=d.engine.read(key)
            step=next((s for s in job["steps"] if s["state"]!="done"),job["steps"][-1])
            if step["state"] not in ("running","queued") or time.monotonic()>=end:
                break
            time.sleep(.1)
        state=step["state"]
        label={"done":"완료","queued":"대기","running":"처리 중","waiting":"한도 회복 대기",
               "review":"확인 필요","paused":"일시정지","cancelled":"취소됨"}.get(state,state)
        body=step["result"] if state=="done" else f"{label} · {step['reason']}\n\n결과 조회  `/shift-result {key}`"
        if job["panel_mode"]=="desktop-check" and state=="done":
            if len(job["steps"])==2:body="\n\n".join(s["model"]+"\n\n"+s["result"] for s in job["steps"])
            else:body+="\n\n검증 모델  "+" · ".join(s["model"] for s in job["steps"][:2])
        notice=[]
        for r in job["routes"]:
            meta=d.engine.limit(r,time.time())
            if meta and (not meta["until"] or meta["until"]>time.time()):
                if meta["reason"]=="auth":
                    notice.append(f'{r["model"].split("/")[0]} 로그인 필요')
                elif meta["reason"]=="exhausted":
                    kind={"free":"무료 모델","subscription":"구독"}.get(r["kind"],r["kind"])
                    notice.append(kind+" 한도 소진")
        if notice:
            body+="\n\n"+" · ".join(dict.fromkeys(notice))+"  \n연결 확인  /shift-settings"
        return body+f"\n\n---\n{step['model']} · {label} · `{key}`"


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def do_POST(self):
        h=self.headers
        if (h.get_all("Host")!=[self.server.host] or "Origin" in h or "Sec-Fetch-Site" in h
                or not hmac.compare_digest(h.get("Authorization","").encode(),("Bearer "+self.server.token).encode())):
            return self.send_error(403)
        if self.path!="/v1/chat/completions":
            return self.send_error(404)
        if (h.get_content_type()!="application/json" or "Transfer-Encoding" in h or
            len(h.get_all("Content-Length",[]))!=1 or not h["Content-Length"].isdigit()
                or len(h["Content-Length"])>8 or not 0<int(h["Content-Length"])<=4_000_000):
            return self.send_error(400)
        try:
            doc=json.loads(self.rfile.read(int(h["Content-Length"])))
            if not isinstance(doc,dict):
                return self.send_error(400)
        except (ValueError,RecursionError):
            return self.send_error(400)
        try:
            answer=self.server.answer(doc)
        except (ValueError,TypeError,AttributeError,KeyError,IndexError,RecursionError) as exc:
            answer=str(exc) if type(exc) is ValueError else "입력과 작업 ID를 확인하세요."
        common=dict(id="chatcmpl-"+secrets.token_hex(8),created=int(time.time()),model=doc.get("model"))
        msg=dict(role="assistant",content=answer)
        if doc.get("stream"):
            mime="text/event-stream"
            def chunk(delta,finish):
                part=dict(index=0,delta=delta,finish_reason=finish)
                return "data: "+json.dumps(dict(**common,object="chat.completion.chunk",choices=[part]))+"\n\n"
            body=chunk(msg,None)+chunk({},"stop")+"data: [DONE]\n\n"
        else:
            mime="application/json"
            body=json.dumps(dict(**common,object="chat.completion",
                                 choices=[dict(index=0,message=msg,finish_reason="stop")]))
        data=body.encode()
        self.send_response(200)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(data)
