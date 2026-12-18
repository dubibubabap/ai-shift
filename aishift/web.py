"""Loopback dashboard. No browser CORS or remote network access to the UI."""
import json
import os
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__, providers, policy
from .engine import Engine


def lock_home(home):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = (home / "server.lock").open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise SystemExit("AI Shift가 이미 실행 중이거나 잠금 파일에 접근할 수 없습니다.")
    return handle


class Server(ThreadingHTTPServer):
    def __init__(self, engine, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.engine = engine
        self.secret = secrets.token_urlsafe(32)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host

    def service_actions(self):
        self.engine.schedule()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data, mime="application/json"):
        if mime == "application/json":
            data = json.dumps(data)
        body = data.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(body)

    def process(self):
        server, headers = self.server, self.headers
        engine = server.engine
        url = urlsplit(self.path)
        post = self.command == "POST"
        if (headers.get("Host") != server.host or
                headers.get("Origin", None if post else server.origin) != server.origin or
                headers.get("Sec-Fetch-Site") == "cross-site"):
            return self.reply(403,{})
        if hasattr(server,"panel_key") and url.path!="/panel":
            return self.reply(404,{})
        assets = {"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
                  "/style.css":("style.css","text/css")}
        if not post and url.path in assets:
            name, mime = assets[url.path]
            body = (Path(__file__).parent / "ui" / name).read_text(encoding="utf-8")
            return self.reply(200,body.replace("{{TOKEN}}",server.secret),mime)
        if post and url.path=="/panel" and getattr(server,"panel_key",None) and (
                headers.get("X-Panel")==server.panel_key):
            from .panel import dispatch
            size = int(headers.get("Content-Length",0))
            if not 0<size<=1500000:
                raise ValueError
            req = json.loads(self.rfile.read(size))
            return self.reply(200,dispatch(server,req["name"],req["args"]))
        if headers.get("X-Shift") != server.secret:
            return self.reply(403,{})
        if post:
            size = int(headers.get("Content-Length",0))
            if not 0 < size <= 1500000 or headers.get_content_type() != "application/json":
                return self.reply(400,{"error":"JSON 요청 크기 또는 형식 오류"})
            params = json.loads(self.rfile.read(size))
            if not isinstance(params,dict):
                raise TypeError
            if url.path == "/api/new":
                if "panel_mode" in params or any(type(params.get(k,False)) is not bool for k in ("demo","external","merge")):
                    raise TypeError
                routes = params.get("routes",[])
                if any(policy.direct(r) for r in routes) and not all(policy.direct(r) for r in routes):
                    raise ValueError("직접 API는 자동 전환에서 제외됩니다. API만 선택하세요.")
                data = {"id":engine.create(**params)}
            elif url.path == "/api/control":
                engine.control(params["id"],params["action"])
                data = {"ok":True}
            elif url.path == "/api/import":
                engine.ingest(params["id"],params["text"])
                data = {"ok":True}
            elif url.path == "/api/discover":
                data = providers.discover()
            else:
                return self.reply(404,{})
        else:
            args = parse_qs(url.query)
            if url.path == "/api/jobs":
                with engine.lock:
                    data = {"jobs":engine.listing(),"limits":dict(engine.limits),
                            "keys":[k for k,v in providers.API_KEYS.items() if os.environ.get(v)],
                            "version":__version__}
            elif url.path == "/api/job":
                data = engine.read(args["id"][0])
            elif url.path == "/api/packet":
                data = {"text":engine.packet(args["id"][0])}
            else:
                return self.reply(404,{})
        self.reply(200,data)

    def do_GET(self):
        self.connection.settimeout(10)
        try:
            self.process()
        except (TypeError, KeyError, OverflowError, RecursionError, UnicodeError, json.JSONDecodeError):
            self.reply(400,{"error":"작업 ID와 입력 형식을 확인하세요."})
        except ValueError as exc:
            self.reply(400,{"error":str(exc)[:160]})
        except OSError:
            self.close_connection = True

    do_POST = do_GET


def launch(home, port, open_browser):
    with lock_home(home):
        engine = Engine(home,scope="dashboard")
        policy.install_gate(engine)
        for job in engine.jobs.values():
            if any(policy.direct(r) for r in job["routes"]) and any(
                    s["state"] in ("queued","waiting") for s in job["steps"]):
                engine.control(job["id"],"pause")
        with Server(engine, port) as server:
            print("AI Shift", __version__, server.origin, "(Ctrl+C to stop)", flush=True)
            if open_browser:
                threading.Thread(target=webbrowser.open, args=(server.origin,), daemon=True).start()
            try:
                server.serve_forever(poll_interval=0.2)
            except KeyboardInterrupt:
                with engine.lock:
                    engine.closing = True
                print("Stopped.")
