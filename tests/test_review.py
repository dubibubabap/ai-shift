"""Regression tests for the review patch. No external accounts or model calls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from aishift import mcp, panel, providers
from aishift.engine import Engine

ROOT = Path(__file__).resolve().parents[1]


class ReviewTests(unittest.TestCase):
    def setUp(self):
        providers.cli_major.cache_clear()
        self.addCleanup(providers.cli_major.cache_clear)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "home"

    def test_version_prefix_and_v1(self):
        for value, expected in [(b"opencode v2.6.4\n", 2), (b"2.0.0", 2), (b"1.9.3", 1)]:
            with patch("subprocess.check_output", return_value=value):
                self.assertEqual(providers.cli_major(value.decode()), expected)
        with patch("subprocess.check_output", return_value=b"opencode v12.6.4"):
            with self.assertRaises(providers.Failure):
                providers.cli_major("unknown")

    @unittest.skipUnless(os.name == "nt", "Windows desktop layout")
    def test_windows_executable(self):
        exe = self.root / "Programs/ai.opencode.desktop/opencode-cli.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root)), patch(
                "shutil.which", return_value=str(self.root/"opencode.cmd")):
            self.assertEqual(Path(providers.cli_path()), exe)

    def test_worker_v2(self):
        def run(args, **kwargs):
            self.assertIn("--title", args)
            self.assertIn("--standalone", args)
            cfg = json.loads((Path(kwargs["cwd"])/"opencode.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["permissions"], [{"action":"*", "resource":"*", "effect":"deny"}])
            self.assertEqual(cfg["small_model"], "team/test")
            self.assertEqual(cfg["share"], "disabled")
            self.assertFalse(cfg["warming"])
            return subprocess.CompletedProcess(args, 0, b'{"type":"text","part":{"text":"ready"}}')
        with patch.object(providers, "cli_path", return_value="fixture"), patch.object(
                providers, "cli_major", return_value=2), patch.object(providers,"worker_run", side_effect=run):
            self.assertEqual(providers.opencode("team/test", "test"), "ready")

    def test_v2_errors(self):
        quota = {"type":"provider.quota","status":429,"retryAfterMs":90000,
                 "response":{"body":json.dumps({"error":{"code":"monthly_quota_exceeded"}})}}
        for msg, reason, delay in [(quota,"exhausted",90),
                                   (dict(quota,status=403),"denied",0),
                                   (dict(quota,status=401),"auth",0),
                                   ({"type":"provider.rate-limit","status":429,"retryAfterMs":5000},"cooldown",5),
                                   ({"status":429},"cooldown",60)]:
            with self.subTest(msg=msg), self.assertRaises(providers.Failure) as e:
                providers.check_error(msg)
            self.assertEqual((e.exception.reason,e.exception.delay), (reason,delay))

    def test_home_and_mcp_scope(self):
        a, b = self.root/"첫 번째", self.root/"두 번째"
        a.mkdir()
        b.mkdir()
        one, two = (panel.workspace_home(self.home, p) for p in (a,b))
        self.assertNotEqual(one, two)
        self.assertEqual(one, panel.workspace_home(self.home, a/".."/a.name))
        self.assertEqual(panel.workspace_home(self.home,None), self.home)
        for folder in [one,two]:
            engine = Engine(folder,scope="panel")
            try:
                if folder == one:
                    engine.create("OpenCode","example",["role"],[],external=True,panel_mode="web")
            finally:
                engine.db.close()
        self.assertEqual(len(mcp.lookup(one,"OpenCode","list_tasks",{})), 1)
        self.assertEqual(mcp.lookup(two,"OpenCode","list_tasks",{}), [])

    def test_no_parallel_same_provider(self):
        release = threading.Event()
        def ask(*args):
            release.wait(3)
            return "test"
        engine = Engine(self.home,call=ask)
        api = dict(kind="openai",model="fixture",expiry=time.time()+60,confirmed=True)
        key = engine.create("sample","test",["a","b"],[api],merge=False)
        try:
            engine.schedule()
            self.assertEqual(len(engine.active),1)
            release.set()
            for _ in range(100):
                engine.schedule()
                if not engine.active:
                    break
                time.sleep(.01)
            self.assertEqual([s["state"] for s in engine.read(key)["steps"]],["done","done"])
        finally:
            release.set()
            engine.db.close()

    def test_panel_process_portable(self):
        # Use a Python fixture process instead of requiring a POSIX shebang.
        real_popen = subprocess.Popen
        def fixture(cmd, *args, **kwargs):
            if cmd[0] == "fixture-cli":
                cmd = [sys.executable, "-X", "utf8", str(ROOT/"tests/fake_cli.py"), *cmd[1:]]
            return real_popen(cmd, *args, **kwargs)
        for index, route in enumerate([dict(kind="subscription",model="team/sub",confirmed=True),
                                       dict(kind="free",model="opencode/a-free",confirmed=True)]):
            routes = [route]
            if index:
                routes.append(dict(route,model="opencode/b-free"))
            home = self.home / str(index)
            with patch.object(providers,"cli_path",return_value="fixture-cli"), patch(
                    "subprocess.Popen",side_effect=fixture), patch.object(
                    panel.profiles,"configure",return_value=(routes,None)):
                self.assertEqual(panel.launch_panel(home), 0)
                self.assertFalse((home/"panel-session.json").exists())
