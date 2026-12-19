"""Optional managed OmniRoute. Only loopback backends, one isolated instance per run."""
import hmac
import http.cookiejar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request

from . import providers, safety

VERSION="3.8.55"
INTEGRITY="sha512-f89sxd2JND/6xqzLtot8p2tkbX+LEDUjhsLqEsTzy/3GA01YT412E9Y0y8XDUsaoLdspg3QdfWHbGB9dO2VcKw=="


def engine_dir():
    return Path(os.environ["LOCALAPPDATA"])/"AIShift"/"engines"/("omniroute-"+VERSION)


def version_ok(v):
    if not re.fullmatch(r"v?\d+\.\d+\.\d+",v.strip()):return False
    x=tuple(map(int,v.strip().lstrip("v").split(".")))
    return (22,22,2)<=x<(23,0,0) or 24<=x[0]<27


def available():
    base=engine_dir()
    try:
        entry=json.loads((base/"package-lock.json").read_text(encoding="utf-8"))["packages"]["node_modules/omniroute"]
        return (entry["version"]==VERSION and entry["integrity"]==INTEGRITY and
                (base/"node_modules/omniroute/dist/server.js").is_file() and bool(shutil.which("node")))
    except (OSError,ValueError,KeyError,TypeError):return False


def install():
    node=shutil.which("node")
    npm=Path(node).parent/"node_modules/npm/bin/npm-cli.js" if node else None
    if not npm or not npm.is_file() or not version_ok(subprocess.check_output(
            [node,"--version"],timeout=8,**providers.hidden()).decode()):
        raise ValueError("Node.js 24 또는 26과 npm이 필요합니다. nodejs.org에서 설치 후 다시 시작하세요.")
    base=engine_dir()
    base.mkdir(parents=True,exist_ok=True)
    subprocess.run([node,str(npm),"install","--registry=https://registry.npmjs.org","--ignore-scripts",
        "--no-fund","--no-audit","--save-exact","--omit=dev","omniroute@"+VERSION],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        cwd=base,env=providers.cli_env(),timeout=600,check=True,**providers.hidden())
    if not available():raise ValueError("패키지 버전과 무결성 정보를 확인할 수 없습니다.")


def eligible(route):
    return route["kind"] in ("local","subscription","free")


def environment(home,port):
    env=safety.isolated_env(home)
    env.update(PORT=str(port),HOSTNAME="127.0.0.1",HOST="127.0.0.1",API_HOST="127.0.0.1",
               DATA_DIR=str(home/"data"),OMNIROUTE_DATA_DIR=str(home/"data"),
               INITIAL_PASSWORD=secrets.token_hex(25),JWT_SECRET=secrets.token_hex(40),
               API_KEY_SECRET=secrets.token_hex(32),STORAGE_ENCRYPTION_KEY=secrets.token_hex(32),
               REQUIRE_API_KEY="true",NEXT_TELEMETRY_DISABLED="1",OMNIROUTE_DISABLE_BACKGROUND_SERVICES="true",
               OMNIROUTE_DISABLE_CONVERSATION_TRACKING="1",OMNIROUTE_ENABLE_LIVE_WS="0")
    return env


class Worker(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def do_GET(self):
        h=self.headers
        if (self.path!="/v1/models" or h.get_all("Host")!=[self.server.host] or "Origin" in h
                or not hmac.compare_digest(h.get("Authorization","").encode(),("Bearer "+self.server.token).encode())):
            return self.send_error(403)
        data=b'{"object":"list","data":[{"id":"work","object":"model"}]}'
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        self.connection.settimeout(10)
        h=self.headers
        if (self.path!="/v1/chat/completions" or h.get_all("Host")!=[self.server.host] or
            "Origin" in h or "Sec-Fetch-Site" in h or "Transfer-Encoding" in h or
            not hmac.compare_digest(h.get("Authorization","").encode(),("Bearer "+self.server.token).encode())):
            return self.send_error(403)
        try:
            n=int(h["Content-Length"])
            if not 0<n<100000:raise ValueError
            model=json.loads(self.rfile.read(n))["model"]
            response=self.server.invoke(model)
        except (ValueError,TypeError,KeyError,RecursionError):
            return self.send_error(400)
        data=json.dumps(dict(id="chatcmpl-"+secrets.token_hex(6),created=int(time.time()),model=model,
            object="chat.completion",choices=[dict(index=0,message=dict(role="assistant",content=response),
            finish_reason="stop")],usage=dict(prompt_tokens=0,completion_tokens=0,total_tokens=0))).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Broker(ThreadingHTTPServer):
    """Bind a dispatch to one already approved CLI request. Retries cannot submit it twice."""
    def __init__(self,worker):
        super().__init__(("127.0.0.1",0),Worker)
        self.host=f"127.0.0.1:{self.server_port}"
        self.url="http://"+self.host+"/v1"
        self.token=secrets.token_hex(32)
        self.worker=worker
        self.guard=threading.Lock()
        self.pending={}
        self.running=set()
        self.results={}

    def __enter__(self):
        threading.Thread(target=self.serve_forever,args=(.1,),daemon=True).start()
        return self

    def __exit__(self,*args):
        self.shutdown()
        self.server_close()

    def issue(self,route,text):
        if route["kind"] not in ("subscription","free"):raise ValueError("CLI 연결만 허용됩니다.")
        ticket="job-"+secrets.token_hex(20)
        with self.guard:self.pending[ticket]=(route,text)
        return ticket

    def invoke(self,ticket):
        with self.guard:
            route,text=self.pending.pop(ticket)
            self.running.add(ticket)
        try:
            result=self.worker(route,text)
        except providers.Failure as e:
            result=e
        except Exception:
            result=providers.Failure("interrupted")
        with self.guard:
            if ticket in self.running:
                self.running.discard(ticket)
                self.results[ticket]=result
        return "unavailable" if isinstance(result,providers.Failure) else result

    def finish(self,ticket):
        with self.guard:
            self.pending.pop(ticket,None)
            self.running.discard(ticket)
            result=self.results.pop(ticket,None)
        if isinstance(result,providers.Failure):raise result
        if result is None:raise providers.Failure("interrupted")
        return result


class Omni:
    def __init__(self,home,worker):
        self.home=home
        self.worker=worker
        self.proc=self.temp=self.broker=None
        self.guard=threading.Lock()
        self.local=set()
        self.session=None

    def api(self,path,body=None):
        h={"Content-Type":"application/json","Origin":self.base}
        req=urllib.request.Request(self.base+path,json.dumps(body).encode() if body else None,h)
        with self.session.open(req,timeout=25) as r:
            return json.loads(r.read(2_000_000))

    def register(self,prefix,url,token):
        node=self.api("/api/provider-nodes",dict(name=prefix,type="openai-compatible",
            prefix=prefix,baseUrl=url,apiType="chat"))["node"]
        conn=self.api("/api/providers",dict(provider=node["id"],name=prefix,apiKey=token,priority=1))["connection"]
        # Registration asynchronously probes /models. Do not race the activation.
        for _ in range(30):
            if any(c.get("id")==conn["id"] and c.get("isActive")
                   for c in self.api("/api/providers").get("connections",[])):return
            time.sleep(.15)
        raise ValueError("OmniRoute에서 연결 상태를 확인할 수 없습니다.")

    def start(self):
        if not available():raise ValueError("OmniRoute 설치가 필요합니다.")
        self.temp=tempfile.TemporaryDirectory(prefix="omni-",dir=self.home,ignore_cleanup_errors=True)
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port=s.getsockname()[1]
        self.base=f"http://127.0.0.1:{port}"
        env=environment(Path(self.temp.name),port)
        package=engine_dir()/"node_modules/omniroute"
        self.proc=subprocess.Popen([shutil.which("node"),str(package/"dist/server.js")],cwd=package,env=env,
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,**providers.hidden())
        for _ in range(100):
            if self.proc.poll() is not None:raise ValueError("OmniRoute 시작 실패")
            try:
                socket.create_connection(("127.0.0.1",port),.2).close()
                break
            except OSError:time.sleep(.1)
        else:raise ValueError("OmniRoute 연결 시간 초과")
        self.session=urllib.request.build_opener(urllib.request.ProxyHandler({}),providers.NoRedirect(),
                                                  urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.api("/api/auth/login",{"password":env["INITIAL_PASSWORD"]})
        self.session.addheaders=[("x-omniroute-csrf",self.api("/api/auth/csrf")["token"])]
        self.key=self.api("/api/keys",{"name":"AI Shift"})["key"]
        self.broker=Broker(self.worker)
        self.broker.__enter__()
        self.register("shiftwork",self.broker.url,self.broker.token)

    def call(self,route,text):
        if not eligible(route) or not self.proc or self.proc.poll() is not None:
            raise providers.Failure("connection")
        if route["kind"]=="local":
            port=int(route["port"])
            prefix=f"shiftlocal{port}"
            with self.guard:
                if port not in self.local:
                    self.session.addheaders=[("x-omniroute-csrf",self.api("/api/auth/csrf")["token"])]
                    self.register(prefix,f"http://127.0.0.1:{port}/v1","local")
                    self.local.add(port)
            model=prefix+"/"+route["model"]
            ticket=None
        else:
            ticket=self.broker.issue(route,text)
            model="shiftwork/"+ticket
            text="Dispatch the authorized job."
        try:
            res=providers.request(self.base+"/v1/chat/completions",
                dict(model=model,messages=[dict(role="user",content=text)],stream=False,max_tokens=2048),
                {"Authorization":"Bearer "+self.key},timeout=260)
        except Exception:
            if ticket:return self.broker.finish(ticket)
            raise
        if ticket:return self.broker.finish(ticket)
        return res["choices"][0]["message"]["content"]

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(8)
        if self.broker:self.broker.__exit__(None,None,None)
        if self.temp:self.temp.cleanup()
