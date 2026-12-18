"""Offline acceptance suite. No account, keys or remote models used."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from aishift import mcp, panel, providers as ai
from aishift.engine import Engine, validate
from aishift.web import Server, lock_home

ROOT = Path(__file__).resolve().parents[1]
A = dict(kind="subscription",model="team/a",confirmed=True)
B = dict(A,model="team/b")
FREE = dict(kind="free",model="opencode/test-free",confirmed=True)
LOCAL = dict(kind="local",model="model",port=1234)


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.e = Engine(self.home, lambda r,p:"ok")
        self.addCleanup(lambda:self.e.db.close())

    def make(self, routes=None, roles=None, **kwargs):
        return self.e.create("p","요청",roles or ["a"],routes or [A],**kwargs)

    def finish(self, key, state="done"):
        end = time.monotonic()+5
        while time.monotonic()<end:
            self.e.schedule()
            steps = self.e.read(key)["steps"]
            if all(s["state"]==state for s in steps):
                return steps
            time.sleep(.01)
        self.fail(str(steps))

    def test_parallel_merge(self):
        gate = threading.Barrier(2,timeout=2)
        def call(r,p):
            if "역할: 종합" in p:
                self.assertIn("team/a",p)
                self.assertIn("team/b",p)
                return "merged"
            gate.wait()
            return r["model"]
        self.e.call = call
        self.assertEqual(self.finish(self.make([A,B],["a","b"]))[-1]["result"],"merged")

    def test_tiers(self):
        used = []
        def call(r,p):
            used.append(r["model"])
            if r["kind"]!="local":
                raise ai.Failure("exhausted")
            return "ok"
        self.e.call = call
        api = dict(kind="gemini",model="api",expiry=time.time()+120,confirmed=True)
        self.finish(self.make([LOCAL,api,A,B,FREE]))
        self.assertEqual(used,[FREE["model"],"team/a","team/b","api","model"])

    def test_rate_limit_no_escalation(self):
        self.e.call = lambda *args:ai.check_error({},429,10)
        s = self.finish(self.make([A,LOCAL]),"waiting")[0]
        self.assertEqual(s["attempt"],1)
        self.assertGreater(s["wake"],time.time())

    def test_auto_retry(self):
        key = self.make()
        self.e.call = lambda *args:ai.check_error({},429,.15)
        self.finish(key,"waiting")
        self.e.call = lambda *args:"ok"
        self.assertEqual(self.finish(key)[0]["attempt"],2)
        self.assertFalse(self.e.limits)

    def test_only_unfinished_steps_retried(self):
        def call(r,p):
            if r["model"]=="team/b":
                raise ai.Failure("exhausted")
            return "ok"
        self.e.call=call
        result=self.finish(self.make([A,B],["one","two"]))
        self.assertEqual([s["attempt"] for s in result],[1,2,1])

    def test_unapproved(self):
        for r in [dict(A,confirmed=False),dict(FREE,model="opencode/paid"),
                  dict(kind="openai",model="test",confirmed=True,expiry=1),
                  dict(LOCAL,port=70000),dict(A,model="bad;echo")]:
            with self.assertRaises(ValueError):
                validate([r])

    def test_changed_catalog(self):
        with patch.object(ai,"free_models",return_value=[]),patch.object(ai,"opencode") as cli:
            with self.assertRaisesRegex(ai.Failure,"catalog_changed"):
                ai.complete(FREE,"test")
            cli.assert_not_called()

    def test_parse_catalog(self):
        sample="\x1b[32mopencode/demo-free\x1b[0m\nopencode/demo-free\nother/demo-free\nopencode/paid\nopencode/test-free;run"
        self.assertEqual(ai.parse_catalog(sample),["opencode/demo-free"])
        self.assertEqual(panel.select(["a","b"],"2 1 2"),["b","a"])
        with self.assertRaises(ValueError):
            panel.select(["a"],"0")

    def test_auth_not_quota(self):
        self.e.call = lambda *args:ai.check_error({"code":"insufficient_quota"},403)
        key=self.make([A,LOCAL])
        self.assertEqual(self.finish(key,"review")[0]["attempt"],1)
        self.e.call = lambda *args:"ok"
        self.e.control(key,"recheck")
        self.assertEqual(self.finish(key)[0]["model"],"team/a")

    def test_user_pause_cancel(self):
        k=self.make()
        self.e.control(k,"pause")
        self.finish(k,"paused")
        self.e.control(k,"cancel")
        self.e.control(k,"resume")
        self.finish(k,"cancelled")

    def test_restart(self):
        k=self.make()
        job=self.e.jobs[k]
        job["steps"][0]["state"]="running"
        self.e.save(job,"simulate crash")
        self.e.db.close()
        self.e=Engine(self.home,lambda *args:"recovered")
        self.finish(k,"review")
        self.e.control(k,"resume")
        self.finish(k)

    def test_import(self):
        key=self.make(external=True)
        doc=json.loads(self.e.packet(key).splitlines()[1])
        doc["result"]="완료"
        for k in ("task_id","context_hash","task_version","agent","schema"):
            with self.assertRaises(ValueError):
                self.e.ingest(key,json.dumps(dict(doc,**{k:"wrong"})))
        self.e.ingest(key,json.dumps(doc))
        self.e.ingest(key,json.dumps(doc))
        with self.assertRaises(ValueError):
            self.e.ingest(key,json.dumps(dict(doc,result="conflict")))
        self.assertEqual(self.finish(key)[0]["result"],"완료")

    def test_mcp_project(self):
        key=self.make()
        self.finish(key)
        self.assertEqual(mcp.lookup(self.home,"other","list_tasks",{}),[])
        with self.assertRaises(ValueError):
            mcp.lookup(self.home,"other","get_task_result",{"id":key})
        self.assertEqual(mcp.lookup(self.home,"p","get_task_result",{"id":key})["steps"][0]["result"],"ok")

    def test_lock(self):
        with lock_home(self.home):
            with self.assertRaises(SystemExit):
                lock_home(self.home)

    def test_http_boundaries(self):
        with Server(self.e) as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                for headers in ({},{"Host":"bad","X-Shift":srv.secret},{"Origin":"https://bad","X-Shift":srv.secret}):
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        client.open(urllib.request.Request(srv.origin+"/api/jobs",headers=headers))
                    self.assertEqual(err.exception.code,403)
                with client.open(urllib.request.Request(srv.origin+"/api/jobs",headers={"X-Shift":srv.secret})) as res:
                    self.assertEqual(json.load(res)["jobs"],[])
            finally:
                srv.shutdown()

    def test_local_protocol(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_POST(self):
                assert self.path=="/v1/chat/completions"
                value=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices":[{"message":{"content":value["model"]}}]}).encode())
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                self.assertEqual(ai.complete(dict(LOCAL,port=srv.server_port),"test"),"model")
            finally:
                srv.shutdown()

    def test_workspace_preservation(self):
        original=self.home/"opencode.json"
        original.write_text("user")
        with self.assertRaises(SystemExit):
            panel.write_config(self.home,self.home,2,["abc"],True)
        self.assertEqual(original.read_text(),"user")
        original.unlink()
        files=panel.write_config(self.home,self.home,2,["abc"],True)
        files[0][0].write_text("changed")
        panel.remove_generated(files)
        self.assertEqual(files[0][0].read_text(),"changed")
        self.assertFalse(files[-1][0].exists())

    def test_cli_configs(self):
        for major in (1,2):
            panel.write_config(self.home,self.home,major,["opencode/test-free"])
            cfg=json.loads((self.home/"opencode.json").read_text())
            self.assertEqual("servers" in cfg["mcp"],major==2)

    @unittest.skipIf(os.name=="nt","POSIX fixture executable")
    def test_panel_to_mcp_to_workers(self):
        # Mimic only the CLI contract. This is not a live model call.
        exe=self.home/"opencode"
        exe.write_text("#!"+sys.executable+"\n"+(ROOT/"tests"/"fake_cli.py").read_text(encoding="utf-8"))
        exe.chmod(0o700)
        env=dict(os.environ,PATH=str(self.home)+os.pathsep+os.environ["PATH"])
        proc=subprocess.run([sys.executable,str(ROOT/"start.py"),"--home",str(self.home/"demo")],
                            env=env,input=b"all\n",capture_output=True,timeout=20)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertIn(b"panel-ok",proc.stdout)
        self.assertFalse((self.home/"demo"/"panel-session.json").exists())
