"""Local-only retention and export. None of these actions is an MCP tool."""
import json
import os
from pathlib import Path
import sqlite3
import time

from .web import lock_home
from .panel import workspace_home


def finished(job):
    return all(s["state"] in ("done","cancelled") for s in job["steps"])


def export(job, path):
    fd = os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as output:
        json.dump(job,output,ensure_ascii=False,indent=2)


def prune(db, jobs, days):
    if not 1 <= days <= 36500:
        raise ValueError("보존 일수는 1~36500입니다.")
    cutoff = time.time() - days*86400
    return [key for key,job in jobs.items() if finished(job) and job["updated"] < cutoff]


def manage(base, workspace, safe):
    home = workspace_home(base,workspace)
    if safe:
        home = home/"local-only"
    with lock_home(base):
        path = home/"shift.sqlite"
        if not path.is_file():
            print("이 모드와 작업 공간에는 기록이 없습니다.")
            return
        db = sqlite3.connect(path)
        try:
            jobs = {key:json.loads(data) for key,data in db.execute(
                "SELECT id,payload FROM records WHERE id!='_limits'")}
            for key,job in jobs.items():
                print(key,time.strftime("%Y-%m-%d",time.localtime(job["updated"])),
                      "완료/취소" if finished(job) else "진행 중",job["prompt"][:50].encode("unicode_escape").decode() if not job["prompt"].isprintable() else job["prompt"][:50])
            line = input("내보내기 export ID | 삭제 delete ID | 오래된 완료·취소 정리 prune 보존일수 | Enter 종료 > ").split()
            if not line:
                return
            if len(line)!=2:
                raise ValueError("입력을 확인하세요.")
            action, arg = line
            if action == "export" and arg in jobs:
                output = home/("task-"+arg+".json")
                export(jobs[arg],output)
                print("평문 내보내기 완료",output)
                return
            if action == "prune":
                keys = prune(db,jobs,int(arg))
            elif action=="delete" and arg in jobs and finished(jobs[arg]):
                keys = [arg]
            else:
                raise ValueError("완료 또는 취소된 작업 ID를 확인하세요.")
            if keys and input(f"{len(keys)}건을 DB에서 삭제하려면 DELETE 입력 > ")=="DELETE":
                db.execute("PRAGMA secure_delete=ON")
                with db:
                    db.executemany("DELETE FROM records WHERE id=?",[(k,) for k in keys])
                db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                print("AI Shift 작업을 삭제했습니다. OpenCode 기록, Drive 파일과 내보내기 사본은 별도입니다.")
        finally:
            db.close()
