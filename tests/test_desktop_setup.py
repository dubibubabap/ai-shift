import json
import tempfile
import unittest
import time
from pathlib import Path

from aishift.desktop_setup import selection, build
from aishift.desktop_chat import Chat, project
from aishift.desktop_routes import Desktop
from aishift import safety
import threading

class SettingsTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)

    def test_local_is_optional(self):
        routes=selection("google-ai-plan/gemini-test",["opencode/example-free"],None)
        self.assertEqual([r["kind"] for r in routes],["subscription","free"])
        self.assertEqual(selection("",[],{"port":8091,"model":"test"}),
                         [dict(kind="local",model="test",port=8091)])

    def test_credits_require_both_explicit_checks_and_future_date(self):
        date=time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time()+3600))
        form=("gemini","flash",date,"fixture","1",True,True)
        r,g=build(form)
        self.assertTrue(g.permits(g.route))
        self.assertNotIn("fixture",json.dumps(r))
        for change in ({5:False},{6:False},{2:"2021-01-01 00:00"},{4:"0"},{3:""}):
            with self.assertRaises(ValueError):
                build(tuple(change.get(i,x) for i,x in enumerate(form)))
        r,g=build(("openai","gpt-test",date,"","",False,False))
        self.assertIsNone(g)
        self.assertEqual(r["model"],"gpt-test")

    def test_git_summary_has_names_not_contents(self):
        import subprocess
        from aishift.desktop_setup import git_summary,git_env
        subprocess.run(["git","init","-q"],cwd=self.home,check=True,env=git_env())
        (self.home/"new.py").write_text("private text",encoding="utf-8")
        out=git_summary(self.home)
        self.assertIn("new.py",out)
        self.assertNotIn("private text",out)

    def test_no_global_auto_and_separate_token(self):
        d=Desktop(self.home)
        self.addCleanup(d.close)
        with Chat(d,threading.Event()) as chat:
            project(self.home,chat)
            env=safety.isolated_env(self.home/"profile")
            cfg=json.loads((Path(env["XDG_CONFIG_HOME"])/"opencode"/"opencode.json").read_text())
            self.assertNotIn("auto",cfg["providers"]["ai-shift"]["models"])
            local=json.loads((self.home/"AI Shift"/"opencode.json").read_text())
            self.assertEqual(local["model"],"ai-shift/auto")
            self.assertNotIn(chat.token,str(local))
