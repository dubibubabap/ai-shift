"""Gemini web handoff, independent of the Gemini API. No account/session automation."""
import json
import os
import re
import urllib.parse
import urllib.request

from .providers import NoRedirect

LIMIT = 1_200_000
DOC = "application/vnd.google-apps.document"


def check_folder(folder):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("동기화 폴더를 확인하세요. 복사 방식도 사용할 수 있습니다.")


def issue(engine, key, folder):
    packet = engine.packet(key)
    name = "RESULT_"+key
    data = {"id":key,"state":"external","packet":packet,"result_name":name}
    if folder:
        try:
            check_folder(folder)
            target = folder / ("TASK_"+key+".txt")
            content = packet + "\n\n결과는 이 폴더에 "+name+" 이름의 Google 문서 또는 "+name+".json 파일로 한 번만 저장하세요."
            if target.is_symlink():
                raise ValueError
            if not target.exists():
                with target.open("x",encoding="utf-8") as f:
                    f.write(content)
            elif target.stat().st_size > LIMIT or target.read_text(encoding="utf-8") != content:
                raise ValueError
            data["written"] = target.name
        except (ValueError,OSError):
            data["warning"] = "파일 기록 실패. packet을 복사해 전달하세요."
    return data


def drive_read(resource, params, token):
    url = "https://www.googleapis.com/drive/v3/files"+resource+"?"+urllib.parse.urlencode(params)
    req = urllib.request.Request(url,headers={"Authorization":"Bearer "+token})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req,timeout=4) as resp:
        data = resp.read(LIMIT+1)
    if len(data)>LIMIT:
        raise ValueError("파일이 너무 큽니다.")
    return data.decode("utf-8-sig")


def read_doc(key):
    token = os.environ.get("AISHIFT_DRIVE_TOKEN")
    parent = os.environ.get("AISHIFT_DRIVE_FOLDER_ID","")
    if not token or not re.fullmatch(r"[\w-]+",parent,re.ASCII):
        return None
    name = "RESULT_"+key
    query = (f"'{parent}' in parents and trashed = false and mimeType = '{DOC}' "
             f"and (name = '{name}' or name = '{name}.json')")
    response = json.loads(drive_read("",{"q":query,"fields":"nextPageToken,files(id)","pageSize":2},token))
    files = response["files"]
    if len(files)>1 or response.get("nextPageToken"):
        raise ValueError("동명 문서 여러 개가 감지됐습니다.")
    if not files:
        return None
    doc_id = files[0]["id"]
    if not re.fullmatch(r"[\w-]+",doc_id,re.ASCII):
        raise ValueError("문서 ID 오류")
    return drive_read("/"+doc_id+"/export",{"mimeType":"text/plain"},token)


def collect(engine, key, folder):
    """Only the exact, generated filename is eligible. Never follow arbitrary paths."""
    if not folder:
        return "Gemini 웹 응답 JSON을 /shift-import 뒤에 붙여넣으세요."
    try:
        check_folder(folder)
        stem = "RESULT_"+key
        candidates = [folder/(stem+suffix) for suffix in (".json",".txt",".md")]
        existing = [p for p in candidates if p.is_file()]
        if len(existing)>1 or any(p.is_symlink() for p in candidates):
            return "중복 또는 링크 파일은 읽지 않습니다. /shift-import를 사용하세요."
        if existing:
            with existing[0].open("rb") as f:
                raw = f.read(LIMIT+1)
            if len(raw)>LIMIT:
                return "결과 파일이 너무 큽니다."
            text = raw.decode("utf-8-sig")
        else:
            text = read_doc(key)
        if text is None:
            return "RESULT 파일 대기 중. Google 문서라면 Drive 읽기 설정 또는 /shift-import가 필요합니다."
        engine.ingest(key,text)
        return "결과 등록 완료"
    except (OSError,KeyError,TypeError,ValueError):
        return "문서 접근, 중복 또는 결과 형식을 확인하세요. /shift-import로 직접 등록할 수 있습니다."
