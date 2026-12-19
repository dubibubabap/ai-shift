import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from aishift import providers
from aishift.omni import Broker, environment, eligible, version_ok


class OmniTests(unittest.TestCase):
    def test_no_api_credentials_in_child(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict("os.environ",ANTHROPIC_API_KEY="fixture",AISHIFT_OPENAI_KEY="fixture"):
            e=environment(Path(folder),45670)
            self.assertNotIn("fixture",e.values())
            self.assertEqual(e["HOSTNAME"],"127.0.0.1")
            self.assertEqual(e["REQUIRE_API_KEY"],"true")
            self.assertNotEqual(e["INITIAL_PASSWORD"],"CHANGEME")
            self.assertNotEqual(e["INITIAL_PASSWORD"],environment(Path(folder),45670)["INITIAL_PASSWORD"])

    def test_cli_ticket_bound_once_and_no_untrusted_prompt(self):
        seen=[]
        def worker(r,p):
            seen.append((r["kind"],p))
            return "ok"
        with Broker(worker) as b:
            ticket=b.issue({"kind":"subscription","model":"a/b"},"original")
            with self.assertRaises(providers.Failure):
                providers.request(b.url+"/chat/completions",{"model":ticket,"messages":[]},
                                  {"Authorization":"Bearer invalid"})
            self.assertEqual(seen,[])
            response=providers.request(b.url+"/chat/completions",{"model":ticket,"messages":[{"role":"user","content":"changed"}]},
                                       {"Authorization":"Bearer "+b.token})
            self.assertEqual(response["choices"][0]["message"]["content"],"ok")
            self.assertEqual(b.finish(ticket),"ok")
            with self.assertRaises(providers.Failure):
                providers.request(b.url+"/chat/completions",{"model":ticket},
                                  {"Authorization":"Bearer "+b.token})
            self.assertEqual(seen,[("subscription","original")])

    def test_authenticated_models_probe_has_no_side_effects(self):
        with Broker(None) as b:
            with self.assertRaises(providers.Failure):
                providers.request(b.url+"/models")
            catalog=providers.request(b.url+"/models",headers={"Authorization":"Bearer "+b.token})
            self.assertEqual(catalog["data"][0]["id"],"work")
            self.assertFalse(b.pending)

    def test_preserve_failure_for_planner(self):
        def unavailable(route,prompt):
            raise providers.Failure("exhausted",777)
        with Broker(unavailable) as b:
            t=b.issue({"kind":"free","model":"opencode/example-free"},"example")
            providers.request(b.url+"/chat/completions",{"model":t},{"Authorization":"Bearer "+b.token})
            with self.assertRaises(providers.Failure) as caught:b.finish(t)
            self.assertEqual((caught.exception.reason,caught.exception.delay),("exhausted",777))

    def test_direct_never_uses_router(self):
        for kind in ("gemini","openai","claude"):
            self.assertFalse(eligible({"kind":kind}))
        self.assertTrue(eligible({"kind":"subscription"}))
        self.assertTrue(eligible({"kind":"local"}))
        self.assertTrue(version_ok("v26.14.0"))
        self.assertFalse(version_ok("v20.1.0"))
        self.assertFalse(version_ok("v23.5.0"))
