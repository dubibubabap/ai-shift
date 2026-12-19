"""Local, trusted settings window. Neither chat nor saved jobs can issue a grant."""
from datetime import datetime
import time
import webbrowser
from pathlib import Path
import os
import subprocess
import threading
from tkinter import filedialog
import tkinter as tk
from tkinter import ttk, messagebox

from . import providers, omni
from .desktop_routes import Grant, LABELS, ORDER, checked, discover
from .engine import API_HOLDS

HOLD_OPTIONS={"":"보류 없음",**API_HOLDS}

BENEFITS={
    "openai":"https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions",
    "claude":"https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans",
    "gemini":"https://aistudio.google.com/docs/google-ai-plans",
}


def git_env():
    return {k:v for k,v in providers.cli_env().items() if not k.upper().startswith("GIT_")}


def git_summary(folder):
    r=subprocess.run(["git","--no-optional-locks","-c","core.fsmonitor=false","-c","core.quotePath=false",
                      "status","--porcelain","--untracked-files=normal","--ignore-submodules=all","--","."],
                     cwd=folder,env=git_env(),stdin=subprocess.DEVNULL,capture_output=True,
                     timeout=12,check=True,**providers.hidden())
    return r.stdout[:6000].decode("utf-8",errors="replace").strip() or "변경 사항 없음"


def selection(sub,free,local):
    plans=[sub] if isinstance(sub,str) and sub else sub
    routes=[dict(kind="subscription",model=m,confirmed=True) for m in plans]
    routes.extend(dict(kind="free",model=m,confirmed=True) for m in free)
    if local:
        routes.append(dict(kind="local",model=local["model"],port=local["port"]))
    return checked(routes)


def build(form,*,promotion="",hold=""):
    kind,model,date,key,count,eligible,blocked=form
    if kind not in BENEFITS:
        raise ValueError("제공자를 선택하세요.")
    try:
        fmt="%Y-%m-%d %H:%M"
        expiry=datetime.strptime(date.strip() or promotion.strip(),fmt).timestamp()
        meta={}
        if promotion.strip():
            meta["promo_until"]=datetime.strptime(promotion.strip(),fmt).timestamp()
    except (ValueError,OverflowError,OSError):
        raise ValueError("미래 종료 시각을 연-월-일 시:분 형식으로 입력하세요.") from None
    if hold:meta["hold"]=hold
    route=checked([dict(kind=kind,model=model.strip(),expiry=expiry,confirmed=True,**meta)])[0]
    if not (key or eligible or blocked):
        return route,None
    if hold:
        raise ValueError("보류 중에는 키와 확인란을 비워 두세요. 과금 차단과 사용 가능 여부를 먼저 확인하세요.")
    if not key or not count.isdecimal() or not (eligible and blocked):
        raise ValueError("조회 전용은 키와 두 확인란을 비워 두세요. 사용하려면 키, 횟수와 두 확인이 필요합니다.")
    return route,Grant(route,key,int(count),eligible and blocked)


class Settings:
    def __init__(self,root,desktop,launch):
        self.root,self.d,self.launch=root,desktop,launch
        if root.winfo_screenheight()<840:
            root.tk.call("tk","scaling",1.12)
        root.title("AI Shift  ·  데스크톱 연결")
        root.configure(bg="#f4f6fa")
        root.resizable(False,False)
        self.notice=tk.StringVar(value="연결 목록을 확인하고 있습니다.")
        self.consent=tk.BooleanVar()
        self.share=tk.BooleanVar()
        self.reset_times={}
        self.installing=False
        self.forms={}
        self.promotion={}
        self.holds={}
        self.active_notes={}
        self.locals=[]
        self.groups={}
        self.running=False
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure(".",font=("맑은 고딕",10))
        style.configure("TNotebook.Tab",padding=(14,7))
        style.configure("TFrame",background="#ffffff")
        style.configure("TLabel",background="#ffffff",foreground="#182e45")
        style.configure("TCheckbutton",background="#ffffff")
        style.configure("TButton",padding=(10,6))
        style.configure("Blue.TButton",background="#1959b1",foreground="white",padding=(16,9))
        style.map("Blue.TButton",background=[("active","#154283")])
        header=tk.Frame(root,bg="#122b4b",padx=20,pady=14)
        header.pack(fill="x")
        tk.Label(header,text="AI Shift    /    자동 전환",bg="#122b4b",fg="white",
                 font=("맑은 고딕",16,"bold")).pack(anchor="w")
        tk.Label(header,text=ORDER,
                 bg="#122b4b",fg="#b7dbff",font=("맑은 고딕",10)).pack(anchor="w",pady=(4,0))
        tabs=ttk.Notebook(root)
        tabs.pack(fill="both",expand=True,padx=16,pady=(14,8))
        main=ttk.Frame(tabs,padding=14)
        tabs.add(main,text="모델 선택")
        top=ttk.Frame(main)
        top.pack(fill="x")
        ttk.Label(top,text="사용할 모델을 선택하세요. 다시 누르면 해제됩니다.").pack(side="left")
        ttk.Button(top,text="다시 확인",command=self.recheck).pack(side="right")
        ttk.Button(top,text="추천 선택",command=self.suggest).pack(side="right",padx=5)
        grid=ttk.Frame(main)
        grid.pack(fill="both",expand=True,pady=8)
        for i,(name,title) in enumerate([("subscription","구독 후보  ·  요금제 확인 필요"),("free","OpenCode 무료 표시 모델")]):
            col=ttk.Frame(grid)
            col.grid(row=0,column=i,sticky="nsew",padx=(0,6) if i==0 else (6,0))
            ttk.Label(col,text=title).pack(anchor="w",pady=(0,5))
            box=tk.Listbox(col,width=42,height=8,selectmode="multiple",exportselection=False,
                           font=("Consolas",10),activestyle="none",selectbackground="#215fb5",
                           relief="solid",bd=1,highlightthickness=0)
            scroll=ttk.Scrollbar(col,orient="vertical",command=box.yview)
            box.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right",fill="y")
            box.pack(fill="both",expand=True)
            self.groups[name]=box
        tools=ttk.Frame(main)
        tools.pack(fill="x")
        ttk.Button(tools,text="선택 구독 우선",command=self.prioritize).pack(side="left")
        ttk.Button(tools,text="무료 모델 모두 선택",command=lambda:self.groups["free"].selection_set(0,"end")).pack(side="right")
        ttk.Button(tools,text="외부 모델 해제",command=self.clear).pack(side="right",padx=5)
        row=ttk.Frame(main)
        row.pack(fill="x",pady=10)
        ttk.Label(row,text="마지막 로컬 모델").pack(side="left",padx=(0,12))
        self.local=ttk.Combobox(row,state="readonly",width=40,values=["사용 안 함"])
        self.local.current(0)
        self.local.pack(side="left")
        ttk.Button(row,text="로그인 열기",command=self.login).pack(side="right")
        ttk.Button(row,text="로그인 안내",command=lambda:webbrowser.open("https://opencode.ai/docs/providers/")).pack(side="right",padx=4)
        ttk.Label(main,text="같은 구독 서비스는 한도를 공유합니다. 상단 모델부터 시도합니다.\n"
                  "기존 OpenCode의 공급자 연결에서 로그인 후 새로고침하세요. API 키 인증은 구독으로 선택하지 마세요.").pack(anchor="w")
        for kind,url in BENEFITS.items():
            page=ttk.Frame(tabs,padding=15)
            tabs.add(page,text=LABELS[kind])
            self.api_page(page,kind,url)
        notes=ttk.Frame(tabs,padding=12)
        tabs.add(notes,text="작업 인계")
        self.handoff(notes)
        report=ttk.Frame(tabs,padding=12)
        tabs.add(report,text="활성 상태")
        bar=ttk.Frame(report)
        bar.pack(fill="x",pady=(0,6))
        self.install_button=ttk.Button(bar,text="OmniRoute 설치",command=self.install)
        self.install_button.pack(side="right")
        if omni.available():self.install_button.configure(text="OmniRoute 설치됨",state="disabled")
        ttk.Button(bar,text="구독 초기화 시각 입력",command=self.reset_time).pack(side="left")
        self.summary=tk.Text(report,height=12,width=76,wrap="word",relief="flat",font=("맑은 고딕",10))
        self.summary.pack(fill="both",expand=True)
        tabs.bind("<<NotebookTabChanged>>",lambda e:self.update_report())
        consent=tk.Checkbutton(root,variable=self.consent,bg="#f4f6fa",fg="#182e45",anchor="w",
            font=("맑은 고딕",10),justify="left",
            text="AI Shift 전용 프로젝트에서 선택한 외부 모델에 각 요청의 텍스트를 보내도록 허용합니다.\n"
                 "구독 적용, 무료 조건, 추가 과금 차단 및 데이터 처리 조건을 확인했습니다.")
        consent.pack(fill="x",padx=16)
        footer=tk.Frame(root,bg="#f4f6fa")
        footer.pack(fill="x",padx=16,pady=(6,14))
        tk.Label(footer,textvariable=self.notice,bg="#f4f6fa",fg="#375376",justify="left",
                 font=("맑은 고딕",9),wraplength=465).pack(side="left")
        self.save=ttk.Button(footer,text="적용하고 OpenCode 열기",style="Blue.TButton",command=self.apply)
        self.save.pack(side="right")
        root.protocol("WM_DELETE_WINDOW",self.dismiss)
        self.restore()

    def install(self):
        if self.installing:return
        if not messagebox.askokcancel("OmniRoute 설치",
                "npm에서 OmniRoute "+omni.VERSION+"와 종속 패키지를 이 PC의 AI Shift 전용 폴더에 설치합니다. "
                "저장 공간과 네트워크가 필요합니다. 설치 후 다음 실행부터 사용됩니다.",parent=self.root):return
        self.install_button.configure(state="disabled")
        self.installing=True
        self.notice.set("OmniRoute 설치 중 · 이 창을 열어 두세요.")
        result=[]
        def worker():
            try:
                omni.install()
                result.append("설치 완료 · 다음 시작부터 자동 연결됩니다.")
            except ValueError as e:result.append(str(e))
            except Exception:result.append("설치 실패 · 네트워크와 npm을 확인하세요.")
        def poll():
            if not result:
                self.root.after(300,poll)
                return
            self.installing=False
            self.notice.set(result[0])
            if omni.available():self.install_button.configure(text="OmniRoute 설치됨")
            else:self.install_button.configure(state="normal")
        threading.Thread(target=worker,daemon=True).start()
        poll()

    def login(self):
        exe=Path(os.environ["LOCALAPPDATA"])/"Programs/ai.opencode.desktop/opencode-desktop.exe"
        if not exe.is_file():
            webbrowser.open("https://opencode.ai/desktop")
            return
        messagebox.showinfo("기본 OpenCode에서 연결",
            "기본 OpenCode에서 /connect 를 입력하고 구독 로그인 방식을 선택하세요. 로그인 후 이 창에서 ‘다시 확인’을 누르세요. "
            "기본 창이 보이지 않으면 전용 창을 닫고 설정 바로가기에서 다시 열어 주세요.",parent=self.root)
        os.startfile(exe)

    def reset_time(self):
        from tkinter import simpledialog
        items=self.groups["subscription"]
        names=list(dict.fromkeys(items.get(i).partition("/")[0] for i in items.curselection()))
        if not names:
            self.notice.set("모델 선택 탭에서 구독을 선택하세요.")
        for name in names:
            old=self.reset_times.get(name,0)
            initial=time.strftime("%Y-%m-%d %H:%M",time.localtime(old)) if old else ""
            value=simpledialog.askstring("구독 초기화 시각 · "+name,
                "확인한 다음 초기화 시각을 입력하세요. 비우면 수동 순서로 돌아갑니다.\nYYYY-MM-DD HH:MM · PC 현지 시각",
                initialvalue=initial,parent=self.root)
            if value is None:continue
            if not value.strip():
                self.reset_times.pop(name,None)
                continue
            try:
                t=datetime.strptime(value.strip(),"%Y-%m-%d %H:%M").timestamp()
                if t<=time.time():raise ValueError
                self.reset_times[name]=t
                self.notice.set("초기화 임박 순으로 적용하려면 변경 사항을 저장하세요.")
            except (ValueError,OverflowError,OSError):
                messagebox.showwarning("AI Shift","미래 시각을 확인하세요.",parent=self.root)

    def handoff(self,page):
        row=ttk.Frame(page)
        row.pack(fill="x")
        ttk.Label(row,text="프로젝트 이름").pack(side="left")
        name=ttk.Entry(row,width=22)
        name.pack(side="left",padx=6)
        name.insert(0,"기본")
        note=tk.Text(page,height=9,width=78,wrap="word",font=("맑은 고딕",10))
        note.pack(fill="both",expand=True,pady=8)
        note.insert("1.0","목표\n\n완료한 작업\n\n남은 작업\n\n검증할 내용\n")
        def action(cmd):
            try:
                if cmd=="git":
                    folder=filedialog.askdirectory(mustexist=True,parent=self.root,title="신뢰하는 Git 프로젝트 선택")
                    if folder:note.insert("end","\n변경 파일 목록\n"+git_summary(folder))
                elif cmd=="save":
                    self.notice.set(self.d.memory(name.get().strip()+" "+note.get("1.0","end").strip(),"save"))
                else:
                    text=self.d.memory(name.get().strip(),"memory")
                    note.delete("1.0","end")
                    note.insert("1.0",text)
            except Exception:
                self.notice.set("프로젝트명, 메모 또는 Git 폴더를 확인하세요.")
        for label,cmd in (("메모 불러오기","memory"),("Git 변경 목록","git"),("PC에 저장","save")):
            ttk.Button(row,text=label,command=lambda c=cmd:action(c)).pack(side="left",padx=3)
        ttk.Checkbutton(page,text="이번 실행에서 /shift-next 요청 시 해당 메모와 변경 파일 목록을 선택한 외부 모델에 보내도록 허용합니다.",
                        variable=self.share).pack(anchor="w")
        ttk.Label(page,text="저장하면 동명의 메모를 교체합니다. 자동 인계도 같은 요청 범위에서만 진행됩니다.\n"
                  "예시   /shift-next 기본 남은 작업을 우선순위별로 정리해 줘").pack(anchor="w",pady=5)

    def api_page(self,page,kind,url):
        ttk.Label(page,text=LABELS[kind]+"   ·   무료 전용 경로만 허용",font=("맑은 고딕",12,"bold")).grid(
            row=0,column=0,columnspan=2,sticky="w")
        ttk.Button(page,text="공식 혜택 확인",command=lambda:webbrowser.open(url)).grid(row=0,column=2,sticky="e")
        fields=[tk.StringVar() for _ in range(4)]+[tk.BooleanVar(),tk.BooleanVar()]
        self.forms[kind]=fields
        self.promotion[kind]=tk.StringVar()
        self.holds[kind]=tk.StringVar(value=HOLD_OPTIONS[""])
        for i,(title,hint) in enumerate([("모델 ID","공급자 API의 모델명"),("사용 종료 시각","YYYY-MM-DD HH:MM · PC 시간"),
                       ("이번 실행용 API 키","저장하지 않음"),("허용 횟수","1~100회 · 실패한 호출도 포함")]):
            ttk.Label(page,text=title).grid(row=i+1,column=0,sticky="w",pady=5)
            ttk.Entry(page,textvariable=fields[i],width=34,show="*" if i==2 else "").grid(row=i+1,column=1,padx=12)
            ttk.Label(page,text=hint).grid(row=i+1,column=2,sticky="w")
        ttk.Label(page,text="프로모션 만료").grid(row=5,column=0,sticky="w",pady=3)
        ttk.Entry(page,textvariable=self.promotion[kind],width=34).grid(row=5,column=1,padx=12)
        ttk.Label(page,text="만료순 우선 · 무료 등급은 빈칸").grid(row=5,column=2,sticky="w")
        ttk.Label(page,text="보류 사유").grid(row=6,column=0,sticky="w",pady=3)
        ttk.Combobox(page,textvariable=self.holds[kind],values=list(HOLD_OPTIONS.values()),
                     width=32,state="readonly").grid(row=6,column=1,padx=12)
        ttk.Label(page,text="보류 시 키 없이 조회만 가능").grid(row=6,column=2,sticky="w")
        for i,title in enumerate(["해당 키의 조직·프로젝트에서 이 모델의 무료 등급 또는 지급된 유효 크레딧을 확인했습니다.",
            "공급자가 구매 잔액·후불·자동 충전·초과 과금을 차단하며 무료분 소진 시 요청을 거절합니다."]):
            ttk.Checkbutton(page,text=title,variable=fields[i+4]).grid(row=i+7,column=0,columnspan=3,sticky="w",pady=3)
        ttk.Label(page,text="실시간 잔액과 과금 차단은 앱에서 확인할 수 없습니다. 불확실하면 키와 확인란을 비워 두세요.\n"
                 "키 없이 적용하면 기존 키의 허용이 해제됩니다. 횟수 제한은 요금 보장이 아닙니다.").grid(row=9,column=0,columnspan=3,sticky="w",pady=5)
        self.active_notes[kind]=tk.StringVar()
        ttk.Label(page,textvariable=self.active_notes[kind]).grid(row=10,column=1,columnspan=2,sticky="w",padx=8)
        ttk.Button(page,text="이 연결 지우기",command=lambda:self.reset_form(kind)).grid(row=10,column=0,sticky="w")

    def reset_form(self,kind):
        self.promotion[kind].set("")
        self.holds[kind].set(HOLD_OPTIONS[""])
        for v,value in zip(self.forms[kind],["","","","1",False,False]):v.set(value)

    def update_report(self):
        self.summary.configure(state="normal")
        self.summary.delete("1.0","end")
        self.summary.insert("1.0",self.d.info("budget"))
        self.summary.configure(state="disabled")

    def clear(self):
        for box in self.groups.values():box.selection_clear(0,"end")
        self.consent.set(False)

    def suggest(self):
        self.clear()
        sub=self.groups["subscription"]
        seen=set()
        for i in range(sub.size()):
            provider=sub.get(i).partition("/")[0]
            if provider not in seen:
                sub.selection_set(i)
                seen.add(provider)
        self.groups["free"].selection_set(0,20)
        if self.locals:self.local.current(1)
        self.notice.set("구독별 첫 모델과 무료 모델을 선택했습니다. 전송 범위를 확인하세요.")

    def prioritize(self):
        box=self.groups["subscription"]
        i=box.index("active")
        if i in box.curselection():
            text=box.get(i)
            box.delete(i)
            box.insert(0,text)
            box.selection_set(0)
            box.see(0)

    def restore(self):
        self.consent.set(False)
        self.share.set(self.d.allow_notes)
        self.reset_times=dict(self.d.priorities)
        for kind,fields in self.forms.items():
            self.reset_form(kind)
            grant=next((g for g in self.d.grants if g.route["kind"]==kind and g.permits(g.route)),None)
            self.active_notes[kind].set(f"활성 · {grant.left}회 남음. 빈 키로 다시 적용하면 허용이 해제됩니다." if grant else "승인된 키 없음")
            for r in self.d.routes:
                if r["kind"]==kind:
                    fields[0].set(r["model"])
                    fields[1].set(time.strftime("%Y-%m-%d %H:%M",time.localtime(r["expiry"])))
                    self.holds[kind].set(HOLD_OPTIONS[r.get("hold","")])
                    if "promo_until" in r:
                        self.promotion[kind].set(time.strftime("%Y-%m-%d %H:%M",time.localtime(r["promo_until"])))
        self.update_report()
        self.refresh()

    def recheck(self):
        self.d.recheck()
        self.refresh()
        self.update_report()

    def refresh(self):
        self.notice.set("OpenCode 연결 목록 확인 중…")
        self.root.update_idletasks()
        try:
            cat=discover()
        except Exception:
            cat={"subscription":[],"free":[]}
        self.locals=providers.local_models()
        for kind,box in self.groups.items():
            previous=[r["model"] for r in self.d.routes if r["kind"]==kind and r["model"] in cat[kind]]
            box.delete(0,"end")
            for m in dict.fromkeys(previous+cat[kind]):
                box.insert("end",m)
                if m in previous:box.selection_set("end")
        self.local.configure(values=["사용 안 함"]+[f'{r["model"]}  ·  {r["port"]}' for r in self.locals])
        self.local.current(0)
        for i,r in enumerate(self.locals):
            if dict(kind="local",**r) in self.d.routes or (not self.d.routes and i==0):self.local.current(i+1)
        self.notice.set(f'구독 후보 {len(cat["subscription"])}개   ·   무료 {len(cat["free"])}개   ·   로컬 {len(self.locals)}개'
                        if any(cat.values()) else "로그인 상태와 OpenCode 설치를 확인하세요.")

    def apply(self):
        if self.installing:return
        try:
            selected={kind:[b.get(i) for i in b.curselection()] for kind,b in self.groups.items()}
            i=self.local.current()
            routes=selection(selected["subscription"],selected["free"],self.locals[i-1] if i>0 else None)
            grants=[]
            for k,fields in self.forms.items():
                model,date,key,count,eligible,blocked=[v.get() for v in fields]
                promo=self.promotion[k].get()
                hold=next(code for code,title in HOLD_OPTIONS.items() if title==self.holds[k].get())
                if not any((model,date,key,eligible,blocked,promo,hold)):continue
                route,g=build((k,model,date,key,count,eligible,blocked),promotion=promo,hold=hold)
                routes.append(route)
                if g:grants.append(g)
            if self.d.grants and not messagebox.askokcancel("API 허용 갱신",
                    "현재 키의 허용을 해제하고 이번에 입력한 키만 사용합니다. 적용할까요?",parent=self.root):
                return
            if not routes and not self.running:
                raise ValueError("모델을 하나 이상 선택하세요.")
            self.d.apply(routes,grants,consent=self.consent.get(),share_notes=self.share.get(),
                         resets=self.reset_times)
            self.d.recheck()
            for k in self.forms:self.reset_form(k)
            self.launch()
            self.running=True
            self.save.configure(text="변경 사항 적용")
            self.root.withdraw()
        except (ValueError,RuntimeError,OSError) as exc:
            messagebox.showwarning("AI Shift",str(exc),parent=self.root)

    def show(self):
        already_open=self.root.state()=="normal"
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        if not already_open:self.restore()

    def dismiss(self):
        if self.installing:return
        for k in self.forms:self.reset_form(k)
        if self.running:self.root.withdraw()
        else:self.root.quit()
