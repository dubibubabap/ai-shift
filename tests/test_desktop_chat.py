import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from aishift.desktop_routes import Desktop
from aishift.desktop_chat import Chat, project

class ChatTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.seen=[]
        def send(route,text):
            self.seen.append(text)
            return "synthetic response"
        self.d=Desktop(self.home,transport=send)
        self.addCleanup(self.d.close)
        self.d.apply([dict(kind="local",port=8091,model="test")],[],consent=False)
        self.event=threading.Event()
        self.chat=Chat(self.d,self.event)
        self.addCleanup(self.chat.server_close)
        t=threading.Thread(target=self.chat.serve_forever,args=(.02,),daemon=True)
        t.start()
        self.addCleanup(self.chat.shutdown)

    def post(self,text,model="auto",stream=False,**headers):
        doc=dict(model=model,stream=stream,messages=[
            {"role":"system","content":"private instructions"},
            {"role":"user","content":"prior prompt"},
            {"role":"assistant","content":"prior answer"},
            {"role":"user","content":text}])
        h={"Authorization":"Bearer "+self.chat.token,"Content-Type":"application/json",**headers}
        req=urllib.request.Request(self.chat.base+"/chat/completions",json.dumps(doc).encode(),h)
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=4) as res:
            data=res.read().decode()
        if stream:
            self.assertIn("data: [DONE]",data)
            return "".join(json.loads(l[6:])["choices"][0]["delta"].get("content","")
                           for l in data.splitlines() if l.startswith("data: {"))
        return json.loads(data)["choices"][0]["message"]["content"]

    def test_plain_chat_and_slash_only_send_current_text(self):
        for prompt in ["new text","/shift-safe new text"]:
            self.assertIn("synthetic response",self.post(prompt,stream=True))
        self.assertEqual(len(self.seen),2)
        for text in self.seen:
            self.assertIn("new text",text)
            for private in ("prior","private","/shift"):
                self.assertNotIn(private,text)

    def test_browser_and_missing_token_rejected(self):
        for headers in [dict(Origin="https://untrusted.invalid"),dict(Authorization="Bearer wrong"),
                        dict(Host="untrusted.invalid")]:
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.post("x",**headers)
            self.assertEqual(e.exception.code,403)
        self.assertEqual(self.seen,[])

    def test_settings_titles_and_typos_never_dispatch(self):
        self.post("/shift-settings")
        self.assertTrue(self.event.is_set())
        self.post("title generation",model="title")
        self.post("/shift-wrong confidential")
        self.post("/shift-free prompt")
        self.post([{"type":"image_url","image_url":{"url":"data:xx"}}])
        self.post("/shift-result bad-id")
        self.assertEqual(self.seen,[])

    def test_command_cannot_be_reinterpreted_as_safe_plain_chat(self):
        self.post("/shift-settings")
        self.post("/shift-privacy")
        self.post("/shift-api this must stay here")
        self.post("/shift-models")
        self.assertFalse(self.seen)

    def test_memory_never_replayed_implicitly_or_across_project_names(self):
        self.post("/shift-save alpha src/demo.py 수정 완료. 다음 단계 테스트")
        self.assertIn("demo.py",self.post("/shift-memory alpha"))
        self.assertNotIn("demo.py",self.post("/shift-memory beta"))
        self.post("normal")
        self.assertNotIn("demo.py",self.seen[-1])
        self.post("/shift-next alpha 검토해 줘")
        self.assertIn("demo.py",self.seen[-1])
        self.assertIn("검토해 줘",self.seen[-1])
        self.assertIn("demo.py",self.post("/shift-memory alpha"))
        self.post("/shift-save alpha 새 메모")
        self.assertNotIn("demo.py",self.post("/shift-memory alpha"))

    def test_no_implicit_export_of_private_memory(self):
        self.post("/shift-save alpha private1")
        self.d.apply([dict(kind="free",model="opencode/a-free",confirmed=True)],[],consent=True)
        self.post("/shift-next alpha go")
        self.assertFalse(self.seen)

    def test_web_packet_does_not_call_a_worker(self):
        packet=self.post("/shift-web offline task")
        self.assertIn("harness.result.v1",packet)
        self.assertIn("offline task",packet)
        self.assertFalse(self.seen)
        key=self.d.engine.listing()[0]["id"]
        self.assertIn("offline task",self.post("/shift-packet "+key))
        job=self.d.engine.read(key)
        doc=dict(task_id=key,task_version=1,agent="gemini-web",context_hash=job["context_hash"],
                 status="done",schema="harness.result.v1",result="outside result")
        self.post("/shift-import "+json.dumps(doc))
        self.assertIn("outside result",self.post("/shift-result "+key))
        self.assertFalse(self.seen)

    def test_crosscheck_uses_different_models_and_a_local_synthesis(self):
        self.d.apply([dict(kind="free",model="opencode/a-free",confirmed=True),
                      dict(kind="local",model="Qwen",port=8091)],[],consent=True)
        result=self.post("/shift-check compare")
        self.assertIn("synthetic response",result)
        self.assertEqual(len(self.seen),3)
        self.assertNotIn("synthetic response",self.seen[1])
        self.assertIn("synthetic response",self.seen[-1])
        key=self.d.engine.listing()[0]["id"]
        self.assertEqual([s["model"] for s in self.d.engine.read(key)["steps"]],["opencode/a-free","Qwen","Qwen"])

    def test_scoped_project_config(self):
        cfg=project(self.home,self.chat)
        self.assertEqual(cfg["enabled_providers"],["ai-shift"])
        self.assertNotEqual(cfg["model"],cfg["small_model"])
        self.assertEqual(cfg["permissions"],[{"action":"*","resource":"*","effect":"deny"}])
        self.assertNotIn(self.chat.token,str(list((self.home/"AI Shift").rglob("*"))))
        self.assertTrue((self.home/"AI Shift"/".opencode"/"commands"/"shift-settings.md").is_file())
