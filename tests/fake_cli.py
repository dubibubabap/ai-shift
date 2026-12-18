"""Offline test double for the OpenCode executable."""
import json
import os
from pathlib import Path
import subprocess
import sys

if sys.argv[1]=="--version":
    print("opencode v2.6.4")
elif sys.argv[1]=="models":
    print("opencode/a-free\nopencode/b-free\nopencode/paid")
elif sys.argv[1]=="run":
    model=sys.argv[sys.argv.index("--model")+1]
    assert model.endswith("-free") or model=="team/sub"
    assert "brief" in Path("brief.txt").read_text(encoding="utf-8")
    if model.endswith("a-free"):
        print(json.dumps({"type":"error","error":{"code":"usage_limit_reached"}}))
    else:
        print(json.dumps({"type":"text","part":{"text":"combined"}}))
else:
    assert sys.argv[1:] == ["--standalone"]
    assert "AISHIFT_OPENAI_KEY" not in os.environ
    cfg=json.loads(Path("opencode.json").read_text())
    assert cfg["model"] in ("opencode/a-free", "team/sub")
    cmd=cfg["mcp"]["servers"]["aishift"]["command"]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
        def rpc(method, **params):
            proc.stdin.write(json.dumps(dict(jsonrpc="2.0",id=1,method=method,params=params))+"\n")
            proc.stdin.flush()
            return json.loads(proc.stdout.readline())["result"]
        def call(tool,**args):
            return json.loads(rpc("tools/call",name=tool,arguments=args)["content"][0]["text"])
        assert rpc("initialize")["serverInfo"]["name"]=="ai-shift"
        tools={t["name"] for t in rpc("tools/list")["tools"]}
        assert {"routes","submit_task","web_task","web_import","pause_task","resume_task"}<=tools
        routes=call("routes")["routes"]
        assert all(r["model"]!="opencode/paid" for r in routes)
        web=call("web_task",prompt="web brief")
        doc=json.loads(web["packet"].splitlines()[1])
        doc["result"]="read-back"
        call("web_import",text=json.dumps(doc))
        assert call("wait_task",id=web["id"])["result"]=="read-back"
        sub=routes[0]["kind"]=="subscription"
        task=call("submit_task",mode="subscription" if sub else "free",prompt="brief")
        answer=call("wait_task",id=task["id"])
        assert answer["result"]=="combined",answer
        assert all(s["model"]==("team/sub" if sub else "opencode/b-free") for s in answer["steps"])
        assert task["id"] in [r["id"] for r in call("list_tasks")]
        print("panel-ok")
