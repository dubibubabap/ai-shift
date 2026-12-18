"""Offline test double for the OpenCode executable."""
import json
from pathlib import Path
import subprocess
import sys

if sys.argv[1]=="--version":
    print("2.0.0")
elif sys.argv[1]=="models":
    print("opencode/a-free\nopencode/b-free\nopencode/paid")
elif sys.argv[1]=="run":
    model=sys.argv[sys.argv.index("--model")+1]
    assert model.endswith("-free")
    assert "brief" in Path("brief.txt").read_text(encoding="utf-8")
    if model.endswith("a-free"):
        print(json.dumps({"type":"error","error":{"code":"usage_limit_reached"}}))
    else:
        print(json.dumps({"type":"text","part":{"text":"combined"}}))
else:
    assert sys.argv[1:]==["--model","opencode/a-free"]
    cfg=json.loads(Path("opencode.json").read_text())
    cmd=cfg["mcp"]["servers"]["aishift"]["command"]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
        def rpc(method, **params):
            proc.stdin.write(json.dumps(dict(jsonrpc="2.0",id=1,method=method,params=params))+"\n")
            proc.stdin.flush()
            return json.loads(proc.stdout.readline())["result"]
        def call(tool,**args):
            return json.loads(rpc("tools/call",name=tool,arguments=args)["content"][0]["text"])
        assert rpc("initialize")["serverInfo"]["name"]=="ai-shift"
        assert len(rpc("tools/list")["tools"])==6
        assert "opencode/paid" not in call("free_models")
        task=call("submit_free",prompt="brief")
        answer=call("wait_task",id=task["id"])
        assert answer["result"]=="combined",answer
        assert all(s["model"]=="opencode/b-free" for s in answer["steps"])
        assert call("list_tasks")[0]["id"]==task["id"]
        print("panel-ok")
