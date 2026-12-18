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
    parser.add_argument("--panel-client", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if os.name != "nt":
        os.umask(0o077)
    home = args.home.expanduser().resolve()
    if args.panel_client:
        from aishift.mcp import serve
        serve(home,"OpenCode",True)
        return
    if args.mcp:
        from aishift.mcp import serve
        if not args.project:
            parser.error("--mcp requires --project NAME")
        serve(home, args.project)
        return
    if not (args.dashboard or args.no_browser or args.port):
        from aishift.panel import launch_panel
        sys.exit(launch_panel(home, args.workspace))
    from aishift.web import launch
    launch(home, args.port, not args.no_browser)


if __name__ == "__main__":
    main()
