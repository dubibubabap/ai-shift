"""Offline contract and routing checks for the unified OpenCode panel."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from aishift import gemini_web, panel, profiles, providers
from aishift.engine import Engine
from aishift.web import Server

ROOT = Path(__file__).resolve().parents[1]
FREE = dict(kind="free",model="opencode/demo-free",confirmed=True)
SUB = dict(kind="subscription",model="team/sub",confirmed=True)
LOCAL = dict(kind="local",model="offline",port=1234)


class PanelTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()  # Windows TEMP may use the 8.3 alias.
        self.e=Engine(self.home,lambda r,p:r["kind"])
        self.addCleanup(self.e.db.close)
        self.keys=patch.dict(os.environ,{k:"fixture-only" for k in providers.API_KEYS.values()})
        self.keys.start()
        self.addCleanup(self.keys.stop)
        self.apis=[dict(kind=k,model="sample-"+k,expiry=time.time()+180+i*60,confirmed=True)
                   for i,k in enumerate(providers.API_KEYS)]
        self.server=SimpleNamespace(routes=[FREE,SUB,*self.apis,LOCAL],engine=self.e,bridge=None)

    def call(self,name,**args):
        return panel.dispatch(self.server,name,args)

    def run_mode(self,mode):
        key=self.call("submit_task",mode=mode,prompt="test")["id"]
        for _ in range(200):
            self.e.schedule()
            if self.e.read(key)["steps"][-1]["state"]=="done":
                break
            time.sleep(.01)
        self.assertEqual(self.e.read(key)["steps"][-1]["state"],"done")
        return self.call("wait_task",id=key)

    def test_modes_and_numbers(self):
        for kind in ("free","subscription","local","openai","gemini","claude"):
            self.assertEqual(self.run_mode(kind)["result"],kind)
        self.assertEqual(self.run_mode("api")["result"],"openai")
        self.assertEqual(self.run_mode("6")["result"],"local")

    def test_auto_tiers(self):
        calls=[]
        def fake(r,p):
            calls.append(r["kind"])
            if r["kind"]!="local":
                raise providers.Failure("exhausted",60)
            return "final"
        self.e.call=fake
        self.assertEqual(self.run_mode("auto")["result"],"final")
        ordered=list(dict.fromkeys(calls))
        self.assertEqual(ordered,["subscription","free","local"])
        self.assertFalse(any(kind in providers.API_KEYS for kind in calls))

    def test_direct_mode_stays_in_scope(self):
        self.e.call=lambda r,p:providers.check_error({"code":"usage_limit_reached"})
        key=self.call("submit_task",mode="subscription",prompt="task")["id"]
        for _ in range(12):
            self.e.schedule()
            time.sleep(.005)
        self.assertEqual(self.e.read(key)["steps"][0]["state"],"waiting")
        self.assertEqual({r["kind"] for r in self.e.read(key)["routes"]},{"subscription"})

    def test_no_route_injection(self):
        with self.assertRaises(ValueError):
            self.call("submit_task",mode="free",routes=[SUB],prompt="a")
        with self.assertRaises(ValueError):
            self.call("submit_task",mode="web",prompt="a")
        with self.assertRaises(ValueError):
            self.call("submit_task",mode="0",prompt="a")

    def test_no_expired_or_missing_key(self):
        self.apis[0]["expiry"]=time.time()-1
        os.environ.pop("AISHIFT_CLAUDE_KEY")
        self.assertEqual(self.run_mode("api")["result"],"gemini")
        for k in ["openai","claude"]:
            with self.assertRaises(ValueError):
                self.call("submit_task",mode=k,prompt="a")

    def test_api_transports(self):
        responses = [{"choices":[{"message":{"content":"ok"}}]},
                     {"content":[{"type":"text","text":"ok"}]},
                     {"candidates":[{"content":{"parts":[{"text":"ok"}]}}]}]
        with patch.object(providers,"request",side_effect=responses) as req:
            for r in self.apis:
                self.assertEqual(providers.complete(r,"prompt"),"ok")
            for call in req.call_args_list:
                url,body,headers=call.args
                self.assertNotIn("fixture-only",url+str(body))
                self.assertIn("fixture-only",str(headers))

    def test_profile_secret_filter_and_round_trip(self):
        profiles.save(self.home,[dict(self.apis[0],key="never-save"),FREE],None)
        text=(self.home/profiles.PROFILE).read_text()
        self.assertNotIn("never-save",text)
        self.assertNotIn("fixture-only",text)
        self.assertNotIn("fixture-only",str(self.call("routes")))
        with patch("builtins.print"):
            routes,_=profiles.load(self.home,[])
        self.assertEqual(routes,[self.apis[0]])
        self.assertFalse([k for k in providers.cli_env() if k.startswith("AISHIFT_")])
        with self.assertRaises(ValueError):
            profiles.checked([dict(SUB,model="team/sk-test")])

    def test_wizard(self):
        answers=["setup","sub","team/sub","yes","openai","example",
                 "2099-01-01 00:00","yes","local","1","web",str(self.home),""]
        with patch("builtins.input",side_effect=answers),patch("builtins.print"),patch.object(
                providers,"local_models",return_value=[{"model":"offline","port":1234}]):
            routes,folder=profiles.configure(self.home,[])
        self.assertEqual([r["kind"] for r in routes],["subscription","openai","local"])
        self.assertEqual(folder,self.home/"AI_SHIFT_WEB")
        self.assertEqual(profiles.chat_model(routes),"team/sub")
        self.assertEqual(profiles.load(self.home,[]),(routes,folder))

    def test_control_and_same_prompt(self):
        key=self.call("submit_task",mode="local",prompt="a")["id"]
        self.assertEqual(self.call("submit_task",mode="local",prompt="a")["id"],key)
        self.assertNotEqual(self.call("submit_task",mode="free",prompt="a")["id"],key)
        self.call("pause_task",id=key)
        self.server.routes=[FREE]
        with self.assertRaises(ValueError):
            self.call("resume_task",id=key)
        self.server.routes=[LOCAL]
        self.call("resume_task",id=key)
        self.assertEqual(self.call("cancel_task",id=key)["states"],["cancelled"]*3)

    @patch("aishift.safety.approve",return_value=True)
    def test_gemini_web_files(self, approval):
        self.server.bridge=self.home
        web=self.call("web_task",prompt="web")
        self.assertIn(web["packet"],(self.home/web["written"]).read_text(encoding="utf-8"))
        data=json.loads(web["packet"].splitlines()[1])
        data["result"]="imported"
        path=self.home/(web["result_name"]+".json")
        path.write_text("{")
        self.assertEqual(self.call("wait_task",id=web["id"])["steps"][0]["state"],"external")
        path.write_text(json.dumps(data))
        self.assertEqual(self.call("wait_task",id=web["id"])["result"],"imported")
        with self.assertRaises(ValueError):
            self.call("web_import",text=json.dumps(dict(data,result="conflict")))

    @patch("aishift.safety.approve",return_value=True)
    def test_drive_export(self, approval):
        self.server.bridge=self.home
        job=self.call("web_task",prompt="web")
        data=json.loads(job["packet"].splitlines()[1])
        data["result"]="drive"
        with patch.dict(os.environ,AISHIFT_DRIVE_FOLDER_ID="folder",AISHIFT_DRIVE_TOKEN="fixture"),patch.object(
                gemini_web,"drive_read",side_effect=['{"files":[{"id":"doc"}]}',json.dumps(data)]) as getter:
            self.assertEqual(self.call("wait_task",id=job["id"])["result"],"drive")
            self.assertIn("RESULT_"+job["id"],getter.call_args_list[0].args[1]["q"])
            self.assertEqual(getter.call_args.args[0],"/doc/export")

    def test_no_cross_project_import(self):
        key=self.e.create("private","secret",["x"],[],external=True)
        data=json.loads(self.e.packet(key).splitlines()[1])
        data["result"]="fake"
        with self.assertRaises(ValueError):
            self.call("web_import",text=json.dumps(data))
        with self.assertRaises(ValueError):
            self.call("wait_task",id=key)

    def test_no_model_required_for_web(self):
        self.server.routes=[]
        task=self.call("web_task",prompt="manual")
        doc=json.loads(task["packet"].splitlines()[1])
        doc["result"]="answer"
        result=self.call("web_import",text="\x60\x60\x60json\n"+json.dumps(doc)+"\n\x60\x60\x60")
        self.assertEqual(result["id"],task["id"])
        self.assertEqual(self.call("wait_task",id=task["id"])["result"],"answer")

    def test_no_cross_surface_restart(self):
        web=self.call("web_task",prompt="a")["id"]
        other=self.e.create("private","b",["only"],[SUB])
        for scope,expected in (("panel",[web]),("dashboard",[other])):
            app=Engine(self.home,scope=scope)
            try:
                self.assertEqual(list(app.jobs),expected)
            finally:
                app.db.close()

    def test_expired_api_does_not_block_remaining_tiers(self):
        key=self.call("submit_task",mode="auto",prompt="a")["id"]
        job=self.e.read(key)
        with patch("time.time",return_value=time.time()+500):
            self.assertTrue(panel.permitted(job,[SUB,FREE,LOCAL]))
            self.assertFalse(panel.permitted(job,[FREE,LOCAL]))

    def test_panel_has_no_dashboard(self):
        import threading
        with Server(self.e) as srv:
            srv.panel_key="fixture"
            t=threading.Thread(target=srv.serve_forever,args=(.02,),daemon=True)
            t.start()
            try:
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(srv.origin+"/")
                self.assertEqual(e.exception.code,404)
            finally:
                srv.shutdown()

    @unittest.skipIf(os.name=="nt","POSIX fixture executable")
    def test_subscription_panel_process(self):
        exe=self.home/"opencode"
        exe.write_text("#!"+sys.executable+"\n"+(ROOT/"tests"/"fake_cli.py").read_text(encoding="utf-8"))
        exe.chmod(0o700)
        env=dict(os.environ,PATH=str(self.home)+os.pathsep+os.environ["PATH"])
        proc=subprocess.run([sys.executable,str(ROOT/"start.py"),"--home",str(self.home/"panel")],
                            env=env,input=b"setup\nsub\nteam/sub\nyes\n\n",capture_output=True,timeout=20)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertIn(b"panel-ok",proc.stdout)
