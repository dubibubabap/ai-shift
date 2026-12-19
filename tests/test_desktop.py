import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from aishift import providers
from aishift.desktop_routes import Desktop, Grant, candidates

SUB = dict(kind="subscription",model="google-ai-plan/gemini-test",confirmed=True)
FREE = dict(kind="free",model="opencode/alpha-free",confirmed=True)
LOCAL = dict(kind="local",model="Qwen",port=8091)


def credit(kind="gemini", seconds=300):
    return dict(kind=kind,model="sample-v1",expiry=int(time.time())+seconds,confirmed=True)


class DesktopTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        self.calls=[]
        self.d=Desktop(self.home, transport=self.send)
        self.addCleanup(self.d.close)

    def send(self,route,text,**kw):
        self.calls.append((route["kind"],text,kw.get("api_key")))
        if route["kind"]!="local":
            raise providers.Failure("exhausted",60)
        return "finished"

    def run_task(self,mode="auto",prompt="example"):
        key=self.d.submit(mode,prompt)
        for i in range(180):
            self.d.engine.schedule()
            job=self.d.engine.read(key)
            if job["steps"][0]["state"] not in ("queued","running"):
                return job
            time.sleep(.01)
        self.fail("no transition")

    def test_order_and_expiry_and_no_secrets(self):
        early,late=credit("openai"),credit("gemini",450)
        self.d.apply([LOCAL,late,FREE,SUB,early],
            [Grant(early,"fixture-one",1,True),Grant(late,"fixture-two",1,True)],consent=True)
        job=self.run_task()
        self.assertEqual(job["steps"][0]["result"],"finished")
        self.assertEqual([(k,key) for k,t,key in self.calls],[
            ("subscription",None),("free",None),("openai","fixture-one"),
            ("gemini","fixture-two"),("local",None)])
        self.assertFalse(any(b"fixture-" in f.read_bytes() for f in self.home.rglob("*") if f.is_file()))
        self.assertNotIn("fixture-",self.d.info("budget"))

    def test_no_ambient_key_or_chat_consent(self):
        with patch.dict("os.environ",AISHIFT_GEMINI_KEY="fixture"):
            self.d.apply([LOCAL,credit()],[],consent=True)
            self.assertEqual(self.run_task()["steps"][0]["result"],"finished")
            with self.assertRaises(ValueError):
                self.d.submit("api","use env")
            self.assertEqual([x[0] for x in self.calls],["local"])
        with self.assertRaises(ValueError):
            self.d.apply([SUB],[],consent=False)
        with self.assertRaises(ValueError):
            Grant(credit(),"fixture",2,False)

    def test_cap_and_restart_require_new_grant(self):
        api=credit()
        self.d.apply([api,LOCAL],[Grant(api,"fixture",1,True)],consent=True)
        self.run_task()
        self.d.engine.limits.clear()
        self.run_task()
        self.assertEqual([x[0] for x in self.calls],["gemini","local","local"])
        self.d.close()
        other=Desktop(self.home,transport=self.send)
        self.addCleanup(other.close)
        with self.assertRaises(ValueError):
            other.submit("api","test")
        self.assertIn("Qwen",other.info("models"))

    def test_expiry_rechecked_before_dispatch(self):
        api=credit()
        self.d.apply([api,LOCAL],[Grant(api,"fixture",3,True)],consent=True)
        key=self.d.submit("auto","queued")
        with patch("time.time",return_value=api["expiry"]+1):
            self.d.engine.schedule()
            for _ in range(100):
                if not self.d.engine.active:break
                time.sleep(.01)
        self.assertEqual(self.d.engine.read(key)["steps"][0]["model"],"Qwen")
        self.assertEqual(self.calls[0][0],"local")

    def test_revocation_pauses_existing_work(self):
        self.d.apply([SUB,LOCAL],[],consent=True)
        key=self.d.submit("auto","never send")
        self.d.apply([LOCAL],[],consent=False)
        self.d.engine.schedule()
        self.assertEqual(self.d.engine.read(key)["steps"][0]["state"],"paused")
        with self.assertRaises(ValueError):
            self.d.control(key,"resume")
        self.assertFalse(self.calls)

    def test_omni_runs_under_policy_with_api_kept_direct(self):
        from types import SimpleNamespace
        gateway=[]
        def via(r,t):
            gateway.append(r["kind"])
            return self.send(r,t)
        self.d.router=SimpleNamespace(call=via)
        api=credit()
        self.d.apply([SUB,FREE,api,LOCAL],[Grant(api,"fixture",3,True)],consent=True)
        job=self.run_task()
        self.assertEqual(job["steps"][0]["result"],"finished")
        self.assertEqual(gateway,["subscription","free","local"])
        self.assertEqual([x[0] for x in self.calls],["subscription","free","gemini","local"])

    def test_manual_never_crosses_tiers(self):
        self.d.apply([SUB,FREE,LOCAL],[],consent=True)
        self.assertEqual(self.run_task("free")["steps"][0]["state"],"waiting")
        self.assertEqual([x[0] for x in self.calls],["free"])
        self.assertEqual(self.run_task("safe")["steps"][0]["model"],"Qwen")

    def test_real_opencode_account_failures_fall_back_once(self):
        def simulate(r,text,**kwargs):
            self.calls.append(r["kind"])
            if r["kind"]=="subscription":
                providers.check_error({"type":"provider.auth","message":"Sign-in expired"})
            if r["kind"]=="free":
                providers.check_error({"type":"provider.free-limit","status":429,"retryAfterMs":4100000})
            return "local response"
        self.d.transport=simulate
        self.d.apply([SUB,dict(SUB,model="google-ai-plan/gemini-b"),FREE,
                     dict(FREE,model="opencode/beta-free"),LOCAL],[],consent=True)
        job=self.run_task()
        self.assertEqual(job["steps"][0]["result"],"local response")
        self.assertEqual(self.calls,["subscription","free","local"])
        self.assertIn("로그인",self.d.info("models"))
        self.run_task()
        self.assertEqual(self.calls[-2:],["local","local"])
        self.assertGreater(self.d.engine.limits["free:*"]["until"],time.time()+4000)
        self.d.recheck()
        self.run_task()
        self.assertEqual(self.calls[-2:],["subscription","local"])

    def test_unknown_429_is_not_proof_of_quota_exhaustion(self):
        def simulate(r,text,**kwargs):
            self.calls.append(r["kind"])
            providers.check_error({"status":429})
        self.d.transport=simulate
        self.d.apply([SUB,FREE,LOCAL],[],consent=True)
        job=self.run_task()
        self.assertEqual(job["steps"][0]["state"],"waiting")
        self.assertEqual(self.calls,["subscription"])

    def test_catalog_skips_billed_and_unknown_providers(self):
        groups=candidates(["opencode/alpha-free","opencode/paid","unknown/test",
                           "google-ai-plan/gemini-test","basalt/anything"])
        self.assertEqual(groups,{"subscription":["google-ai-plan/gemini-test"],"free":["opencode/alpha-free"]})

    def test_can_register_all_four_categories_over_twelve_routes(self):
        many=[dict(FREE,model=f"opencode/test-{n}-free") for n in range(10)]
        apis=[credit(k) for k in ("gemini","openai","claude")]
        self.d.apply([SUB,*many,*apis,LOCAL],[Grant(a,"fixture",1,True) for a in apis],consent=True)
        job=self.run_task()
        self.assertEqual(len(job["routes"]),15)
        self.assertEqual(job["steps"][0]["result"],"finished")

    def test_token_limit_is_shared_and_old_calls_do_not_restart(self):
        api=credit()
        def ok(r,p,**kw):
            self.calls.append(r["kind"])
            return "success"
        self.d.transport=ok
        self.d.apply([api,LOCAL],[Grant(api,"fixture",1,True)],consent=True)
        keys=[self.d.submit("auto",str(i)) for i in range(3)]
        for _ in range(100):
            self.d.engine.schedule()
            if all(self.d.engine.read(k)["steps"][0]["state"]=="done" for k in keys):break
            time.sleep(.01)
        self.assertEqual(sorted(self.calls),["gemini","local","local"])

    def test_unverified_catalog_cannot_silently_use_a_key(self):
        with self.assertRaises(ValueError):
            self.d.apply([dict(SUB,model="openai/sk-secret")],[],consent=True)
        with self.assertRaises(ValueError):
            self.d.apply([dict(credit(),model="sk-proj-fixture")],[],consent=True)

    def test_revoked_grant_does_not_last_until_restart(self):
        api=credit()
        self.d.apply([api,LOCAL],[Grant(api,"fixture",2,True)],consent=True)
        self.d.apply([api,LOCAL],[],consent=True)
        self.run_task()
        self.assertEqual([x[0] for x in self.calls],["local"])

    def test_notes_explicit_approval_revoked_before_dispatch(self):
        self.d.apply([SUB,LOCAL],[],consent=True)
        self.d.memory("green code review pending","save")
        self.d.allow_notes=True
        key=self.d.memory("green continue","next")
        self.d.apply([SUB,LOCAL],[],consent=True,share_notes=False)
        self.d.engine.schedule()
        self.assertEqual(self.d.engine.read(key)["steps"][0]["state"],"paused")
        self.assertFalse(self.calls)

    def test_known_reset_prioritizes_only_a_ready_route_in_same_tier(self):
        a=dict(SUB,model="github-copilot/example")
        self.d.apply([SUB,a,LOCAL],[],consent=True)
        self.d.priorities={"github-copilot":time.time()+1000}
        j=self.d.engine.read(self.d.submit("auto","test"))
        self.assertEqual(self.d.engine.choose(j,j["steps"][0],time.time())["model"],"github-copilot/example")
        self.d.priorities={"github-copilot":1}
        self.assertEqual(self.d.engine.choose(j,j["steps"][0],time.time())["model"],SUB["model"])

    def test_no_credit_grant_on_mismatch_or_invalid_model(self):
        with self.assertRaises(ValueError):
            self.d.apply([credit("openai")],[Grant(credit(),"fixture",1,True)],consent=True)
        with self.assertRaises(ValueError):
            self.d.apply([dict(credit(),model="../other")],[],consent=True)
        with self.assertRaises(ValueError):
            self.d.apply([dict(SUB,model="opencode/paid")],[],consent=True)
