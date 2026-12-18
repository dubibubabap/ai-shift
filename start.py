"""AI Shift portable launcher."""
import argparse
import os
import sys
from pathlib import Path


def main():
    if sys.version_info < (3, 10):
        sys.exit("AI Shift requires Python 3.10+ · https://www.python.org/downloads/")
    parser = argparse.ArgumentParser(description="AI Shift")
    parser.add_argument("--home", type=Path, default=Path.home() / ".ai-shift")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--mcp", action="store_true", help="read-only stdio MCP")
    parser.add_argument("--project", help="MCP project filter")
    parser.add_argument("--workspace", type=Path, help="opt in to project-specific OpenCode files")
    parser.add_argument("--dashboard", action="store_true")
    parser.add_argument("--safe", action="store_true", help="격리된 로컬 전용 OpenCode v2")
    parser.add_argument("--local-port",type=int,help="로컬 전용 서버 포트")
    parser.add_argument("--local-model",help="로컬 전용 모델 ID")
    parser.add_argument("--history",action="store_true",help="기록 내보내기 및 삭제")
    parser.add_argument("--panel-client", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if os.name != "nt":
        os.umask(0o077)
    home = args.home.expanduser().resolve()
    if args.history:
        from aishift.history import manage
        try:
            manage(home, args.workspace, args.safe)
        except (ValueError,OSError) as exc:
            sys.exit(str(exc))
        return
    if args.panel_client:
        from aishift.mcp import serve
        serve(home,"OpenCode",True,args.safe)
        return
    if args.safe and (args.dashboard or args.no_browser or args.port or args.mcp):
        parser.error("--safe는 전용 OpenCode 창에서만 사용합니다.")
    if args.local_port is not None or args.local_model:
        if not args.safe or not args.local_model or not args.local_port or not 1<=args.local_port<=65535:
            parser.error("--safe와 함께 로컬 포트 및 모델을 모두 지정하세요.")
    if args.mcp:
        from aishift.mcp import serve
        if not args.project:
            parser.error("--mcp requires --project NAME")
        serve(home, args.project)
        return
    if not (args.dashboard or args.no_browser or args.port):
        from aishift.panel import launch_panel
        sys.exit(launch_panel(home, args.workspace, safe=args.safe,port=args.local_port,model=args.local_model))
    from aishift.web import launch
    launch(home, args.port, not args.no_browser)


if __name__ == "__main__":
    main()
