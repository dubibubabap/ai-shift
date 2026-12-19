"""Per-user installation. Never copy local state from an extracted project."""
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from . import __version__, providers


def stage(src,dest):
    for pattern in ("Desktop.pyw","Start-Desktop.cmd","Install-Desktop.cmd","aishift/*.py",
                    "aishift/ui/*.js","aishift/ui/*.html","aishift/ui/*.css","DESKTOP.md","README.md","CHANGELOG.md"):
        for p in src.glob(pattern):
            out=dest/p.relative_to(src)
            if not p.is_file() or p.is_symlink() or out.is_symlink():
                raise ValueError("설치 경로의 링크를 확인하세요.")
            if p.resolve()==out.resolve():continue
            out.parent.mkdir(parents=True,exist_ok=True)
            if not out.resolve().is_relative_to(dest.resolve()):
                raise ValueError("설치 경로를 확인하세요.")
            with tempfile.NamedTemporaryFile(dir=out.parent,delete=False) as tmp:
                tmp.write(p.read_bytes())
            os.replace(tmp.name,out)


def install():
    home=Path(os.environ["LOCALAPPDATA"])/"AIShift"
    dest=home/("ai-shift-"+__version__)
    exe=Path(sys.executable).with_name("pythonw.exe")
    if not exe.is_file():raise ValueError("Python의 pythonw.exe를 확인하세요.")
    stage(Path(__file__).resolve().parents[1],dest)
    env=providers.cli_env()
    env.update(SHIFT_APP=str(dest),SHIFT_PY=str(exe))
    script=r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
$shell=New-Object -ComObject WScript.Shell
$root=$env:SHIFT_APP
foreach($kind in 'start','settings'){
    $lnk=$shell.CreateShortcut((Join-Path $root ('desktop-'+$kind+'.lnk')))
    $lnk.TargetPath=$env:SHIFT_PY
    $lnk.Arguments='-I -X utf8 "'+(Join-Path $root 'Desktop.pyw')+'"'
    if($kind -eq 'settings'){$lnk.Arguments+=' --settings'}
    $lnk.WorkingDirectory=$root
    $icon=Join-Path $env:LOCALAPPDATA 'Programs\ai.opencode.desktop\opencode-desktop.exe'
    if($kind -eq 'start' -and (Test-Path -LiteralPath $icon)){$lnk.IconLocation=$icon+',0'}
    if($kind -eq 'settings'){$lnk.IconLocation=$env:SystemRoot+'\System32\shell32.dll,21'}
    $lnk.Save()
}
@([Environment]::GetFolderPath('DesktopDirectory'),[Environment]::GetFolderPath('Programs'))|ConvertTo-Json -Compress
"""
    ps=Path(os.environ["SYSTEMROOT"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    raw=subprocess.check_output([str(ps),"-NoProfile","-NonInteractive","-Command",script],
                                env=env,timeout=30,**providers.hidden())
    folders=json.loads(raw.decode("utf-8-sig"))
    backup=home/"rollback"/datetime.now().strftime("shortcuts-%Y%m%d-%H%M%S-%f")
    for index,folder in enumerate(folders):
        if not Path(folder).is_absolute() or not Path(folder).is_dir():
            raise ValueError("바탕 화면 또는 시작 메뉴 위치를 확인하세요.")
        for name,kind in [("AI 작업 시작","start"),("AI 연결 설정","settings")]:
            link=Path(folder)/(name+".lnk")
            if link.exists():
                backup.mkdir(parents=True,exist_ok=True)
                shutil.copy2(link,backup/f"{index}-{kind}.lnk")
            shutil.copy2(dest/f"desktop-{kind}.lnk",link)
    return dest
