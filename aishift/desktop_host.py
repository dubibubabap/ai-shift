"""Windows OpenCode 2 launcher. All managed service commands use a private profile."""
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox

from . import providers, safety, omni
from .desktop_chat import Chat, project
from .desktop_routes import Desktop
from .desktop_setup import Settings
from .web import lock_home


def service_port(file):
    if not file.is_file():return None
    port=json.loads(file.read_text(encoding="utf-8")).get("port")
    if type(port) is not int or not 1024<=port<=65535 or port==28894:
        raise ValueError("전용 서비스 포트를 확인하세요.")
    return port


class Native:
    def __init__(self,home,chat):
        self.cli=Path(os.environ["LOCALAPPDATA"])/"Programs/ai.opencode.desktop/opencode-cli.exe"
        self.exe=self.cli.with_name("opencode-desktop.exe")
        self.env=safety.isolated_env(home/"profile")
        self.folder=home/"AI Shift"
        self.config=Path(self.env["XDG_CONFIG_HOME"])/"opencode"/"service.json"
        self.home,self.chat=home,chat
        self.port=None
        self.proc=None

    def run(self,*args):
        return subprocess.run([str(self.cli),*args],env=self.env,cwd=self.folder,stdin=subprocess.DEVNULL,
                capture_output=True,timeout=25,**providers.hidden())

    def stop(self):
        if self.port and service_port(self.config)==self.port:
            s=self.run("service","status")
            if not s.returncode and s.stdout.decode().strip()==f"http://127.0.0.1:{self.port}":
                self.run("service","stop")

    def start(self):
        if self.proc is not None and self.proc.poll() is None:return
        if not self.exe.is_file() or not self.cli.is_file():
            raise RuntimeError("OpenCode 데스크톱 2.x를 설치하세요. https://opencode.ai/desktop")
        project(self.home,self.chat)
        try:
            self.port=service_port(self.config)
            if not self.port:
                with socket.socket() as s:
                    s.bind(("127.0.0.1",0))
                    port=s.getsockname()[1]
                self.run("service","set","port",str(port)).check_returncode()
                self.port=service_port(self.config)
                if self.port!=port:raise ValueError("전용 서비스 포트 설정 실패")
            self.stop()
            self.run("service","start").check_returncode()
            result=self.run("models")
            if result.returncode or set(result.stdout.decode().split())!={"ai-shift/auto","ai-shift/title"}:
                raise RuntimeError("전용 모델 구성이 다릅니다. 다른 OpenCode 창을 닫고 다시 시도하세요.")
            self.proc=subprocess.Popen([str(self.exe),str(self.folder)],cwd=self.folder,env=self.env,
                    stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except subprocess.SubprocessError:
            raise RuntimeError("OpenCode 전용 서비스를 시작하지 못했습니다. 설치와 포트를 확인하세요.") from None


def main(settings=False):
    if os.name!="nt":
        raise SystemExit("OpenCode Desktop setup requires Windows.")
    home=Path(os.environ["LOCALAPPDATA"])/"AIShift"/"data"/"desktop"
    signal=home/"show-settings"
    try:
        guard=lock_home(home)
    except SystemExit:
        signal.touch()
        return
    with guard:
        signal.unlink(missing_ok=True)
        d=Desktop(home)
        requested=threading.Event()
        with Chat(d,requested) as server:
            app=Native(home,server)
            root=tk.Tk()
            root.withdraw()
            splash=None
            if not settings and any(d.allowed(r) for r in d.authorized):
                splash=tk.Toplevel(root)
                splash.title("AI Shift")
                splash.resizable(False,False)
                splash.configure(bg="#122b4b")
                tk.Label(splash,text="AI Shift   /   데스크톱",fg="white",bg="#122b4b",font=("맑은 고딕",15,"bold")).pack(anchor="w",padx=24,pady=(16,4))
                tk.Label(splash,text="연결을 확인하고 OpenCode를 여는 중입니다…",fg="#cee5ff",bg="#122b4b",
                    font=("맑은 고딕",10)).pack(anchor="w",padx=24,pady=(0,18))
                splash.update()
            def open_desktop():
                if not d.router and omni.available():
                    ui.notice.set("OmniRoute 시작 중…")
                    root.update_idletasks()
                    router=omni.Omni(home,providers.complete)
                    try:
                        router.start()
                        d.router=router
                        d.gateway_note="OmniRoute "+omni.VERSION+" · 구독 · 무료 · 로컬   /   API는 직접 연결"
                    except Exception:
                        router.close()
                        d.gateway_note="OmniRoute 시작 실패 · 기본 연결 사용"
                        messagebox.showwarning("AI Shift",d.gateway_note,parent=root)
                ui.notice.set("OpenCode 여는 중…")
                root.update_idletasks()
                nonlocal serving
                app.start()
                if not serving:
                    threading.Thread(target=server.serve_forever,args=(.15,),daemon=True).start()
                    serving=True
            ui=Settings(root,d,open_desktop)
            def poll():
                if app.proc and app.proc.poll() is not None:
                    root.quit()
                    return
                if requested.is_set() or signal.exists():
                    requested.clear()
                    signal.unlink(missing_ok=True)
                    ui.show()
                root.after(350,poll)
            serving=False
            try:
                if not settings and any(d.allowed(r) for r in d.authorized):
                    try:
                        open_desktop()
                        ui.running=True
                        ui.save.configure(text="변경 사항 적용")
                    except (OSError,RuntimeError,ValueError) as e:
                        root.deiconify()
                        messagebox.showerror("AI Shift",str(e),parent=root)
                else:
                    root.deiconify()
                if splash and splash.winfo_exists():splash.destroy()
                poll()
                root.mainloop()
            finally:
                d.engine.closing=True
                if serving:server.shutdown()
                d.close()
                root.destroy()
                if d.router:d.router.close()
                app.stop()
