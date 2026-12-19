"""Offline tests for desktop-only promotional credit priority and hard exclusions."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from aishift import providers
from aishift.desktop_routes import Desktop, Grant
from aishift.desktop_setup import build


SUB=dict(kind="subscription",model="google-ai-plan/gemini-test",confirmed=True)
FREE=dict(kind="free",model="opencode/demo-free",confirmed=True)
LOCAL=dict(kind="local",model="local-test",port=8091)


def api(name,seconds=600,promo=None):
    now=int(time.time())
    item=dict(kind=name,model="example-"+name,confirmed=True,expiry=now+seconds)
    if promo is not None:
        item["promo_until"]=now+promo
    return item


class PromotionTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.calls=[]
        self.reply={}
        self.d=Desktop(self.home,transport=self.send)
        self.addCleanup(self.d.close)

    def send(self,route,text,**kw):
        kind=route["kind"]
        self.calls.append(kind)
        reason=self.reply.get(kind,"exhausted")
        if kind=="local" or reason=="ok":return "done"
        raise providers.Failure(reason,60)

    def setup_routes(self,*items):
        self.d.apply([SUB,FREE,LOCAL,*items],
            [Grant(a,"fixture-key",3,True) for a in items if not a.get("hold")],consent=True)

    def run_job(self,mode="auto"):
        task=self.d.submit(mode,"test")
        for _ in range(200):
            self.d.engine.schedule()
            s=self.d.engine.read(task)["steps"][0]
            if s["state"] not in ("queued","running"):return s
            time.sleep(.01)
        self.fail("job stalled")

    def test_earliest_promotion_precedes_plan_and_ordinary_free_api(self):
        self.setup_routes(api("gemini",90),api("openai",150,800),api("claude",200,400))
        self.assertEqual(self.run_job()["state"],"done")
        self.assertEqual(self.calls,["claude","openai","subscription","free","gemini","local"])
        self.assertNotIn("fixture-key",self.d.file.read_text())

    def test_promo_is_first_only_with_a_grant_and_no_hold(self):
        promo=api("claude",100,300)
        self.d.apply([SUB,promo],[],consent=True)
        self.reply["subscription"]="ok"
        self.run_job()
        self.assertEqual(self.calls,["subscription"])
        self.setup_routes(dict(promo,hold="limit"))
        self.assertIn("월 지출 한도",self.d.info("budget"))
        self.assertIn("조회 전용",self.d.info("budget"))
        with self.assertRaises(ValueError):
            self.d.submit("claude","no")
        with self.assertRaises(ValueError):
            Grant(dict(promo,hold="limit"),"fixture",1,True)
        with self.assertRaises(ValueError):
            self.d.apply([dict(promo,hold="limit")],[Grant(promo,"fixture",1,True)],consent=True)
        self.run_job()
        self.assertEqual(self.calls,["subscription","subscription"])

    def test_exhausted_promotion_stays_off_after_retry_time(self):
        self.setup_routes(api("claude",500,600))
        self.reply["subscription"]="ok"
        self.assertEqual(self.run_job()["state"],"done")
        self.assertEqual(self.calls,["claude","subscription"])
        with patch("time.time",return_value=time.time()+90):
            self.run_job()
        self.assertEqual(self.calls,["claude","subscription","subscription"])
        self.assertIn("소진",self.d.info("budget"))

    def test_manual_modes_do_not_leak_to_priority_route(self):
        self.setup_routes(api("claude",180,400))
        self.reply.update(subscription="ok",free="ok",claude="ok")
        for mode in ("safe","subscription","free","api"):
            self.run_job(mode)
        self.assertEqual(self.calls,["local","subscription","free","claude"])

    def test_ended_or_unverified_credit_never_enters_default_pool(self):
        promo=api("claude",70,70)
        self.setup_routes(promo)
        self.reply["subscription"]="ok"
        with patch("time.time",return_value=promo["promo_until"]+1):
            self.run_job()
        self.assertEqual(self.calls,["subscription"])
        for bad in (-1,True,"0",promo["expiry"]-1):
            with self.assertRaises(ValueError):
                Grant(dict(promo,promo_until=bad),"fixture",1,True)

    def test_restart_keeps_priority_metadata_but_no_authority(self):
        self.setup_routes(api("claude",300,700))
        self.d.close()
        self.d=Desktop(self.home,transport=self.send)
        self.addCleanup(self.d.close)
        self.assertIn("promo_until",json.loads(self.d.file.read_text())["routes"][-1])
        self.assertIn("조회 전용",self.d.info("budget"))
        with self.assertRaises(ValueError):self.d.submit("api","test")
        self.assertEqual(self.calls,[])

    def test_form_requires_verified_credit_and_blocks_unsafe_accounts(self):
        date=time.strftime("%Y-%m-%d %H:%M",time.localtime(time.time()+3600))
        args=("claude","example",date,"fixture","1",True,True)
        r,g=build(args,promotion=date)
        self.assertEqual(r["promo_until"],r["expiry"])
        self.assertTrue(g.permits(g.route))
        self.assertNotIn("promo_until",build(args)[0])
        for hold in ("limit","paid","unknown","typo"):
            with self.assertRaises(ValueError):build(args,promotion=date,hold=hold)
        for value in ("yesterday","2000-01-01 00:00"):
            with self.assertRaises(ValueError):build(args,promotion=value)
        r,g=build(("claude","example","","","",False,False),promotion=date,hold="limit")
        self.assertIsNone(g)
        self.assertEqual(r["hold"],"limit")

    def test_grant_bound_to_type_and_exact_promotion(self):
        r=api("claude",200,250)
        g=Grant(r,"fixture",2,True)
        old=dict(r)
        del old["promo_until"]
        for changed in (old,dict(r,promo_until=r["promo_until"]+60)):
            with self.assertRaises(ValueError):self.d.apply([changed],[g],consent=True)

    def test_direct_transport_refuses_hold_and_expired_promotion(self):
        with patch.object(providers,"request") as req:
            for r in (dict(api("claude"),hold="limit"),api("claude",300,-60)):
                with self.assertRaises(providers.Failure):
                    providers.complete(r,"test",api_key="fixture")
            req.assert_not_called()

    def test_spend_limit_errors_do_not_retry_a_promotion(self):
        cases=[
            (429,{"type":"rate_limit_error","details":{"error_code":"enforced_spend_limit_reached"}},"exhausted"),
            (400,{"type":"invalid_request_error","message":"You have reached your specified API usage limits."},"exhausted"),
            (400,{"type":"invalid_request_error","message":"You have reached your specified workspace API usage limits."},"exhausted"),
            (429,{"type":"rate_limit_error","details":None},"cooldown"),
            (403,{"type":"rate_limit_error","details":{"error_code":"enforced_spend_limit_reached"}},"denied")]
        for status,obj,reason in cases:
            with self.assertRaises(providers.Failure) as err:providers.check_error(obj,status)
            self.assertEqual(err.exception.reason,reason)

    def test_rejected_promotion_is_not_delegated(self):
        self.setup_routes(api("claude",100,300))
        self.reply["claude"]="denied"
        self.assertEqual(self.run_job()["state"],"review")
        self.assertEqual(self.calls,["claude"])
