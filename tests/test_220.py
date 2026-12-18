"""Network-independent 2.2 release gates."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aishift import commands, history, mcp, panel, policy, profiles, providers, safety
from aishift.engine import Engine, validate

SUB = {"kind":"subscription","model":"team/model","confirmed":True}
LOCAL = {"kind":"local","model":"worker","port":1234}
FREE = {"kind":"free","model":"opencode/test-free","confirmed":True}


class Release(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.env = patch.dict(os.environ,AISHIFT_OPENAI_KEY="fixture")
        self.env.start()
        self.addCleanup(self.env.stop)
        self.api = dict(kind="openai",model="api-test",confirmed=True,expiry=time.time()+200)
        self.calls = []
        self.engine = Engine(self.home,self.reply,scope="panel")
        self.addCleanup(lambda:self.engine.db.close())
        self.server = SimpleNamespace(engine=self.engine,local_only=False,major=2,
                                      routes=[SUB,FREE,self.api,LOCAL],bridge=None)

    def reply(self,r,p):
        self.calls.append(r["kind"])
        return "ok"

    def run_until(self,key,state):
        for _ in range(150):
            self.engine.schedule()
            if self.engine.read(key)["steps"][0]["state"]==state:
                return
            time.sleep(.01)
        self.fail(self.engine.read(key)["steps"])

    def test_safe_environment(self):
        with patch.dict(os.environ,OPENCODE_CONFIG_CONTENT="fixture",GITHUB_TOKEN="fixture",
                        AISHIFT_DRIVE_TOKEN="fixture",ANTHROPIC_API_KEY="fixture"):
            env=safety.isolated_env(self.home)
            self.assertNotIn("fixture",env.values())
            self.assertTrue(Path(env["XDG_DATA_HOME"]).is_relative_to(self.home))
            self.assertEqual(env["OPENCODE_DISABLE_MODELS_FETCH"],"1")

    def test_safe_configuration(self):
        panel.write_config(self.home,self.home,2,[],local=LOCAL)
        cfg=json.loads((self.home/"opencode.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["enabled_providers"],["shift-local"])
        self.assertEqual(cfg["model"],cfg["small_model"])
        self.assertFalse(cfg["warming"])
        self.assertEqual(set(cfg["mcp"]["servers"]),{"aishift"})
        self.assertEqual({p.stem for p in (self.home/".opencode/commands").glob("*.md")},commands.SAFE_COMMANDS)
        tools=mcp.answer(self.home,"OpenCode",{"id":1,"method":"tools/list"},True,True)["result"]["tools"]
        self.assertFalse(any(x["name"].startswith("web_") for x in tools))

    def test_missing_local_never_falls_back(self):
        with patch.object(providers,"local_models",return_value=[]), patch.object(providers,"free_models") as catalog:
            with self.assertRaises(SystemExit):
                safety.local_route(1234,"missing")
            catalog.assert_not_called()

    def test_safe_enforcement(self):
        self.server.local_only=True
        self.server.routes=[LOCAL]
        for mode in ["api","subscription","free","1","web","openai"]:
            with self.assertRaises(ValueError):
                panel.submit(self.server,mode,"test")
        with self.assertRaises(ValueError):
            panel.dispatch(self.server,"web_task",{"prompt":"test"})
        key=panel.submit(self.server,"safe","ok")["id"]
        self.run_until(key,"done")
        self.assertEqual(self.calls,["local"])

    def test_safe_command_not_available_in_standard_mode(self):
        with self.assertRaises(ValueError):
            panel.submit(self.server,"safe","example")

    def test_fast_single_request(self):
        key=panel.submit(self.server,"fast","short")["id"]
        self.run_until(key,"done")
        self.assertEqual(len(self.engine.read(key)["steps"]),1)
        self.assertEqual(self.calls,["subscription"])

    def test_unverified_api_not_automatic(self):
        for mode in ("auto","fast"):
            self.assertNotIn(self.api,panel.choose_routes(self.server.routes,mode))
            with self.assertRaises(ValueError):
                panel.choose_routes([self.api],mode)
        legacy=self.engine.create("OpenCode","x",["x"],[self.api,LOCAL],panel_mode="auto")
        self.assertFalse(panel.permitted(self.engine.read(legacy),self.server.routes))
        self.run_until(legacy,"done")
        self.assertEqual(self.calls,["local"])

    def test_approval_refusal_does_not_call_or_switch(self):
        policy.install_gate(self.engine)
        key=panel.submit(self.server,"api","test")["id"]
        with patch.object(safety,"approve",return_value=False) as dialog:
            self.run_until(key,"review")
            dialog.assert_called_once()
        self.assertEqual(self.calls,[])

    def test_credential_change_and_expiry(self):
        policy.install_gate(self.engine)
        with patch.object(safety,"approve",return_value=True) as dialog:
            self.assertFalse(self.engine.approve_api(dict(self.api,expiry=1),"x"))
            with patch.dict(os.environ,AISHIFT_OPENAI_KEY="changed"):
                self.assertFalse(self.engine.approve_api(self.api,"x"))
            dialog.assert_not_called()
            self.assertTrue(self.engine.approve_api(self.api,"x"))
            dialog.assert_called_once()

    def test_web_consent(self):
        self.server.bridge=self.home
        with patch.object(safety,"approve",return_value=False):
            with self.assertRaises(ValueError):
                panel.dispatch(self.server,"web_task",{"prompt":"test"})
        self.assertEqual(self.engine.jobs,{})
        self.assertFalse(list(self.home.glob("TASK_*")))

    def test_reports_without_secrets(self):
        with patch.object(providers,"local_models",return_value=[LOCAL]):
            for name in ("doctor","privacy","budget","routes"):
                report=panel.dispatch(self.server,name,{})
                self.assertNotIn("fixture",json.dumps(report))
                self.assertTrue(report)
        self.assertEqual(self.calls,[])

    def test_group_persistence(self):
        models=[dict(SUB,model="team/a",group="pool1"),dict(SUB,model="team/b",group="pool1")]
        profiles.save(self.home,models,None)
        checked=validate(profiles.load(self.home,[])[0])
        self.assertEqual(checked[0]["group"],checked[1]["group"])
        a,b=validate([dict(SUB,model="google-ai-plan/one"),dict(SUB,model="google-ai-plan/two")])
        self.assertEqual(a["group"],b["group"])

    def test_group_is_not_probed_twice(self):
        models=[dict(SUB,model="team/a",group="pool"),dict(SUB,model="team/b",group="pool")]
        def call(r,p):
            self.calls.append(r["model"])
            if r["kind"]=="subscription":
                raise providers.Failure("exhausted",60)
            return "ok"
        self.engine.call=call
        key=self.engine.create("OpenCode","x",["one","two"],models+[LOCAL],panel_mode="auto")
        for _ in range(100):
            self.engine.schedule()
            if self.engine.read(key)["steps"][-1]["state"]=="done":
                break
            time.sleep(.01)
        self.assertEqual(self.calls,["team/a","worker","worker","worker"])

    def test_retry_ownership(self):
        event={"type":"retry","error":{"type":"provider.rate-limit","status":429,"retryAfterMs":5000}}
        cmd=[sys.executable,"-c","import time;print("+repr(json.dumps(event))+",flush=True);time.sleep(15)"]
        before=time.monotonic()
        with self.assertRaises(providers.Failure) as failure:
            providers.worker_run(cmd,cwd=self.home,env=providers.cli_env())
        self.assertEqual(failure.exception.reason,"cooldown")
        self.assertGreaterEqual(failure.exception.delay,5)
        self.assertLess(time.monotonic()-before,10)

    def test_wait_restart_one_resume(self):
        key=panel.submit(self.server,"subscription","test")["id"]
        job=self.engine.jobs[key]
        for step in job["steps"][1:]:
            step["state"]="done"
        self.engine.call=lambda *_: (_ for _ in ()).throw(providers.Failure("exhausted",20))
        self.run_until(key,"waiting")
        due=self.engine.read(key)["steps"][0]["wake"]
        self.engine.db.close()
        self.engine=Engine(self.home,self.reply,scope="panel")
        self.engine.schedule()
        self.assertEqual(self.calls,[])
        with patch("time.time",return_value=due+1):
            self.run_until(key,"done")
            self.engine.schedule()
        self.assertEqual(self.calls,["subscription"])

    def test_history_retention(self):
        key=panel.submit(self.server,"fast","short")["id"]
        self.run_until(key,"done")
        job=self.engine.jobs[key]
        job["updated"]=time.time()-86401
        other=panel.submit(self.server,"fast","pending")["id"]
        self.engine.jobs[other]["updated"]=job["updated"]
        self.assertEqual(history.prune(self.engine.db,self.engine.jobs,1),[key])
        output=self.home/"export.json"
        history.export(job,output)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["id"],key)
        with self.assertRaises(FileExistsError):
            history.export(job,output)
