"""Double-click with Python 3.10+ on Windows."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
if __name__=="__main__":
    try:
        import os
        if os.environ.pop("AISHIFT_INSTALL_DESKTOP","")=="yes":
            from aishift.desktop_install import install
            import subprocess
            directory=install()
            subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")),"-I","-X","utf8",
                              str(directory/"Desktop.pyw"),"--settings"],cwd=directory,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            from aishift.desktop_host import main
            main("--settings" in sys.argv[1:])
    except Exception as exc:
        from tkinter import messagebox
        messagebox.showerror("AI Shift",str(exc))
